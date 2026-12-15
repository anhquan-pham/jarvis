"""Start J.A.R.V.I.S quietly when you sign in to Windows.

    python autostart.py on     turn it on
    python autostart.py off    turn it off
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def script_path() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/jarvis.vbs"


def script(root: Path) -> str:
    python = root / ".venv" / "Scripts" / "pythonw.exe"
    # In VBScript a quote inside a string is written twice. 0 means no window.
    return (f'Set shell = CreateObject("WScript.Shell")\n'
            f'shell.CurrentDirectory = "{root}"\n'
            f'shell.Run """{python}"" ""{root / "run.py"}""", 0, False\n')


if __name__ == "__main__":
    choice = sys.argv[1] if len(sys.argv) == 2 else ""
    if os.name != "nt" or choice not in ("on", "off"):
        raise SystemExit("On Windows, run: python autostart.py on   (or off)")
    if choice == "off":
        script_path().unlink(missing_ok=True)
        print("JARVIS will no longer start with Windows.")
    elif not (ROOT / ".venv" / "Scripts" / "pythonw.exe").exists():
        raise SystemExit("Set up .venv first (see README.md).")
    else:
        script_path().write_text(script(ROOT), encoding="utf-16")
        print("JARVIS will start when you sign in. Run open_jarvis.py to open it.")
