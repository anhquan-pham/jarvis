import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    port: int
    token: str
    lmstudio_url: str
    model: str
    data_dir: Path
    frontend_dir: Path = ROOT / "frontend"
    extension_token: str = ""
    groq_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    gemini_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    notes_to_cloud: bool = False


def load_token(data_dir: Path, name: str = "token") -> str:
    """Create a random token on first run and reuse it afterwards."""
    path = data_dir / name
    if path.exists():
        token = path.read_text(encoding="utf-8").strip()
        if token:
            return token
    token = secrets.token_urlsafe(32)
    path.write_text(token, encoding="utf-8")
    return token


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    data_dir = ROOT / "data"
    data_dir.mkdir(exist_ok=True)
    return Settings(
        port=int(os.getenv("JARVIS_PORT", "8000")),
        token=load_token(data_dir),
        extension_token=load_token(data_dir, "extension_token"),
        lmstudio_url=os.getenv("LMSTUDIO_URL", "http://127.0.0.1:1234/v1").rstrip("/"),
        model=os.getenv("LMSTUDIO_MODEL", "").strip(),
        data_dir=data_dir,
        groq_key=os.getenv("GROQ_API_KEY", "").strip(),
        groq_model=os.getenv("GROQ_MODEL", "").strip() or Settings.groq_model,
        gemini_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "").strip() or Settings.gemini_model,
        notes_to_cloud=os.getenv("JARVIS_NOTES_TO_CLOUD", "").strip() == "1",
    )
