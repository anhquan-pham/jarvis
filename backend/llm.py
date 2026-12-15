"""LM Studio client (OpenAI-compatible API)."""
import json
import re
from typing import AsyncIterator

import httpx


class LLMError(Exception):
    """An error with a message that is safe to show the user."""


OFFLINE = "LM Studio is not reachable. Open it and start the local server."


TAG = "<tool_call>"
BLOCK = re.compile(r"<tool_call>\s*<function=([\w-]+)>(.*?)</function>\s*</tool_call>", re.S)
PARAMETER = re.compile(r"<parameter=([\w-]+)>\n?(.*?)\n?</parameter>", re.S)


def parse_text_calls(text: str) -> list[dict]:
    """Read tool calls that the model wrote as text (Qwen sometimes does this).

    Only accepted when the whole reply is tool calls, so a call that is merely
    quoted inside an answer is never run.
    """
    if not BLOCK.search(text) or BLOCK.sub("", text).strip():
        return []
    return [
        {"id": f"text_{i}", "type": "function", "function": {
            "name": name, "arguments": json.dumps(dict(PARAMETER.findall(body)))}}
        for i, (name, body) in enumerate(BLOCK.findall(text))
    ]


class LMStudio:
    """Any OpenAI-compatible server: LM Studio, or a cloud provider with a key."""

    def __init__(self, base_url: str, model: str = "", transport=None,
                 name: str = "LM Studio", api_key: str | None = None):
        self.base_url = base_url
        self.preferred = model
        self.name = name
        self.cloud = api_key is not None
        self.api_key = api_key
        self.client = httpx.AsyncClient(
            base_url=base_url,
            transport=transport,
            headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
            trust_env=self.cloud,  # never send local traffic through a system proxy
            timeout=httpx.Timeout(120.0, connect=3.0),
        )

    async def model(self) -> str:
        if self.cloud:
            if not self.api_key:
                raise LLMError(f"No API key for {self.name}. Add it to the .env file.")
            return self.preferred
        if self.preferred:
            await self._models()  # still confirms the server is up
            return self.preferred
        for name in await self._models():
            if "embed" not in name.lower():
                return name
        raise LLMError("No chat model found. Load a model in LM Studio.")

    async def _models(self) -> list[str]:
        try:
            response = await self.client.get("/models", timeout=3.0)
            response.raise_for_status()
            return [item["id"] for item in response.json()["data"]]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise LLMError(OFFLINE) from None

    async def stream(
        self, model: str, messages: list[dict], tools: list[dict] | None = None
    ) -> AsyncIterator[str | list[dict]]:
        """Yield reply text as it arrives, then a list of tool calls if there are any."""
        body = {"model": model, "messages": messages, "stream": True}
        if tools:
            body["tools"] = tools
        calls: dict[int, dict] = {}
        held = ""  # text that may turn out to be a tool call
        holding = bool(tools)
        try:
            async with self.client.stream("POST", "/chat/completions", json=body) as response:
                if response.status_code != 200:
                    detail = (await response.aread()).decode(errors="replace")[:300]
                    if response.status_code in (413, 429):
                        raise LLMError(f"{self.name} limit reached (too long or too many requests). "
                                       f"Wait a minute or switch model. {detail}")
                    raise LLMError(f"{self.name} error {response.status_code}: {detail}")
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        found = [calls[i] for i in sorted(calls)]
                        if held:
                            written = [] if found else parse_text_calls(held)
                            if written:
                                found = written
                            else:
                                yield held
                        if found:
                            yield found
                        return
                    chunk = json.loads(data)
                    if "error" in chunk:
                        raise LLMError(f"{self.name} error: {str(chunk['error'])[:300]}")
                    choices = chunk.get("choices") or [{}]
                    delta = choices[0].get("delta") or {}
                    # Tool calls arrive in pieces that have to be joined.
                    for part in delta.get("tool_calls") or []:
                        index = part.get("index")
                        if index is None:  # Gemini can leave this out
                            new = (part.get("function") or {}).get("name") or not calls
                            index = len(calls) if new else len(calls) - 1
                        call = calls.setdefault(index, {
                            "id": f"call_{index}", "type": "function",
                            "function": {"name": "", "arguments": ""},
                        })
                        call["id"] = part.get("id") or call["id"]
                        if part.get("extra_content"):  # Gemini needs this sent back
                            call["extra_content"] = part["extra_content"]
                        function = part.get("function") or {}
                        call["function"]["name"] += function.get("name") or ""
                        call["function"]["arguments"] += function.get("arguments") or ""
                    text = delta.get("content")
                    if not text:
                        continue
                    if holding:
                        held += text
                        start = held.lstrip()[:len(TAG)]
                        if TAG.startswith(start):
                            continue
                        holding, text, held = False, held, ""
                    yield text
        except httpx.TimeoutException:
            raise LLMError(f"{self.name} took too long to respond.") from None
        except httpx.HTTPError:
            raise LLMError(f"{self.name} is not reachable." if self.cloud else OFFLINE) from None
        except ValueError:
            raise LLMError(f"{self.name} sent a response that could not be read.") from None
        # Reaching here means the stream ended without [DONE].
        raise LLMError("The reply was cut off before it finished.")
