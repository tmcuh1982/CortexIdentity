"""One Polish test station. All hardware operations belong to the trusted driver."""

from collections.abc import Callable
from secrets import token_hex
from typing import Protocol

from .station import Ack, Controls
from .wireless import Configuration, Digest, NetworkState, OutputState, WirelessRecord


class Reading(WirelessRecord):
    challenge: Digest
    boot_id: Digest
    configuration: Configuration
    outputs: OutputState
    network: NetworkState


class Media(Protocol):
    def stop_recording(self) -> None: ...
    def stop_playing(self) -> None: ...


def local_media(media: Media, drivers: Controls) -> Controls:
    """Adapt an already supplied Reachy Mini media manager on the local side."""
    from dataclasses import replace

    def stop_recording() -> bool:
        try:
            media.stop_recording()
        finally:
            confirmed = drivers.stop_microphone()
        return confirmed

    def stop_playing() -> bool:
        try:
            media.stop_playing()
        finally:
            confirmed = drivers.stop_audio()
        return confirmed

    return replace(drivers, stop_microphone=stop_recording, stop_audio=stop_playing)


class WirelessStation:
    """Use independent readback after commands. A new boot requires a new station."""

    def __init__(
        self,
        *,
        configuration: Configuration,
        device: str,
        drivers: Controls,
        observe: Callable[[str], Reading],
        withdraw: Callable[[str], bool],
    ) -> None:
        if (
            not isinstance(configuration, Configuration)
            or not device
            or not isinstance(drivers, Controls)
            or not callable(observe)
            or not callable(withdraw)
        ):
            raise PermissionError
        self.configuration = Configuration.model_validate(configuration.model_dump())
        self.device = device
        self._drivers = drivers
        self._observe = observe
        self._withdraw = withdraw
        self._boot: str | None = None

    def read(self) -> Reading:
        challenge = token_hex(32)
        try:
            value = self._observe(challenge)
            reading = Reading.model_validate(value.model_dump())
        except Exception:  # noqa: BLE001 - suppress raw driver faults
            raise PermissionError from None
        if (
            reading.challenge != challenge
            or reading.configuration != self.configuration
            or (self._boot is not None and reading.boot_id != self._boot)
        ):
            raise PermissionError
        self._boot = reading.boot_id
        return reading

    def _checked(self, action: Ack, field: str) -> Ack:
        def stop() -> bool:
            return action() is True and getattr(self.read().outputs, field) is False

        return stop

    def _disconnect(self) -> bool:
        if self._drivers.disconnect() is not True:
            return False
        reading = self.read()
        return reading.outputs.stopped() and not reading.network.connected

    def before_connect(self) -> None:
        state = self.read()
        if (
            not state.outputs.stopped()
            or state.network.connected
            or not state.network.permits(self.configuration)
        ):
            raise PermissionError

    def _ready(self) -> bool:
        state = self.read()
        return (
            state.outputs.independent_stop
            and state.network.connected
            and state.network.permits(self.configuration)
            and self._drivers.network_ready() is True
        )

    def controls(self) -> Controls:
        driver = self._drivers
        return Controls(
            self._checked(driver.stop_microphone, "microphone"),
            self._checked(driver.stop_camera, "camera"),
            self._checked(driver.stop_motion, "motion"),
            self._checked(driver.stop_audio, "audio"),
            self._checked(driver.purge_buffers, "buffered"),
            self._disconnect,
            driver.physical_ready,
            self._ready,
        )

    def withdraw(self, device: str) -> bool:
        if device != self.device or self._withdraw(device) is not True:
            return False
        state = self.read()
        return state.outputs.stopped() and state.network.permits(
            self.configuration, revoked=True
        )
