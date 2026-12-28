"""Find and open files or folders on any drive of this PC. Reading and editing stay in workspace.py."""
import os
import subprocess
import sys
import time
from pathlib import Path

from .errors import ToolError
from .workspace import Pending

# Only these open without asking. Anything else might run code, so it needs approval.
SAFE = set(".txt .md .pdf .docx .xlsx .pptx .csv .png .jpg .jpeg .gif .bmp .webp "
           ".mp3 .wav .flac .m4a .mp4 .mkv .mov .avi".split())
SKIP = {"appdata", "node_modules", "__pycache__", "venv", "$recycle.bin", "windows", "program files",
        "program files (x86)", "programdata", "system volume information", "site-packages"}


def _resolve(path: str) -> Path:
    path = path.strip().strip('"')
    # Network paths can send your Windows login details to another computer.
    if path.startswith(("\\\\", "//")):
        raise ToolError("Network paths are not allowed.")
    first, _, rest = path.replace("\\", "/").partition("/")
    if first.lower() in ("desktop", "documents", "downloads", "pictures", "music", "videos"):
        folder = first.capitalize()
        base = next((p for p in (Path.home() / folder, Path.home() / "OneDrive" / folder) if p.is_dir()),
                    Path.home() / folder)
        target = base / rest
    else:
        target = Path(path).expanduser()
        if not target.is_absolute():
            raise ToolError("Give a full path, or use find_files to look it up.")
    target = target.resolve()
    if str(target).startswith(("\\\\", "//")):
        raise ToolError("Network paths are not allowed.")
    if not target.exists():
        raise ToolError("That file or folder does not exist. Use find_files to look it up.")
    return target


def _explorer_windows():
    """The open File Explorer windows and the user32 library, or nothing outside Windows."""
    if os.name != "nt":
        return [], None
    import ctypes

    import comtypes
    import comtypes.client

    comtypes.CoInitialize()  # tools run on worker threads
    shell = comtypes.client.CreateObject("Shell.Application", dynamic=True)
    return list(shell.Windows()), ctypes.windll.user32


def _reuse_explorer(folder: Path) -> bool:
    """Show the folder in the File Explorer window used last, instead of opening another one."""
    try:
        windows, user32 = _explorer_windows()
        explorers = {int(w.HWND): w for w in windows
                     if str(w.FullName).lower().endswith("explorer.exe")}
        if not explorers:
            return False
        handle = user32.GetTopWindow(None)  # walk from the front window to the back
        while handle and handle not in explorers:
            handle = user32.GetWindow(handle, 2)  # GW_HWNDNEXT
        if not handle:
            return False
        explorers[handle].Navigate(str(folder))
        if user32.IsIconic(handle):
            user32.ShowWindow(handle, 9)  # SW_RESTORE
        user32.SetForegroundWindow(handle)
        return True
    except Exception:  # COM raises many error types; a new window still works
        return False


def _start(target: Path) -> str:
    if target.is_dir() and _reuse_explorer(target):
        return f"Opened {target} in the same File Explorer window"
    try:
        if os.name == "nt":
            os.startfile(target)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(target)])
    except OSError:
        raise ToolError("It could not be opened.") from None
    return f"Opened {target}"


def open_path(path: str, ask: bool = False):
    target = _resolve(path)
    if not ask and (target.is_dir() or target.suffix.lower() in SAFE):
        return _start(target)

    def execute() -> str:
        if _resolve(str(target)) != target:
            raise ToolError("The file changed, so it was not opened.")
        return _start(target)

    warning = "" if target.is_dir() or target.suffix.lower() in SAFE else "\nThis may run a program."
    return Pending("Open on this PC", f"{target}{warning}", execute)


def _roots() -> list[Path]:
    """Where to look, most likely first: your usual folders, the rest of your user folder, then every drive."""
    home = Path.home()
    roots = [home / n for n in ("Desktop", "Documents", "Downloads", "OneDrive", "Projects")]
    roots.append(home)
    if os.name == "nt":
        roots += [Path(f"{c}:/") for c in "CDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.isdir(f"{c}:/")]
    else:
        roots.append(Path("/"))
    return [r for r in roots if r.is_dir()]


def find_files(name: str) -> str:
    """Search your user folder, then every drive, by name. All words must match.

    Stops after 15 results or 25 seconds.
    """
    words = name.lower().split()
    if not words or sum(map(len, words)) < 2:
        raise ToolError("Give at least two letters of the name.")
    found, seen, deadline = [], set(), time.monotonic() + 25
    for root in _roots():
        for folder, folders, names in os.walk(root):
            real = os.path.normcase(folder)
            if real in seen:  # already searched as part of an earlier, narrower root
                folders[:] = []
                continue
            seen.add(real)
            folders[:] = [f for f in folders if not f.startswith(".") and f.lower() not in SKIP]
            for n in folders + names:
                lowered = n.lower()
                if all(w in lowered for w in words):
                    found.append(os.path.join(folder, n))
            if len(found) >= 15 or time.monotonic() > deadline:
                return "\n".join(found[:15]) + ("" if len(found) >= 15 else "\n(Search timed out; results may be incomplete.)")
    return "\n".join(found[:15]) or f"Nothing named like '{name}' was found on this PC."
