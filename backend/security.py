"""Checks that stop other websites and other hosts from using the backend."""
import secrets

from fastapi import Request
from fastapi.responses import JSONResponse

HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def install_security(app, port: int, token: str, extension_token: str = "") -> None:
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    origins = {f"http://{h}" for h in hosts}

    def reject(status: int, message: str) -> JSONResponse:
        return JSONResponse({"error": message}, status_code=status, headers=HEADERS)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # Host check blocks DNS rebinding; Origin check blocks other websites.
        if request.headers.get("host", "") not in hosts:
            return reject(403, "Host not allowed")
        origin = request.headers.get("origin")
        # The extension has its own token, which works only for /ext/ paths.
        if request.url.path.startswith("/ext/"):
            given = request.headers.get("x-jarvis-extension", "")
            if origin is not None and not origin.startswith("chrome-extension://"):
                return reject(403, "Origin not allowed")
            if not extension_token or not secrets.compare_digest(given.encode(), extension_token.encode()):
                return reject(401, "Missing or wrong token")
            return await call_next(request)
        if origin is not None and origin not in origins:
            return reject(403, "Origin not allowed")
        if request.url.path.startswith("/api/"):
            given = request.headers.get("x-jarvis-token", "")
            if not secrets.compare_digest(given.encode(), token.encode()):
                return reject(401, "Missing or wrong token")
        response = await call_next(request)
        response.headers.update(HEADERS)
        return response
