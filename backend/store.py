"""Conversation history in SQLite."""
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

    def _run(self, sql: str, args: tuple = ()) -> list:
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(sql, args).fetchall()

    def add(self, conversation_id: str, role: str, content: str) -> None:
        self._run(
            "INSERT INTO messages (conversation_id, role, content) VALUES (?, ?, ?)",
            (conversation_id, role, content),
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
        rows = self._run(
            "SELECT role, content FROM messages WHERE conversation_id = ? "
            "ORDER BY id DESC LIMIT ?",
            (conversation_id, limit),
        )
        return [{"role": role, "content": content} for role, content in reversed(rows)]
