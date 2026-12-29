"""Banc privé facultatif. Aucun accès réseau à l’import."""

import argparse
import io
import json
import os
import ssl
import stat
import subprocess
from collections.abc import Callable, Iterable
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from secrets import token_bytes, token_urlsafe
from socket import socket
from threading import RLock, Timer
from time import monotonic
from typing import TYPE_CHECKING, Any
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer

from .cortexidentity_web.http import Adapter
from .cortexidentity_web.identity import Operation
from .cortexidentity_web.pilot import Pilot
from .cortexidentity_web.registry import Registry

if TYPE_CHECKING:
    from _typeshed.wsgi import StartResponse, WSGIEnvironment


def ts(*args: str) -> dict[str, Any]:
    data = json.loads(
        subprocess.check_output(
            ["tailscale", *args], stderr=subprocess.DEVNULL, timeout=2
        )
    )
    if not isinstance(data, dict):
        raise PermissionError
    return data


def select(status: dict[str, Any], host: str, peer: str) -> tuple[str, list[str]]:
    if (
        not peer
        or status["Self"]["DNSName"].rstrip(".") != host
        or host not in status["CertDomains"]
    ):
        raise PermissionError
    (phone,) = [
        p
        for p in status["Peer"].values()
        if p["Online"] is True and p["OS"] == "iOS" and p["ID"] == peer
    ]
    (address,) = [
        ip
        for ip in status["TailscaleIPs"]
        if ":" not in ip and IPv4Address(ip) in IPv4Network("100.64.0.0/10")
    ]
    return address, phone["TailscaleIPs"]


class Trial(Adapter):
    def __init__(
        self, pilot: Pilot, peer: Callable[[str], bool], *, initial: bool = False
    ):
        self.peer = peer
        self.lock = RLock()
        self.requested = False
        self.armed = initial
        self.receipt = ""
        self.started: float | None = None
        self.blocked: float | None = None
        self.timer: Timer | None = None
        self.version = 1
        super().__init__(
            pilot,
            visible=lambda s: s.identity.account.subject == "fixture",
            operation=lambda _: Operation(
                "correct", "fixture", self.version, "fixture", "web"
            ),
            allowed=lambda s, op: self.visible(s) and op.version == self.version == 1,
            commit=self.correct,
        )

    def correct(self, operation: Operation) -> None:
        if operation.version != self.version:
            raise PermissionError
        self.version += 1

    def interrupt(self, token: str) -> None:
        with self.lock:
            try:
                self.pilot.session(token)
            except PermissionError:
                return
            self.started = monotonic()
            self.pilot.logout(token)
            try:
                self.pilot.session(token)
            except PermissionError:
                self.blocked = monotonic()
                return
            raise PermissionError

    def _route(
        self, path: str, token: str, ticket: str, body: str
    ) -> tuple[str, list[str]]:
        with self.lock:
            if path == "/initial/options" and self.armed and not self.requested:
                self.requested = True
                return self.pilot.bootstrap("fixture"), []
            if path == "/initial" and self.armed and self.requested:
                self.armed = False
                self.pilot.enroll("fixture", body)
                return "{}", []
            if path == "/view":
                current = self.pilot.session(token)
                if not self.visible(current) or self.timer is not None:
                    raise PermissionError
                self.receipt = token_urlsafe(24)
                self.timer = Timer(8, self.interrupt, args=(token,))
                self.timer.daemon = True
                self.timer.start()
                return json.dumps(
                    {
                        "reference": current.reference,
                        "receipt": self.receipt,
                        "text": "Atlas fictif"
                        if self.version == 1
                        else "Atlas fictif corrigé",
                    }
                ), []
            if path == "/masked":
                if (
                    self.started is None
                    or self.blocked is None
                    or not self.receipt
                    or json.loads(body) != self.receipt
                ):
                    raise PermissionError
                self.receipt = ""
                return json.dumps(
                    {
                        "server": round(1000 * (self.blocked - self.started), 2),
                        "ack": round(1000 * (monotonic() - self.started), 2),
                    }
                ), []
            return super()._route(path, token, ticket, body)

    def __call__(
        self, environ: "WSGIEnvironment", start_response: "StartResponse"
    ) -> Iterable[bytes]:
        try:
            if (
                environ.get("wsgi.url_scheme") != "https"
                or environ.get("HTTP_HOST") != self.pilot.http_host
                or environ.get("QUERY_STRING")
                or self.peer(environ["REMOTE_ADDR"]) is not True
            ):
                raise PermissionError
            if environ["REQUEST_METHOD"] == "GET":
                path = environ["PATH_INFO"]
                filename = {
                    "/": "iphone.html",
                    "/iphone.mjs": "iphone.mjs",
                    "/client.mjs": "cortexidentity_web/client.mjs",
                }[path]
                body = (Path(__file__).parent / filename).read_bytes()
                mime = "text/html" if path == "/" else "text/javascript"
                start_response(
                    "200 OK",
                    [
                        ("Content-Type", mime + "; charset=utf-8"),
                        ("Cache-Control", "no-store"),
                        ("Referrer-Policy", "same-origin"),
                        (
                            "Content-Security-Policy",
                            "default-src 'none'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
                        ),
                    ],
                )
                return [body]
        except Exception:  # noqa: BLE001 - indisponibilité du pair
            start_response("403 Forbidden", [("Cache-Control", "no-store")])
            return [b""]
        return super().__call__(environ, start_response)


class Handler(WSGIRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass

    def get_stderr(self) -> io.StringIO:
        return io.StringIO()

    def get_environ(self) -> dict[str, Any]:
        env = super().get_environ()
        env["HTTPS"] = "on"
        return env


class Server(WSGIServer):
    context: ssl.SSLContext

    def get_request(self) -> tuple[socket, Any]:
        conn, addr = super().get_request()
        conn.settimeout(4)
        return self.context.wrap_socket(conn, server_side=True), addr

    def handle_error(self, request: object, client_address: Any) -> None:
        pass


def main() -> None:
    from keyring.backends.macOS import Keyring

    parser = argparse.ArgumentParser(
        description="Recette fictive sur le pair iOS autorisé"
    )
    for option in ("host", "peer", "certificate", "private-key", "data", "witness"):
        parser.add_argument("--" + option, required=True)
    parser.add_argument("--port", type=int, choices=(443, 9443), default=443)
    parser.add_argument("--minutes", type=int, choices=(5, 15), default=5)
    parser.add_argument("--create", action="store_true")
    parser.add_argument("--initial", action="store_true")
    args = parser.parse_args()
    if args.minutes != 5 and (args.initial or args.create):
        parser.error("Fenêtre prolongée réservée à la reprise")
    address, ips = select(ts("status", "--json"), args.host, args.peer)

    def peer(ip: str) -> bool:
        return ip in ips and ts("whois", "--json", ip)["Node"]["StableID"] == args.peer

    if not any(peer(ip) for ip in ips):
        raise PermissionError
    info = Path(args.private_key).lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_mode & 0o077
    ):
        raise PermissionError
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(args.certificate, args.private_key)
    vault = Keyring()  # type: ignore[no-untyped-call]
    service = "cortexidentity.web.trial.v1"
    secret = vault.get_password(service, args.host)
    if args.create and (
        secret is not None or Path(args.data).exists() or Path(args.witness).exists()
    ):
        raise PermissionError
    if args.create:
        vault.set_password(service, args.host, token_bytes(32).hex())
        secret = vault.get_password(service, args.host)
    if not secret:
        raise PermissionError
    with Registry(
        Path(args.data), Path(args.witness), bytes.fromhex(secret), create=args.create
    ) as registry:
        pilot = Pilot(args.host, registry=registry, port=args.port)
        if args.minutes == 15 and not any(
            key.subject == "fixture" for key in pilot._keys.values()
        ):
            raise PermissionError
        with Server((address, args.port), Handler) as server:
            server.context = context
            trial = Trial(pilot, peer, initial=args.initial)
            server.set_app(trial)
            server.timeout = 1
            deadline = monotonic() + 60 * args.minutes
            try:
                while monotonic() < deadline:
                    server.handle_request()
            finally:
                if trial.timer:
                    trial.timer.cancel()
                    trial.timer.join()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception:  # noqa: BLE001 - aucun détail de configuration
        raise SystemExit(
            "Recette interrompue. Vérifier les prérequis locaux."
        ) from None
