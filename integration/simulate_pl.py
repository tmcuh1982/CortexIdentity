"""Optional CortexReachy Python 3.12 SDK mockup. No daemon, sockets, audio or camera."""

from jarvis_sim import gesture, simulation
from reachy_mini.io.protocol import MotorControlMode

from cortexidentity.bench import Reading, WirelessStation
from cortexidentity.station import Controls, Station
from cortexidentity.wireless import Configuration, NetworkState, OutputState


def run():
    config = Configuration(
        site="PL",
        platform="Wireless",
        transport="gateway",
        robot="a" * 64,
        firmware="b" * 64,
        system="c" * 64,
        phone="d" * 64,
        acl="e" * 64,
        manifest="f" * 64,
        service="1" * 64,
        https_port=443,
    )
    with simulation() as backend:
        connected = False

        def disconnect():
            nonlocal connected
            connected = False
            return True

        def stop_motion():
            backend.set_motor_control_mode(MotorControlMode.Disabled)
            return True

        def observe(challenge):
            return Reading(
                challenge=challenge,
                boot_id="2" * 64,
                configuration=config,
                outputs=OutputState(
                    microphone=False,
                    camera=False,
                    motion=backend.get_motor_control_mode()
                    != MotorControlMode.Disabled,
                    audio=False,
                    buffered=False,
                    independent_stop=True,
                ),
                network=NetworkState(
                    service=config.service,
                    https_port=443,
                    connected=connected,
                    other_services=False,
                    lateral=False,
                    public=False,
                    raw_media=False,
                ),
            )

        def off():
            return True

        driver = Controls(
            off, off, stop_motion, off, off, disconnect, off, lambda: connected
        )
        bench = WirelessStation(
            configuration=config,
            device="fixture",
            drivers=driver,
            observe=observe,
            withdraw=lambda _: False,
        )
        station = Station("fixture", bench.controls())
        bench.before_connect()
        connected = True
        station.arm(local_consent=True)
        try:
            station.check()
            backend.set_motor_control_mode(MotorControlMode.Enabled)
            gesture(backend, "smile")
        finally:
            station.stop()
        if connected or not bench.read().outputs.stopped():
            raise PermissionError
    print("PL simulation SDK OK — terrain non qualifié")


if __name__ == "__main__":
    run()
