"""Conversation history in SQLite."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path


class Store:
    def __init__(self, path: Path):
        self.path = path
        self._run(
            "CREATE TABLE IF NOT EXISTS messages ("
            "id INTEGER PRIMARY KEY, conversation_id TEXT NOT NULL, "
            "role TEXT NOT NULL, content TEXT NOT NULL, "
            "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        self._run(
            "CREATE TABLE IF NOT EXISTS tool_log ("
            "id INTEGER PRIMARY KEY, conversation_id TEXT NOT NULL, "
            "tool TEXT NOT NULL, arguments TEXT NOT NULL, ok INTEGER NOT NULL, "
            "result TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        # Older databases do not have the column for the actions behind a reply.
        if "calls" not in [column[1] for column in self._run("PRAGMA table_info(messages)")]:
            self._run("ALTER TABLE messages ADD COLUMN calls TEXT")

    def _run(self, sql: str, args: tuple = ()) -> list:
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(sql, args).fetchall()

    def add(self, conversation_id: str, role: str, content: str, calls: list | None = None) -> None:
        """`calls` holds (tool call, succeeded) for each action run to produce this reply."""
        self._run(
            "INSERT INTO messages (conversation_id, role, content, calls) VALUES (?, ?, ?, ?)",
            (conversation_id, role, content, json.dumps(calls) if calls else None),
        )

    def log_tool(self, conversation_id: str, tool: str, arguments: str, ok: bool, result: str) -> None:
        self._run(
            "INSERT INTO tool_log (conversation_id, tool, arguments, ok, result) "
            "VALUES (?, ?, ?, ?, ?)",
            (conversation_id, tool, arguments[:1000], int(ok), result[:1000]),
        )

    def recent_tools(self, limit: int = 100) -> list:
        return self._run(
            "SELECT tool, arguments, ok, result, created_at FROM tool_log ORDER BY id DESC LIMIT ?",
            (limit,),
        )

    def history(self, conversation_id: str, limit: int = 20) -> list[dict]:
        """The last messages, with the actions behind each reply shown as real tool calls.

        Without them a model sees only "Done" and may answer a repeated request the
        same way without doing anything.
        """
        rows = self._run(
            "SELECT id, role, content, calls FROM messages WHERE conversation_id = ? "
            "ORDER BY id DESC LIMIT ?",
            (conversation_id, limit),
        )
        messages = []
        for row, role, content, saved in reversed(rows):
            if saved:
                done = [({**call, "id": f"past_{row}_{i}"}, ok)
                        for i, (call, ok) in enumerate(json.loads(saved))]
                messages.append({"role": "assistant", "content": "",
                                 "tool_calls": [call for call, _ in done]})
                messages.extend(
                    {"role": "tool", "tool_call_id": call["id"],
                     "content": "Succeeded." if ok else "Failed or not allowed."}
                    for call, ok in done)
            messages.append({"role": role, "content": content})
        return messages
