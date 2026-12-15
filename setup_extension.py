"""Write the private settings file the Chrome extension needs."""
import json

from backend.config import ROOT, load_settings

settings = load_settings()
config = {"port": settings.port, "token": settings.extension_token}
(ROOT / "extension" / "config.js").write_text(f"const JARVIS = {json.dumps(config)};\n", encoding="utf-8")
print(f"Done. In Chrome open chrome://extensions, turn on Developer mode,\n"
      f"click 'Load unpacked' and choose:\n  {ROOT / 'extension'}")
