"""Deux consommateurs WSGI fictifs. Ne jamais exposer sur le réseau."""

from collections.abc import Callable, Iterable
from http.cookies import CookieError, SimpleCookie
from secrets import token_urlsafe
from threading import RLock
from time import monotonic
from typing import TYPE_CHECKING

from .identity import Account, Challenge, Identity, Operation, WebAuthority

if TYPE_CHECKING:
    from _typeshed.wsgi import StartResponse, WSGIEnvironment


class FakeProvider:
    """Simule le retour d’une cérémonie approuvée hors du navigateur."""

    def __init__(self) -> None:
        self._proofs: dict[str, Challenge] = {}

    def approve(self, challenge: Challenge) -> str:
        proof = token_urlsafe(32)
        self._proofs[proof] = challenge
        return proof

    def verify(self, challenge: Challenge, proof: str) -> bool:
        return self._proofs.pop(proof, None) == challenge


class Site:
    def __init__(self, host: str, content: str, clock: Callable[[], float] = monotonic):
        self.host = host
        self.origin = "https://" + host
        self.provider = FakeProvider()
        self.authority = WebAuthority(self.origin, self.provider.verify, clock)
        self.permissions: set[tuple[Account, Operation]] = set()
        self.content = content
        self.version = 1
        self.online = True
        self._lock = RLock()

    def login(self, subject: str) -> str:
        """Simulation de connexion réservée au banc de test."""
        if not self.online:
            raise PermissionError
        return self.authority.open_verified(
            Identity(Account(self.origin, subject), "phone", "key", "simulation")
        )

    def operation(self, action: str) -> Operation:
        return Operation(action, "record", self.version, "owner", "web")

    def check(self, token: str, operation: Operation) -> None:
        account = self.authority.resolve(token, self.origin).identity.account
        if (
            not self.online
            or operation.version != self.version
            or (account, operation) not in self.permissions
        ):
            raise PermissionError

    def begin(self, token: str) -> Challenge:
        operation = self.operation("correct")
        self.check(token, operation)
        return self.authority.begin_confirmation(token, operation)

    def correct(self, token: str, proof: str) -> None:
        operation = self.operation("correct")
        self.check(token, operation)
        self.authority.consume_confirmation(token, proof, operation)
        with self._lock:
            self.check(token, operation)
            self.content = "Correction fictive"
            self.version += 1

    def stream(self, token: str) -> Iterable[bytes]:
        return self._response(token, self.operation("read"))

    def __call__(
        self, environ: "WSGIEnvironment", start_response: "StartResponse"
    ) -> Iterable[bytes]:
        headers = [
            ("Cache-Control", "no-store"),
            ("Content-Type", "text/plain; charset=utf-8"),
            ("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"),
        ]
        try:
            if (
                not self.online
                or environ["wsgi.url_scheme"] != "https"
                or environ.get("HTTP_HOST") != self.host
                or environ["PATH_INFO"] != "/record"
                or environ["REQUEST_METHOD"] != "GET"
            ):
                raise PermissionError
            cookies: SimpleCookie = SimpleCookie()
            cookies.load(environ.get("HTTP_COOKIE", ""))
            token = cookies["__Host-session"].value
            operation = self.operation("read")
            self.check(token, operation)
        except (KeyError, PermissionError, CookieError):
            start_response("403 Forbidden", headers)
            return [b""]
        start_response("200 OK", headers)
        return self._response(token, operation)

    def _response(self, token: str, operation: Operation) -> Iterable[bytes]:
        try:
            self.check(token, operation)
            for index, word in enumerate(self.content.split()):
                self.check(token, operation)
                yield (b" " if index else b"") + word.encode()
        except PermissionError:
            return


class Page:
    """Vue simulée, vidée dès le prochain contrôle, même en cas de panne."""

    def __init__(self) -> None:
        self.text = ""

    def refresh(self, fetch: Callable[[], str]) -> None:
        self.text = ""
        try:
            self.text = fetch()
        except (PermissionError, OSError):
            return


def site_a() -> Site:
    return Site("a.test", "Atlas fictif")


def site_b() -> Site:
    return Site("b.test", "Boussole fictive")
