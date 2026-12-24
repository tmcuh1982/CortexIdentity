"""Single-threaded trusted host. Never expose the robot object as an HTTP API."""

from collections.abc import Callable
from uuid import UUID

from cortexmemory import Memory, Unavailable
from cortexmemory.service import Device, Service
from cortexpolicy import Policy

from cortexidentity import Challenge, Operation, Principal, SimulatedPhone
from cortexidentity.gateway import GatewayAuthority, Peer
from cortexidentity.station import Station

from .reachy import LinkedRobot

# The phone transport displays the exact challenge and returns WebAuthn JSON.
Approve = Callable[[Challenge, str], str]


class GatewayRobot(LinkedRobot):
    """One trusted adapter per accepted TLS peer. The Memory key stays server-side."""

    def __init__(
        self,
        device: Device,
        memory_key: str,
        auth: GatewayAuthority,
        policy: Policy,
        memory: Service,
        *,
        peer: Peer,
        station: Station | None = None,
    ) -> None:
        self._gateway = auth
        self._peer = peer
        self._station = station
        if station is not None:
            station.bind(device.name, self._end_conversation)
        try:
            super().__init__(device, memory_key, auth, policy, memory)
        except Exception:
            if station is not None:
                station.stop()
            raise

    def close(self) -> None:
        if self._station is not None:
            self._station.stop()
        else:
            super().close()

    def _end_conversation(self) -> None:
        if hasattr(self, "_token"):
            super().close()

    def _check_station(self) -> None:
        if self._station is not None:
            self._station.check()

    def _open(self) -> str:
        self._check_station()
        return self._gateway.connect(self._peer, self.device.name, self.device.site)

    def _resolve(self, token: str) -> Principal:
        self._check_station()
        return self._gateway.resolve_peer(self._peer, self.device.name, token)

    def pair(self, person: str, phone: SimulatedPhone) -> None:
        raise PermissionError

    def confirm_phone(self, operation: Operation, phone: SimulatedPhone) -> str:
        raise PermissionError

    def _approve(self, request: Challenge, approve: Approve) -> str:
        token, binding = self._token, self._request
        options = self._gateway.phone_options(request.device, token)
        response = approve(request, options)
        self._check_link(token, binding)
        return self._gateway.exchange(request.device, token, request.code, response)

    def login(self, person: str, approve: Approve) -> None:
        public = self._token
        p = self._principal()
        request = self._gateway.begin_pairing(p.device, public, person)
        self._elevate(public, self._approve(request, approve))
        if self._station is not None:
            self._station.person = person

    def read_private(
        self,
        key: UUID,
        version: int,
        *,
        approve: Approve,
        authorize: Callable[[Principal, Operation], bool],
        available: Callable[[], bool],
        deliver: Callable[[Memory], None],
    ) -> None:
        """A single exact revision, only through the trusted phone sink."""
        p = self._principal()
        if p.person is None or type(version) is not int or version < 1:
            raise PermissionError
        op = Operation(
            action="read_private",
            resource=f"{key.hex}_{version}",
            recipient=p.person,
            channel="phone",
        )
        token, request = self._token, self._request
        task = self._task(lambda current: current == p)
        if authorize(p, op) is not True or available() is not True:
            raise PermissionError
        task.check()
        challenge = self._gateway.begin_confirmation(p.device, self._token, op)
        proof = self._approve(challenge, approve)

        def release(principal: Principal, operation: Operation) -> None:
            if principal.person is None:
                raise PermissionError
            try:
                code = self._memory.approve_read(request, principal.person, key)
                item = self._memory.phone_read(request, code, key)
            except Unavailable:
                task.check()
                raise PermissionError from None
            if (item.id, item.version, item.owner, item.scope) != (
                key,
                version,
                principal.person,
                "private",
            ):
                raise PermissionError
            if (
                authorize(task.check(), operation) is not True
                or available() is not True
            ):
                raise PermissionError
            task.check()
            self._gateway.resolve_peer(
                self._peer, p.device, token, before=challenge.expires_at
            )
            deliver(item)

        task.deliver_phone(
            op, proof, authorize=authorize, available=available, deliver=release
        )
