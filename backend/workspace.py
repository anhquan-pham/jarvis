"""File and command tools. Changes are only prepared here; they run after approval."""
import difflib
import json
import os
import signal
import subprocess
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .errors import ToolError

ROOT = Path(__file__).resolve().parent.parent
FOLDERS_FILE = ROOT / "config" / "folders.json"
MAX_READ = 12_000
MAX_WRITE = 100_000
MAX_DIFF = 20_000
COMMAND_TIMEOUT = 60
SECRET_SUFFIXES = (".pem", ".key", ".pfx", ".p12")


@dataclass
class Pending:
    """An action waiting for the user's decision."""
    title: str
    detail: str
    execute: Callable[[], str]
    target: str = ""  # a site or app the user can allow, like "site:github.com" or "app:notepad"
    risky: bool = False  # sends, buys, deletes and similar: always asks


def allowed_folders() -> list[Path]:
    try:
        items = json.loads(FOLDERS_FILE.read_text(encoding="utf-8-sig"))
        return [Path(p).resolve() for p in items if Path(p).is_absolute() and Path(p).is_dir()]
    except FileNotFoundError:
        return []
    except (ValueError, TypeError, OSError):
        raise ToolError("config/folders.json could not be read. Check its format.") from None


def resolve(path: str) -> Path:
    """Turn a path into a real one and make sure the assistant may touch it."""
    folders = allowed_folders()
    if not folders:
        raise ToolError("No folders are allowed yet. Add one to config/folders.json.")
    target = Path(path)
    if not target.is_absolute():
        target = folders[0] / target
    target = target.resolve()  # follows links and removes ".."
    if not any(target.is_relative_to(folder) for folder in folders):
        raise ToolError("That path is outside the allowed folders.")
    if target.is_relative_to(ROOT):
        raise ToolError("JARVIS cannot access its own project folder.")
    for part in target.parts:
        # Windows ignores trailing dots and spaces, and ":" opens hidden streams.
        name = part.lower().rstrip(". ")
        if part != target.anchor and ":" in part:
            raise ToolError("That file name is not allowed.")
        if name == ".git" or name.startswith((".env", "id_rsa", "id_ed25519")) or name.endswith(SECRET_SUFFIXES):
            raise ToolError("That file may hold secrets or Git data, so it is blocked.")
    return target


def check_visible(text: str) -> None:
    """Refuse hidden characters, so what is shown is what gets saved or run."""
    for char in text:
        if char not in "\n\t" and unicodedata.category(char) in ("Cc", "Cf"):
            raise ToolError("The text contains hidden characters, so it was refused.")


def load(path: Path) -> tuple[str, str, str]:
    """Return (text with \\n line endings, original line ending, encoding)."""
    try:
        if path.stat().st_size > MAX_WRITE:
            raise ToolError("That file is too large.")
        data = path.read_bytes()
        encoding = "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8"
        text = data.decode(encoding)
    except UnicodeDecodeError:
        raise ToolError("That is not a UTF-8 text file.") from None
    except OSError:
        raise ToolError("That file could not be read.") from None
    newline = "\r\n" if "\r\n" in text else "\n"
    return text.replace("\r\n", "\n"), newline, encoding


def list_files(path: str = ".") -> str:
    folder = resolve(path)
    if not folder.is_dir():
        raise ToolError("That is not a folder.")
    names = sorted(p.name + ("/" if p.is_dir() else "") for p in folder.iterdir())
    return f"Folder {folder}:\n" + ("\n".join(names[:200]) or "(empty)")


def read_file(path: str) -> str:
    target = resolve(path)
    if not target.is_file():
        raise ToolError("That file does not exist.")
    text = load(target)[0]
    cut = "\n[file cut here: too long to show in full]" if len(text) > MAX_READ else ""
    return text[:MAX_READ] + cut


def _change(path: str, target: Path, before: str | None, after: str, newline: str, encoding: str) -> Pending:
    check_visible(after)
    if len(after) > MAX_WRITE:
        raise ToolError("That content is too large.")
    diff = "\n".join(difflib.unified_diff(
        (before or "").splitlines(), after.splitlines(), "before", "after", lineterm=""))
    if not diff:
        raise ToolError("That would not change the file.")
    if len(diff) > MAX_DIFF:
        raise ToolError("The change is too large to review. Make it in smaller steps.")

    def execute() -> str:
        # The file must still be what the user saw when approving.
        if resolve(path) != target or (load(target)[0] if target.exists() else None) != before:
            raise ToolError("The file changed while waiting, so nothing was written.")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(after.replace("\n", newline).encode(encoding))
        except OSError:
            raise ToolError("The file could not be written.") from None
        return f"Saved {target}"

    title = ("Edit file " if before is not None else "Create file ") + str(target)
    return Pending(title, diff, execute)


def write_file(path: str, content: str) -> Pending:
    target = resolve(path)
    if target.is_dir():
        raise ToolError("That is a folder.")
    before, newline, encoding = load(target) if target.exists() else (None, os.linesep, "utf-8")
    return _change(path, target, before, content.replace("\r\n", "\n"), newline, encoding)


def edit_file(path: str, old_text: str, new_text: str) -> Pending:
    target = resolve(path)
    if not target.is_file():
        raise ToolError("That file does not exist.")
    before, newline, encoding = load(target)
    old_text, new_text = old_text.replace("\r\n", "\n"), new_text.replace("\r\n", "\n")
    count = before.count(old_text) if old_text else 0
    if count != 1:
        raise ToolError(f"old_text must appear exactly once, but it appears {count} times. Read the file again.")
    return _change(path, target, before, before.replace(old_text, new_text), newline, encoding)


def _stop(process: subprocess.Popen) -> None:
    """Stop the command and everything it started."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    else:
        os.killpg(process.pid, signal.SIGKILL)


def run_command(command: str, folder: str = ".") -> Pending:
    command = command.replace("\r\n", "\n").strip()
    check_visible(command)
    if not command or len(command) > 2000:
        raise ToolError("The command is empty or too long.")
    where = resolve(folder)
    if not where.is_dir():
        raise ToolError("That folder does not exist.")
    shell = ["powershell", "-NoProfile", "-NonInteractive", "-Command"] if os.name == "nt" else ["/bin/sh", "-c"]

    def execute() -> str:
        try:
            process = subprocess.Popen(
                [*shell, command], cwd=where, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=os.name != "nt",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError:
            raise ToolError("The command could not be started.") from None
        try:
            output = process.communicate(timeout=COMMAND_TIMEOUT)[0]
        except subprocess.TimeoutExpired:
            _stop(process)
            process.communicate()
            raise ToolError(f"Stopped after {COMMAND_TIMEOUT} seconds.") from None
        return f"Exit code {process.returncode}\n{output[-4000:]}"

    return Pending(f"Run command in {where}", command, execute)
