"""Open the JARVIS Chrome profile normally, so you can sign in yourself."""
import subprocess

from backend.browser import PROFILE, chrome_path

chrome = chrome_path()
if chrome is None:
    raise SystemExit("Chrome was not found.")
PROFILE.mkdir(parents=True, exist_ok=True)
subprocess.Popen([chrome, f"--user-data-dir={PROFILE}", "--no-first-run"])
print("Sign in to the accounts JARVIS needs, then close that Chrome window.")
