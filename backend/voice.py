"""Speech to text (on this PC) and text to speech (Microsoft Edge voices, online)."""
import io
import os
import re
import threading

_model = None
_lock = threading.Lock()
# Names the speech model would otherwise often mishear.
HOTWORDS = "JARVIS, Groq, Gemini, YouTube, Chrome, Discord, VS Code, Spotify, D2L"


class VoiceError(Exception):
    """A message that is safe to show the user."""


INSTALL = "Voice is not installed. Run: pip install -r requirements-voice.txt"


def transcribe(audio: bytes) -> str:
    global _model
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise VoiceError(INSTALL) from None
    with _lock:
        try:
            if _model is None:
                # CPU keeps the graphics memory free for the chat model.
                _model = WhisperModel(os.getenv("WHISPER_MODEL") or "small.en",
                                      device="cpu", compute_type="int8")
        except Exception:
            raise VoiceError("The speech model could not be loaded. "
                             "The first use needs internet to download it.") from None
        try:
            segments, _ = _model.transcribe(io.BytesIO(audio), vad_filter=True, beam_size=5,
                                            hotwords=HOTWORDS)
            return " ".join(s.text.strip() for s in segments).strip()
        except Exception:
            raise VoiceError("That recording could not be understood.") from None


def speakable(text: str) -> str:
    """Remove things that sound bad when read aloud."""
    text = re.sub(r"```.*?(```|$)", " The code is on screen. ", text, flags=re.S)
    text = re.sub(r"https?://\S+", "a link", text)
    text = re.sub(r"[*_#`>|]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:1500]


async def speak(text: str) -> bytes:
    try:
        import edge_tts
    except ImportError:
        raise VoiceError(INSTALL) from None
    text = speakable(text)
    if not text:
        return b""
    try:
        voice = edge_tts.Communicate(text, os.getenv("TTS_VOICE") or "en-GB-RyanNeural")
        return b"".join([c["data"] async for c in voice.stream() if c["type"] == "audio"])
    except Exception:
        raise VoiceError("Speech could not be created. Check the internet connection.") from None
