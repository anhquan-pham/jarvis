"""Open the running J.A.R.V.I.S in your browser."""
import webbrowser

from backend.config import load_settings

settings = load_settings()
webbrowser.open(f"http://127.0.0.1:{settings.port}/#token={settings.token}")
