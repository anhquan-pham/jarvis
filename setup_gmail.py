"""Sign in to Gmail once. Saves a private token in data/ for J.A.R.V.I.S."""
import base64
import hashlib
import json
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from backend import gmail
from backend.errors import ToolError


def sign_in() -> None:
    try:
        client_id, client_secret = gmail.client_info()
    except ToolError:
        raise SystemExit(f"Save the client file from Google Cloud as {gmail.CLIENT_FILE} (see README).")
    state, verifier = secrets.token_urlsafe(16), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    answer = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            query = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
            if query.get("state") == state:  # ignore anything that is not Google's reply to us
                answer.update(query)
            self.send_response(200)
            self.send_header("content-type", "text/plain")
            self.end_headers()
            self.wfile.write(b"You can close this tab and go back to J.A.R.V.I.S.")

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        redirect = f"http://127.0.0.1:{server.server_port}"
        url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": client_id, "redirect_uri": redirect, "response_type": "code",
            "scope": gmail.SCOPE, "state": state, "code_challenge": challenge,
            "code_challenge_method": "S256", "access_type": "offline", "prompt": "consent"})
        print("Your browser will open. If it does not, open this address:\n" + url)
        webbrowser.open(url)
        while not answer:
            server.handle_request()
    if "code" not in answer:
        raise SystemExit("Sign-in was cancelled.")
    response = httpx.post(gmail.TOKEN_URL, timeout=20, data={
        "client_id": client_id, "client_secret": client_secret, "code": answer["code"],
        "code_verifier": verifier, "redirect_uri": redirect, "grant_type": "authorization_code"})
    refresh = response.json().get("refresh_token") if response.status_code == 200 else None
    if not refresh:
        raise SystemExit("Google did not return a token. Try again.")
    gmail.TOKEN_FILE.parent.mkdir(exist_ok=True)
    gmail.TOKEN_FILE.write_text(json.dumps({"refresh_token": refresh}), encoding="utf-8")
    print("Done. Restart J.A.R.V.I.S, then ask: check my email")


if __name__ == "__main__":
    sign_in()
