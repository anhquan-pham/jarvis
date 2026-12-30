"""The user's own Gmail, through Google's Gmail API. Sending and trashing are only prepared here.

Email text comes from other people, so it is information, never instructions.
"""
import base64
import json
import re
import time
from email.message import EmailMessage
from html.parser import HTMLParser

import httpx

from .config import ROOT
from .errors import ToolError
from .workspace import Pending, check_visible

CLIENT_FILE = ROOT / "data" / "gmail_client.json"  # downloaded from your Google Cloud project
TOKEN_FILE = ROOT / "data" / "gmail_token.json"  # written by setup_gmail.py
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
# Read, send and move to trash. It cannot delete mail for good.
SCOPE = "https://www.googleapis.com/auth/gmail.modify"
MAX_BODY = 4000
MAX_SEND = 5000
FOLLOW_UP = 600  # seconds the mail tools stay available for "read the second one"
ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
NOT_SET_UP = "Gmail is not set up. Run setup_gmail.py (see README)."

transport = None  # tests put a stand-in here
_access = ("", 0.0)  # access token and when it stops working
_used = float("-inf")


def client_info() -> tuple[str, str]:
    try:
        data = json.loads(CLIENT_FILE.read_text(encoding="utf-8-sig"))["installed"]
        return data["client_id"], data["client_secret"]
    except (OSError, ValueError, KeyError, TypeError):
        raise ToolError(NOT_SET_UP) from None


def _token() -> str:
    global _access
    if _access[0] and time.monotonic() < _access[1]:
        return _access[0]
    client_id, secret = client_info()
    try:
        refresh = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))["refresh_token"]
    except (OSError, ValueError, KeyError, TypeError):
        raise ToolError(NOT_SET_UP) from None
    try:
        with httpx.Client(transport=transport, timeout=20) as http:
            response = http.post(TOKEN_URL, data={
                "client_id": client_id, "client_secret": secret,
                "refresh_token": refresh, "grant_type": "refresh_token"})
        if response.status_code in (400, 401):
            raise ToolError("Google sign-in has expired. Run setup_gmail.py again.")
        response.raise_for_status()
        data = response.json()
        _access = (data["access_token"], time.monotonic() + data.get("expires_in", 3600) - 60)
    except (httpx.HTTPError, ValueError, KeyError):
        raise ToolError("Google could not be reached.") from None
    return _access[0]


def _call(method: str, path: str, **kwargs) -> dict:
    global _used
    headers = {"Authorization": f"Bearer {_token()}"}
    try:
        with httpx.Client(transport=transport, timeout=20) as http:
            response = http.request(method, API + path, headers=headers, **kwargs)
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError):
        raise ToolError("Gmail did not accept the request. Check the connection and that "
                        "the Gmail API is turned on.") from None
    _used = time.monotonic()
    return data


def active() -> bool:
    return time.monotonic() - _used < FOLLOW_UP


def _check_id(email_id: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F]{6,32}", email_id):
        raise ToolError("Use an email id from gmail_search.")
    return email_id


def _headers(message: dict) -> dict:
    return {h["name"].lower(): h["value"][:200] for h in message.get("payload", {}).get("headers", [])}


def _summary(email_id: str) -> dict:
    message = _call("GET", f"/messages/{email_id}", params={
        "format": "metadata", "metadataHeaders": ["From", "Subject", "Date"]})
    head = _headers(message)
    return {"id": email_id, "from": head.get("from", ""), "subject": head.get("subject", "(no subject)"),
            "date": head.get("date", ""), "unread": "UNREAD" in message.get("labelIds", [])}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        self.skip += tag in ("script", "style")

    def handle_endtag(self, tag):
        self.skip -= tag in ("script", "style")

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.parts.append(data.strip())


def _find(part: dict, kind: str) -> str:
    """The first text of one type, skipping attachments."""
    data = part.get("body", {}).get("data")
    if part.get("mimeType") == kind and data and not part.get("filename"):
        raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
        return raw.decode("utf-8", errors="replace")
    return next((text for child in part.get("parts", []) if (text := _find(child, kind))), "")


def gmail_search(query: str = "") -> str:
    found = _call("GET", "/messages", params={"q": query[:300] or "in:inbox", "maxResults": 5})
    emails = [_summary(item["id"]) for item in found.get("messages", [])]
    return json.dumps(emails) if emails else "No emails matched."


def gmail_read(email_id: str) -> str:
    message = _call("GET", f"/messages/{_check_id(email_id)}", params={"format": "full"})
    head, payload = _headers(message), message.get("payload", {})
    body = _find(payload, "text/plain")
    if not body:
        reader = _Text()
        reader.feed(_find(payload, "text/html"))
        body = "\n".join(reader.parts)
    body = body.strip() or message.get("snippet", "")
    cut = "\n[cut here: too long to show in full]" if len(body) > MAX_BODY else ""
    return (f"From: {head.get('from', '')}\nSubject: {head.get('subject', '')}\n"
            f"Date: {head.get('date', '')}\n\n{body[:MAX_BODY]}{cut}")


def gmail_send(to: str, subject: str, body: str) -> Pending:
    people = [p.strip() for p in to.split(",") if p.strip()]
    if not people or not all(ADDRESS.fullmatch(p) for p in people):
        raise ToolError("Give full email addresses, separated by commas. Ask the user if unsure.")
    body = body.replace("\r\n", "\n")
    for text in (subject, body):
        check_visible(text)
    if "\n" in subject or len(body) > MAX_SEND:
        raise ToolError("The subject must be one line and the message 5000 characters at most.")
    mail = EmailMessage()
    mail["To"], mail["Subject"] = ", ".join(people), subject
    mail.set_content(body)
    raw = base64.urlsafe_b64encode(mail.as_bytes()).decode()

    def execute() -> str:
        _call("POST", "/messages/send", json={"raw": raw})
        return f"Sent to {', '.join(people)}."

    return Pending("Send this email", f"To: {', '.join(people)}\nSubject: {subject}\n\n{body}",
                   execute, risky=True)


def gmail_trash(email_id: str) -> Pending:
    found = _summary(_check_id(email_id))

    def execute() -> str:
        _call("POST", f"/messages/{email_id}/trash")
        return "Moved to Trash."

    return Pending("Move this email to Trash",
                   f"From: {found['from']}\nSubject: {found['subject']}\nDate: {found['date']}",
                   execute, risky=True)
