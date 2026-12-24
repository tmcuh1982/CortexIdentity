"""Trusted TLS terminator integration. No network listener or proxy-header identity."""

import re
import ssl
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from secrets import compare_digest
from time import monotonic, time

from .models import Principal, Site
from .passkeys import Passkeys, Vault
from .phone import PhoneAuthority
from .revocation import Invalidation
from .storage import RegistryStore

Peer = ssl.SSLSocket | ssl.SSLObject


def server_context(
    *, ca: Path, certificate: Path, encrypted_key: Path, vault: Vault
) -> ssl.SSLContext:
    """Load a dedicated device CA and an encrypted PEM key with a vault password."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.verify_mode = ssl.CERT_REQUIRED
    context.num_tickets = 0
    context.load_verify_locations(cafile=ca)
    unlocked = False

    def password() -> str:
        nonlocal unlocked
        secret = vault.read("tls-server-key")
        if not secret:
            raise PermissionError
        unlocked = True
        return secret

    context.load_cert_chain(certificate, encrypted_key, password)
    if not unlocked:
        raise PermissionError
    return context


class GatewayAuthority(PhoneAuthority):
    """Only direct mutually authenticated device connections can open sessions."""

    def __init__(
        self,
        *,
        context: ssl.SSLContext,
        provider: Passkeys,
        store: RegistryStore,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        if (
            context.protocol != ssl.PROTOCOL_TLS_SERVER
            or context.verify_mode != ssl.CERT_REQUIRED
            or not isinstance(provider, Passkeys)
            or not isinstance(store, RegistryStore)
        ):
            raise PermissionError
        self._context = context
        self._passkeys = provider
        super().__init__(simulated_keys={}, provider=provider, store=store, clock=clock)

    def phone_options(self, device: str, token: str) -> str:
        """Return WebAuthn options only for the current unconsumed request."""
        with self._decision("phone_options", device):
            pending = self._live(device, token, self._now())
            if pending.proof is not None:
                raise PermissionError
        options = self._passkeys.options(pending.request)
        with self._decision("phone_options_ready", device):
            if self._live(device, token, self._now()) is not pending:
                raise PermissionError
        return options

    def revoke_passkey(self, person: str) -> None:
        """Administrative removal. Keep the person suspended even if the vault fails."""
        self._suspend_person(person, passkey=True)

    def _deliver(self, item: Invalidation) -> object:
        if item.target == "passkeys":
            self._passkeys.remove(item.subject)
            return None
        return super()._deliver(item)

    def _has_key(self, key_ref: str) -> bool:
        return bool(re.fullmatch("[0-9a-f]{64}", key_ref))

    def start(
        self, device: str, site: Site | None = None, *, key: str | None = None
    ) -> str:
        with self._decision("start", device):
            raise PermissionError

    def _peer_site(self, peer: Peer, device: str) -> Site:
        record = self._device(device)
        if (
            record.status != "active"
            or not isinstance(peer, (ssl.SSLSocket, ssl.SSLObject))
            or not peer.server_side
            or peer.context is not self._context
            or peer.context.verify_mode != ssl.CERT_REQUIRED
            or peer.version() != "TLSv1.3"
        ):
            raise PermissionError
        info = peer.getpeercert()
        if not info:
            raise PermissionError
        start, end = info.get("notBefore"), info.get("notAfter")
        if not isinstance(start, str) or not isinstance(end, str):
            raise PermissionError
        if (
            not ssl.cert_time_to_seconds(start)
            <= time()
            < ssl.cert_time_to_seconds(end)
        ):
            raise PermissionError
        certificate = peer.getpeercert(binary_form=True)
        if not certificate or not compare_digest(
            sha256(certificate).hexdigest(), record.key_ref
        ):
            raise PermissionError
        return record.site

    def connect(self, peer: Peer, device: str, observed_site: Site) -> str:
        """The peer must come from the server transport, never the request body."""
        with self._decision("connect", device):
            site = self._peer_site(peer, device)
            if observed_site != site:
                self._suspend(self._device(device))
                raise PermissionError
            return self._issue(Principal(device=device, site=site), self._now())

    def resolve_peer(
        self, peer: Peer, device: str, token: str, *, before: float | None = None
    ) -> Principal:
        """Check the live transport and session at every device API entry."""
        with self._decision("resolve_peer", device):
            self._peer_site(peer, device)
            now = self._now()
            if before is not None and not now < before:
                raise PermissionError
            return self._resolve(device, token, now)
