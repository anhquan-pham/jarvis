"""Check that a model picks the right tool. Nothing is run: only the model's choice is read.

    python accuracy.py                the local model (LM Studio must be running)
    python accuracy.py groq           or gemini, or all

Results are kept in data/accuracy/ so each run is compared with the one before.
"""
import argparse
import asyncio
import json
from datetime import date, datetime

from backend import picker, tools, workspace
from backend.config import load_settings
from backend.llm import LLMError, LMStudio
from backend.main import SYSTEM_PROMPT

PROVIDERS = ("local", "groq", "gemini")
NONE = "(no tool)"

# (what the user says, the tools that count as right)
CASES = [
    ("open Discord", {"open_app"}),
    ("open VS Code", {"open_app"}),
    ("open youtube.com", {"open_url"}),
    ("search the web for the latest Python release", {"web_search"}),
    ("open the web interface", {"open_jarvis"}),
    ("turn the volume down", {"volume"}),
    ("make it louder", {"volume"}),
    ("close Discord", {"close_app"}),
    ("close the YouTube tab", {"close_tab", "list_tabs"}),
    ("what's on my screen?", {"see_screen"}),
    ("find my resume file", {"find_files"}),
    ("open D:\\", {"open_path"}),
    ("read notes.txt", {"read_file", "find_files", "list_files"}),
    ("create a file called todo.txt that says buy milk", {"write_file"}),
    ("run git status", {"run_command"}),
    ("what's due this week?", {"get_deadlines"}),
    ("I finished lab 2", {"mark_assignment"}),
    ("send a test reminder", {"test_reminder"}),
    ("what does the course outline say about late labs?", {"search_courses"}),
    ("remind me tomorrow at 3pm to call the bank", {"add_reminder"}),
    ("list my reminders", {"list_reminders"}),
    ("cancel the bank reminder", {"cancel_reminder"}),
    ("remember that my favorite editor is VS Code", {"remember"}),
    ("what do you remember about me?", {"list_memory"}),
    ("what did we talk about last time?", {"search_chats"}),
    ("check my email", {"gmail_search"}),
    ("open LM Studio, go to the library and load a model", {"open_app", "app_read"}),
    ("open my ChatGPT chat", {"read_page", "list_tabs", "open_url"}),
    ("use your browser to check the news", {"browser_open"}),
    ("what is 12 times 8?", {NONE}),
    ("tell me a short joke", {NONE}),
    ("thanks, that's all", {NONE}),
]


def messages_for(message: str, cloud: bool) -> list[dict]:
    """The same system prompt as a chat, without saved notes or instructions."""
    try:
        folders = ", ".join(map(str, workspace.allowed_folders())) or "none"
    except tools.ToolError:
        folders = "none"
    if cloud:
        folders = "the user's allowed folders (use relative paths)"
    system = SYSTEM_PROMPT.format(today=date.today().isoformat(),
                                  apps=", ".join(tools.load_apps()), folders=folders)
    return [{"role": "system", "content": system}, {"role": "user", "content": message}]


async def choose(client: LMStudio, model: str, message: str) -> str:
    """The first tool the model calls, offered the same way a chat offers tools."""
    allowed = tools.allowed_tools(message, False)
    every = [s for s in tools.SCHEMAS if s["function"]["name"] in allowed]
    shown = picker.pick(message, [], allowed)
    schemas = [s for s in every if s["function"]["name"] in shown]
    if len(schemas) < len(every):
        schemas.append(picker.MORE_SCHEMA)
    messages = messages_for(message, client.cloud)
    for _ in range(2):
        text, calls = [], []
        async for item in client.stream(model, messages, schemas):
            if isinstance(item, list):
                calls = item
            else:
                text.append(item)
        if not calls:
            return NONE
        name = calls[0]["function"]["name"]
        if name != picker.MORE:
            return name
        schemas = every
        messages += [
            {"role": "assistant", "content": "".join(text), "tool_calls": calls[:1]},
            {"role": "tool", "tool_call_id": calls[0]["id"],
             "content": "All tools are available now. Call the one you need."},
        ]
    return picker.MORE


async def run(client: LMStudio, model: str, pause: float = 0, wait: float = 60, cases=CASES) -> dict:
    results = {}
    for message, right in cases:
        for attempt in (1, 2):
            try:
                got = await choose(client, model, message)
                results[message] = {"got": got, "ok": got in right}
                break
            except LLMError as error:
                if "limit reached" in str(error) and attempt == 1:
                    print(f"  Limit reached, waiting {wait:.0f} seconds...")
                    await asyncio.sleep(wait)
                    continue
                results[message] = {"got": None, "ok": False, "error": str(error)}
                break
        item = results[message]
        mark = "PASS" if item["ok"] else "ERROR" if item["got"] is None else "FAIL"
        detail = "" if item["ok"] else f"  -> {item.get('error') or 'chose ' + item['got']}"
        print(f"  {mark:5} {message}{detail}")
        await asyncio.sleep(pause)
    return results


def save_and_compare(folder, provider: str, model: str, results: dict) -> list[str]:
    """Keep this run and describe how it differs from the last one with the same model."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "results.jsonl"
    old = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                old.append(json.loads(line))
            except ValueError:
                pass  # a half-written line must not lose the rest
    answered = {m: r["ok"] for m, r in results.items() if r["got"] is not None}
    passed, errors = sum(answered.values()), len(results) - len(answered)
    lines = [f"{provider} ({model}): {passed} of {len(answered)} right"
             + (f", {errors} not answered" if errors else "")]
    before = [r for r in old if r["provider"] == provider and r["model"] == model]
    if before:
        last = before[-1]
        # Only requests answered both times can be compared.
        both = [m for m in answered if last["results"].get(m, {}).get("got") is not None]
        worse = [m for m in both if last["results"][m]["ok"] and not answered[m]]
        better = [m for m in both if not last["results"][m]["ok"] and answered[m]]
        lines.append(f"Since {last['time']}: {len(better)} better, {len(worse)} worse")
        lines += [f"  now wrong: {m}" for m in worse] + [f"  now right: {m}" for m in better]
    if answered:  # a run with no answers says nothing about the model
        record = {"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "provider": provider,
                  "model": model, "results": results}
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record) + "\n")
    return lines


async def main() -> None:
    parser = argparse.ArgumentParser(description="Check that a model picks the right tool.")
    parser.add_argument("provider", nargs="?", default="local", choices=(*PROVIDERS, "all"))
    wanted = parser.parse_args().provider
    settings = load_settings()
    clients = {
        "local": LMStudio(settings.lmstudio_url, settings.model),
        "groq": LMStudio("https://api.groq.com/openai/v1", settings.groq_model,
                         name="Groq", api_key=settings.groq_key),
        "gemini": LMStudio("https://generativelanguage.googleapis.com/v1beta/openai",
                           settings.gemini_model, name="Gemini", api_key=settings.gemini_key),
    }
    summary = []
    for provider in PROVIDERS if wanted == "all" else (wanted,):
        client = clients[provider]
        try:
            model = await client.model()
        except LLMError as error:
            summary.append(f"{provider}: skipped. {error}")
            continue
        print(f"\n{provider} ({model}), {len(CASES)} requests")
        results = await run(client, model, pause=4 if client.cloud else 0)
        summary += save_and_compare(settings.data_dir / "accuracy", provider, model, results)
    print("\n" + "\n".join(summary))


if __name__ == "__main__":
    asyncio.run(main())
