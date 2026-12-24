"""Trusted synchronous composition root. Never dispatch arbitrary Python attributes."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
from typing import Literal
from uuid import UUID

from cortexmemory import Memory
from cortexmemory.service import Device, Service
from cortexpolicy import Policy
from cortexreachy.personality import Personality

from cortexidentity import Operation, Principal
from cortexidentity.bench import WirelessStation
from cortexidentity.gateway import GatewayAuthority, Peer
from cortexidentity.household import LocalModel
from cortexidentity.revocation import RevocationTarget
from cortexidentity.station import Controls, StationFleet

from .gateway import Approve, GatewayRobot
from .household import check_local_model, summarize
from .journal import Journal
from .release import DELIVERY, verify_release
from .workflows import Business, Workflows


@dataclass(frozen=True, slots=True, repr=False)
class PrivateChannel:
    ready: Callable[[], bool]
    approve: Approve
    available: Callable[[str], bool]
    authorize: Callable[[Principal, Operation], bool]
    deliver: Callable[[str, Memory], None]


@dataclass(frozen=True, slots=True, repr=False)
class Conversation:
    """Only these operations are available to the dialogue adapter."""

    login: Callable[[str], None]
    summary: Callable[[str, Literal["home", "shared"]], None]
    read_private: Callable[[UUID, int], None]
    close: Callable[[], None]


@dataclass(frozen=True, slots=True, repr=False)
class PrivacyControls:
    independent_storage: Callable[[], bool]
    outbound_blocked: Callable[[], bool]
    cloud_disabled: Callable[[], bool]
    content_logging_disabled: Callable[[], bool]
    private_cache: Callable[[], bool]
    purge_derivatives: Callable[[], bool]

    def isolated(self) -> bool:
        try:
            return all(
                check() is True
                for check in (
                    self.independent_storage,
                    self.outbound_blocked,
                    self.cloud_disabled,
                    self.content_logging_disabled,
                    self.private_cache,
                )
            )
        except Exception:  # noqa: BLE001 - do not forward probe diagnostics
            return False

    def purge(self) -> None:
        try:
            done = self.purge_derivatives()
        except Exception:  # noqa: BLE001 - never include cache details
            done = False
        if done is not True:
            raise PermissionError


class _PrivateFleet(StationFleet):
    def __init__(
        self, withdraw: Callable[[str], bool], privacy: PrivacyControls
    ) -> None:
        super().__init__(withdraw)
        self._privacy = privacy
        self.purge_pending = False

    def _purge(self) -> None:
        self.purge_pending = True
        self._privacy.purge()
        self.purge_pending = False

    def revoke_device(self, device: str) -> None:
        try:
            super().revoke_device(device)
        finally:
            self._purge()

    def revoke_person(self, person: str) -> None:
        try:
            super().revoke_person(person)
        finally:
            self._purge()


class ProductionHost:
    def __init__(
        self,
        *,
        authority: GatewayAuthority,
        memory: Service,
        policy: Policy,
        withdraw: Callable[[str], bool] | None = None,
        business: Business | None = None,
        wireless: WirelessStation | None = None,
        phone: PrivateChannel,
        model: LocalModel,
        administrator: str,
        privacy: PrivacyControls | None = None,
        extra: Mapping[str, RevocationTarget] | None = None,
    ) -> None:
        verify_release()
        if wireless is not None:
            if (
                not isinstance(wireless, WirelessStation)
                or withdraw is not None
                or wireless.configuration.manifest
                != sha256((DELIVERY / "manifest.json").read_bytes()).hexdigest()
            ):
                raise PermissionError
            withdraw = wireless.withdraw
        self._wireless = wireless
        if (
            not isinstance(privacy, PrivacyControls)
            or not isinstance(authority, GatewayAuthority)
            or not isinstance(memory, Service)
            or not isinstance(policy, Policy)
            or not isinstance(phone, PrivateChannel)
            or not isinstance(model, LocalModel)
            or not all(
                callable(f)
                for f in (
                    withdraw,
                    phone.ready,
                    phone.approve,
                    phone.available,
                    phone.authorize,
                    phone.deliver,
                )
            )
            or not isinstance(administrator, str)
            or not administrator
            or "station" in (extra or {})
        ):
            raise PermissionError
        self._model = LocalModel.model_validate(model.model_dump())
        self._auth = authority
        self._memory = memory
        self._policy = policy
        self._phone = phone
        self._administrator = administrator
        self._privacy = privacy
        self._sleeping = True
        self._fleet = _PrivateFleet(withdraw, privacy)
        self._business = business
        self._turns: dict[str, Conversation] = {}
        if business is not None:
            if (
                not isinstance(business, Business)
                or not isinstance(business.journal, Journal)
                or not callable(business.deliver)
                or "workflows" in (extra or {})
            ):
                raise PermissionError
            extra = {**(extra or {}), "workflows": business.journal}
        self._robots: dict[str, GatewayRobot] = {}
        authority.bind_revocations(
            memory, policy, extra={**(extra or {}), "station": self._fleet}
        )

        self._privacy.purge()
        if not self._privacy.isolated():
            raise PermissionError
        self._sleeping = False

    def sleep(self) -> None:
        """Invalidate all conversations before suspension or incident handling."""
        self._sleeping = True
        failed = False
        for robot in tuple(self._robots.values()):
            try:
                robot.close()
            except PermissionError:
                failed = True
        self._privacy.purge()
        if failed:
            raise PermissionError
        self._robots.clear()
        self._turns.clear()

    def resume(self) -> None:
        """No automatic session recovery. Recheck the local route after wake."""
        self.sleep()
        self._auth.retry_revocations()
        if not self._privacy.isolated() or self._phone.ready() is not True:
            raise PermissionError
        check_local_model(self._model)
        self._sleeping = False

    def _ready(self) -> bool:
        if self._sleeping:
            return False
        if self._fleet.purge_pending or not self._privacy.isolated():
            self.sleep()
            return False
        return True

    def open(
        self,
        device: Device,
        memory_key: str,
        *,
        controls: Controls | None = None,
        local_consent: bool,
        accept_peer: Callable[[], Peer],
        speak: Callable[[str], None],
    ) -> Conversation:
        pilot = self._wireless
        if pilot is not None:
            if (
                controls is not None
                or device.site != "PL"
                or device.name != pilot.device
            ):
                raise PermissionError
            controls = pilot.controls()
        if not isinstance(controls, Controls):
            raise PermissionError
        station = self._fleet.prepare(
            device.name,
            replace(
                controls,
                network_ready=lambda: (
                    self._ready() and controls.network_ready() is True
                ),
            ),
        )
        self._turns.pop(device.name, None)
        self._robots.pop(device.name, None)
        try:
            if (
                not self._ready()
                or not callable(speak)
                or not callable(accept_peer)
                or self._auth.pending_revocations
                or self._phone.ready() is not True
                or local_consent is not True
            ):
                raise PermissionError
            if pilot is not None:
                if not any(
                    record.device == device.name
                    and record.site == "PL"
                    and record.room == device.room
                    and record.status == "active"
                    and record.key_ref == pilot.configuration.robot
                    for record in self._auth.snapshot().devices
                ):
                    raise PermissionError
                pilot.before_connect()
            check_local_model(self._model)
            peer = accept_peer()
            station.arm(local_consent=local_consent)
            robot = GatewayRobot(
                device,
                memory_key,
                self._auth,
                self._policy,
                self._memory,
                peer=peer,
                station=station,
            )
        except Exception:  # noqa: BLE001 - never forward transport details
            station.stop()
            raise PermissionError from None
        self._robots[device.name] = robot
        phone = self._phone

        def login(person: str) -> None:
            if (
                robot._principal().person is not None
                or phone.available(person) is not True
            ):
                raise PermissionError
            robot.login(person, phone.approve)

        def read_private(key: UUID, version: int) -> None:
            person = robot._principal().person
            if person is None or not isinstance(key, UUID):
                raise PermissionError
            robot.read_private(
                key,
                version,
                approve=phone.approve,
                authorize=phone.authorize,
                available=lambda: phone.available(person),
                deliver=lambda note: phone.deliver(person, note),
            )

        def summary(query: str, scope: Literal["home", "shared"]) -> None:
            summarize(
                robot,
                query,
                scope,
                self._model,
                speak,
                provenance=True,
                natural_questions=True,
            )

        turn = Conversation(login, summary, read_private, robot.close)
        self._turns[device.name] = turn
        return turn

    def workflows(self, conversation: Conversation) -> Workflows:
        for device, current in self._turns.items():
            if current is conversation and self._business is not None:
                return Workflows(self._robots[device], self._phone, self._business)
        raise PermissionError

    def publish_profile(self, *, console: str, profile: Personality) -> None:
        profile = Personality.model_validate(profile.model_dump())
        if not all(v.strip() and len(v) <= 2048 for v in profile.model_dump().values()):
            raise ValueError
        self._activate(console, profile.version, profile)

    def select_profile(self, *, console: str, version: str) -> None:
        self._activate(console, version, None)

    def _activate(self, console, version, profile):
        if self._business is None:
            raise PermissionError
        journal = self._business.journal

        def perform():
            with journal.transaction() as state:
                if (
                    profile is not None
                    and state.profiles.setdefault(version, profile) != profile
                ):
                    raise PermissionError
                if version not in state.profiles:
                    raise PermissionError
                state.active = version

        value = profile.model_dump_json() if profile else version
        self._admin(
            console,
            "publish_profile" if profile else "select_profile",
            sha256(value.encode()).hexdigest(),
            perform,
        )

    def revoke_device(self, *, console: str, target: str) -> None:
        """Trusted admin entry only. Require a fresh assertion for this exact device."""
        self._admin(
            console, "revoke_device", target, lambda: self._auth.revoke_device(target)
        )

    def _admin(self, console, action, target, perform):
        robot = self._robots.get(console)
        if robot is None:
            raise PermissionError
        admin = self._administrator
        task = robot._task(lambda p: p.person == admin)
        try:
            op = Operation(
                action=action,
                resource=target,
                recipient=admin,
                channel="phone",
            )
            if self._phone.available(admin) is not True:
                raise PermissionError
            token = robot._token
            challenge = self._auth.begin_confirmation(console, token, op)
            proof = robot._approve(challenge, self._phone.approve)
            task.deliver_phone(
                op,
                proof,
                authorize=lambda p, operation: p.person == admin and operation == op,
                available=lambda: self._phone.available(admin),
                deliver=lambda _p, _op: perform(),
            )
        finally:
            task.cancel()
