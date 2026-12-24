"""One-shot interlock for a single trusted, synchronous hardware adapter."""

from collections.abc import Callable
from dataclasses import dataclass

Ack = Callable[[], bool]


@dataclass(frozen=True, slots=True, repr=False)
class Controls:
    stop_microphone: Ack
    stop_camera: Ack
    stop_motion: Ack
    stop_audio: Ack
    purge_buffers: Ack
    disconnect: Ack
    physical_ready: Ack
    network_ready: Ack


class Station:
    """Create before capture. A stopped connection cannot be rearmed."""

    def __init__(self, device: str, controls: Controls) -> None:
        self._device = device
        self.person: str | None = None
        self._controls = controls
        self._active = False
        self._spent = False
        self._settled = False
        self._close: Callable[[], None] | None = None
        self._shutdown()

    def _shutdown(self) -> None:
        c = self._controls
        failed = False
        for action in (
            c.stop_microphone,
            c.stop_camera,
            c.stop_motion,
            c.stop_audio,
            c.purge_buffers,
            c.disconnect,
        ):
            try:
                if action() is not True:
                    failed = True
            except Exception:  # noqa: BLE001 - attempt every independent stop
                failed = True
        if self._close is not None:
            try:
                self._close()
            except Exception:  # noqa: BLE001 - never disclose adapter errors
                failed = True
        if failed:
            raise PermissionError

    def stop(self) -> None:
        self._active = False
        self._spent = True
        if not self._settled:
            self._shutdown()
            self._settled = True

    def arm(self, *, local_consent: bool) -> None:
        if self._spent or local_consent is not True:
            self.stop()
            raise PermissionError
        self._spent = True
        self._active = True
        self.check()

    def bind(self, device: str, close: Callable[[], None]) -> None:
        self.check()
        if self._close is not None or device != self._device:
            self.stop()
            raise PermissionError
        self._close = close

    def check(self) -> None:
        if not self._active:
            raise PermissionError
        try:
            ok = (
                self._controls.physical_ready() is True
                and self._controls.network_ready() is True
            )
        except Exception:  # noqa: BLE001 - unknown state is unsafe
            ok = False
        if not ok or not self._active:
            self.stop()
            raise PermissionError


class StationFleet:
    """Trusted extra revocation target. ACL withdrawal must also work after reboot."""

    def __init__(self, withdraw: Callable[[str], bool]) -> None:
        self._withdraw = withdraw
        self._stations: dict[str, Station] = {}

    def prepare(self, device: str, controls: Controls) -> Station:
        previous = self._stations.get(device)
        if previous is not None:
            previous.stop()
        station = Station(device, controls)
        self._stations[device] = station
        return station

    def revoke_device(self, device: str) -> None:
        station = self._stations.get(device)
        try:
            if station is not None:
                station.stop()
        finally:
            if self._withdraw(device) is not True:
                raise PermissionError

    def revoke_person(self, person: str) -> None:
        failed = False
        for station in tuple(self._stations.values()):
            if station.person == person:
                try:
                    station.stop()
                except PermissionError:
                    failed = True
        if failed:
            raise PermissionError
