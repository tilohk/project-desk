"""Protection for an API that only listens on localhost (docs/threat-model.md, T11 and T14).

Binding to 127.0.0.1 keeps other machines out, but any website open in my browser can still
send requests to http://127.0.0.1:8765. Two checks close that gap:

* **Host check** (DNS rebinding): a malicious domain can resolve to 127.0.0.1, but the browser
  still sends that domain as the Host header. Only loopback host names are accepted.
* **Cross-site writes**: browsers attach an Origin header to cross-site POST/PUT/PATCH/DELETE
  requests. Writes are refused when the Origin is not the app's own. Writes must also be JSON,
  which a plain HTML form cannot send without a CORS preflight that this API never approves.
"""

from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})

#: The UI only loads its own scripts and styles and talks to its own API. Rendering project data
#: (track names etc.) can therefore never pull in or run anything from elsewhere.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
    "form-action 'self'"
)
#: The interactive API docs load their assets from a CDN and get no CSP.
_DOCS_PATHS = ("/docs", "/openapi.json")
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def _host_name(host_header: str) -> str:
    if host_header.startswith("["):  # IPv6 literal, e.g. [::1]:8765
        return host_header.split("]")[0] + "]"
    return host_header.rsplit(":", 1)[0] if host_header.count(":") == 1 else host_header


class LocalRequestGuard(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, *, allowed_origins: frozenset[str]) -> None:
        super().__init__(app)
        self._allowed_origins = allowed_origins

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        host = _host_name(request.headers.get("host", ""))
        if host not in LOOPBACK_HOSTS:
            return _refuse("host not allowed")

        if request.method not in SAFE_METHODS:
            origin = request.headers.get("origin")
            if origin is not None and origin not in self._allowed_origins:
                return _refuse("cross-site request refused")
            has_body = request.headers.get("content-length", "0") != "0" or (
                "transfer-encoding" in request.headers
            )
            content_type = request.headers.get("content-type", "")
            if has_body and content_type.split(";")[0].strip() != "application/json":
                return JSONResponse({"detail": "body must be JSON"}, status_code=415)

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if not request.url.path.startswith(_DOCS_PATHS):
            response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        return response


def allowed_origins_for(port: int, extra: tuple[str, ...] = ()) -> frozenset[str]:
    """The app's own origins on loopback, plus e.g. the Vite dev server."""
    origins = {f"http://{host}:{port}" for host in ("127.0.0.1", "localhost", "[::1]")}
    for origin in extra:
        parts = urlsplit(origin)
        if parts.hostname not in {"127.0.0.1", "localhost", "::1"}:
            msg = f"extra origin must be on loopback: {origin!r}"
            raise ValueError(msg)
        origins.add(origin)
    return frozenset(origins)


def _refuse(reason: str) -> Response:
    return JSONResponse({"detail": reason}, status_code=403)
