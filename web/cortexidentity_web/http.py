"""Routes WSGI réservées au même hôte HTTPS. Aucun CORS."""

import json
from collections.abc import Callable, Iterable
from http.cookies import SimpleCookie
from typing import TYPE_CHECKING

from .identity import Operation, Session
from .pilot import Pilot

if TYPE_CHECKING:
    from _typeshed.wsgi import StartResponse, WSGIEnvironment


def _cookie(name: str, value: str, age: int) -> str:
    return f"__Host-{name}={value}; Path=/; Max-Age={age}; Secure; HttpOnly; SameSite=Strict"


class Adapter:
    def __init__(
        self,
        pilot: Pilot,
        *,
        visible: Callable[[Session], bool],
        operation: Callable[[Session], Operation],
        allowed: Callable[[Session, Operation], bool],
        commit: Callable[[Operation], None],
    ):
        self.pilot = pilot
        self.visible = visible
        self.operation = operation
        self.allowed = allowed
        self.commit = commit

    def _route(
        self, path: str, token: str, ticket: str, body: str
    ) -> tuple[str, list[str]]:
        p = self.pilot
        if path == "/login/options":
            new, options = p.login_options()
            return options, [_cookie("challenge", new, 60)]
        if path == "/login":
            fresh = p.login(ticket, body)
            p.logout(token)
            return "{}", [_cookie("challenge", "", 0), _cookie("session", fresh, 300)]
        if path == "/logout":
            p.logout(token)
            return "{}", [_cookie("session", "", 0)]
        current = p.session(token)
        if path == "/status":
            if self.visible(current) is not True or p.session(token) != current:
                raise PermissionError
            return json.dumps({"reference": current.reference}), []
        if path == "/enroll":
            p.enroll(current.identity.account.subject, body, token)
            return "{}", []
        for action in ("add", "recover"):
            if path == "/" + action + "/options":
                return p.manage(token, action), []
            if path == "/" + action:
                result = p.manage(token, action, body)
                return result, [
                    _cookie("session", "", 0)
                ] if action == "recover" else []
        if path in ("/confirm/options", "/confirm"):
            operation = self.operation(current)
            if (
                operation.channel == "account"
                or self.allowed(current, operation) is not True
            ):
                raise PermissionError
            if path.endswith("/options"):
                return p.begin(token, operation), []
            p.execute(token, operation, body, self.allowed, self.commit)
            return "{}", []
        raise PermissionError

    def __call__(
        self, environ: "WSGIEnvironment", start_response: "StartResponse"
    ) -> Iterable[bytes]:
        headers = [
            ("Content-Type", "application/json"),
            ("Cache-Control", "no-store"),
            ("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"),
            ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"),
        ]
        try:
            if (
                environ["wsgi.url_scheme"] != "https"
                or environ["HTTP_HOST"] != self.pilot.http_host
                or environ["REQUEST_METHOD"] != "POST"
                or environ["HTTP_ORIGIN"] != self.pilot.origin
                or environ["HTTP_X_CORTEX_REQUEST"] != "1"
                or environ["CONTENT_TYPE"] != "application/json"
                or environ.get("QUERY_STRING")
                or "HTTP_TRANSFER_ENCODING" in environ
            ):
                raise PermissionError
            size = int(environ["CONTENT_LENGTH"])
            if not 0 < size <= 65536:
                raise PermissionError
            raw = environ["wsgi.input"].read(size)
            if len(raw) != size:
                raise PermissionError
            cookies = SimpleCookie()
            cookies.load(environ.get("HTTP_COOKIE", ""))
            result, extra = self._route(
                environ["PATH_INFO"],
                cookies["__Host-session"].value if "__Host-session" in cookies else "",
                cookies["__Host-challenge"].value
                if "__Host-challenge" in cookies
                else "",
                raw.decode("utf-8"),
            )
        except Exception:  # noqa: BLE001 - aucune exception du site dans la réponse
            start_response("403 Forbidden", headers)
            return [b"{}"]
        start_response("200 OK", headers + [("Set-Cookie", value) for value in extra])
        return [result.encode()]
