"""Questions about course files. Read-only, and only PDF, Word and text files inside one folder."""
import os
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from .errors import ToolError

DEFAULT_FOLDER = "D:/IT/SAIT"
KINDS = (".pdf", ".docx", ".txt", ".md")
SKIP = {"node_modules", "venv", ".venv", ".git", "__pycache__", "bin", "obj", "dist", "build"}
MAX_FILES = 2000
MAX_SIZE = 30_000_000
PART = 1200  # characters in one passage
SHOWN = 4  # passages per search
PAGE = 4000  # characters per read, so a small model can hold it
STOP = {"the", "and", "for", "with", "what", "does", "about", "from", "that", "this", "how", "are", "was",
        "course", "file", "files", "notes", "say", "says", "explain"}

_cache: dict[Path, tuple[float, list[str]]] = {}


def folder() -> Path:
    path = Path(os.getenv("COURSE_FOLDER", "").strip() or DEFAULT_FOLDER)
    if not path.is_dir():
        raise ToolError(f"The course folder {path} was not found. Set COURSE_FOLDER in the .env file.")
    return path.resolve()


def _files(root: Path) -> list[Path]:
    found = []
    for here, folders, names in os.walk(root):
        folders[:] = sorted(f for f in folders if f.lower() not in SKIP and not f.startswith("."))
        for name in sorted(names):
            path = Path(here, name)
            # "~$" files are Word's lock files. A link must not lead outside the folder.
            if path.suffix.lower() in KINDS and not name.startswith("~$") and path.resolve().is_relative_to(root):
                found.append(path)
                if len(found) >= MAX_FILES:
                    return found
    return found


def _docx(path: Path) -> str:
    word = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as file:
        if file.getinfo("word/document.xml").file_size > MAX_SIZE:
            return ""
        root = ElementTree.fromstring(file.read("word/document.xml"))
    return "\n".join("".join(t.text or "" for t in p.iter(word + "t")) for p in root.iter(word + "p"))


def _extract(path: Path) -> str:
    kind = path.suffix.lower()
    if kind == ".pdf":
        from pypdf import PdfReader

        return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
    if kind == ".docx":
        return _docx(path)
    return path.read_text(encoding="utf-8", errors="replace")


def _parts(path: Path) -> list[str]:
    """The file's text in passages. Kept until the file changes."""
    try:
        stat = path.stat()
        if path in _cache and _cache[path][0] == stat.st_mtime:
            return _cache[path][1]
        text = _extract(path) if stat.st_size <= MAX_SIZE else ""
    except Exception:  # a damaged or locked file must not stop the search
        return []
    text = re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n", text)).strip()
    parts = []
    while text:
        cut = len(text) if len(text) <= PART else max(text.rfind("\n", 0, PART), text.rfind(" ", 0, PART))
        cut = cut if cut > PART // 2 else min(PART, len(text))
        parts.append(text[:cut].strip())
        text = text[cut:].strip()
    _cache[path] = (stat.st_mtime, parts)
    return parts


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def search_courses(query: str) -> str:
    words = {w for w in _words(query) if len(w) > 1 and w not in STOP}
    if not words:
        raise ToolError("Give a few words about the topic or the file name.")
    root = folder()
    hits, named = [], []
    for path in _files(root):
        name = path.relative_to(root).as_posix()
        in_name = words & set(_words(name))
        if in_name:
            named.append((len(in_name), name))
        for number, part in enumerate(_parts(path), 1):
            found = _words(part)
            matched = words & set(found)
            if matched:  # more different words first, then matching file names, then repeats
                score = (len(matched), len(in_name), sum(min(found.count(w), 5) for w in matched))
                hits.append((score, name, number, part))
    if not hits and not named:
        return "Nothing in the course files matches."
    out = [f"File: {name} (passage {number})\n{part}" for _, name, number, part in
           sorted(hits, key=lambda h: h[0], reverse=True)[:SHOWN]]
    if named:
        out.append("Files with a matching name:\n" + "\n".join(
            name for _, name in sorted(named, key=lambda n: (-n[0], n[1]))[:10]))
    return "\n\n".join(out)


def read_course_file(file: str, page: str = "1") -> str:
    root = folder()
    path = (root / file.strip()).resolve()
    if not path.is_relative_to(root) or path.suffix.lower() not in KINDS or not path.is_file():
        raise ToolError("Give a file name exactly as search_courses showed it.")
    text = "\n".join(_parts(path))
    if not text:
        raise ToolError("No text could be read from that file. It may be a scan or damaged.")
    pages = (len(text) - 1) // PAGE + 1
    try:
        number = min(max(int(page), 1), pages)
    except ValueError:
        number = 1
    return f"{file} (page {number} of {pages})\n{text[(number - 1) * PAGE:number * PAGE]}"
