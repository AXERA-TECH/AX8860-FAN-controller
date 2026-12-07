import unittest

import serial

from ax8860_monitor.protocol import FrameParser
from ax8860_monitor.simulator import (
    MAX_RATE_HZ,
    MAX_TEMPERATURE_CENTIDEGREES,
    MIN_TEMPERATURE_CENTIDEGREES,
    SimulatedBoardSender,
)


class FakeWriteConnection:
    def __init__(self):
        self.written = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def write(self, data):
        self.written.append(bytes(data))
        return len(data)


class SimulatedBoardSenderTests(unittest.TestCase):
    def test_sends_protocol_frames_with_fixed_serial_settings(self):
        settings = {}
        connection = FakeWriteConnection()

        def factory(**kwargs):
            settings.update(kwargs)
            return connection

        sender = SimulatedBoardSender(
            "COM_TEST",
            rate_hz=MAX_RATE_HZ,
            temperature_centidegrees=4567,
            serial_factory=factory,
        )
        sender.start()
        opened = sender.events.get(timeout=2)
        sent = sender.events.get(timeout=2)
        sender.stop()
        sender.join(timeout=2)

        self.assertFalse(sender.is_alive())
        self.assertEqual(opened.kind, "opened")
        self.assertEqual(sent.kind, "sent")
        self.assertEqual(sent.centidegrees, 4567)
        parsed = FrameParser().feed(sent.raw)
        self.assertEqual(parsed.frames[0].centidegrees, 4567)
        self.assertEqual(settings["port"], "COM_TEST")
        self.assertEqual(settings["baudrate"], 115200)
        self.assertEqual(settings["bytesize"], serial.EIGHTBITS)
        self.assertEqual(settings["parity"], serial.PARITY_NONE)
        self.assertEqual(settings["stopbits"], serial.STOPBITS_ONE)
        self.assertEqual(settings["xonxoff"], False)
        self.assertEqual(settings["rtscts"], False)
        self.assertEqual(settings["dsrdtr"], False)
        self.assertGreaterEqual(len(connection.written), 1)

    def test_runtime_controls_are_validated_and_applied(self):
        sender = SimulatedBoardSender(
            "COM_TEST", rate_hz=10, temperature_centidegrees=5000
        )
        sender.set_rate_hz(37)
        sender.set_temperature_centidegrees(4200)
        self.assertEqual(sender.rate_hz, 37)
        self.assertEqual(sender.temperature_centidegrees, 4200)
        with self.assertRaises(ValueError):
            sender.set_rate_hz(0)
        with self.assertRaises(ValueError):
            sender.set_rate_hz(101)
        with self.assertRaises(ValueError):
            sender.set_temperature_centidegrees(
                MIN_TEMPERATURE_CENTIDEGREES - 1
            )
        with self.assertRaises(ValueError):
            sender.set_temperature_centidegrees(
                MAX_TEMPERATURE_CENTIDEGREES + 1
            )

    def test_reports_open_errors_and_stops(self):
        def fail_to_open(**_kwargs):
            raise serial.SerialException("port is already in use")

        sender = SimulatedBoardSender("COM_TEST", serial_factory=fail_to_open)
        sender.start()
        error = sender.events.get(timeout=2)
        stopped = sender.events.get(timeout=2)
        sender.join(timeout=2)

        self.assertFalse(sender.is_alive())
        self.assertEqual(error.kind, "error")
        self.assertIn("already in use", error.message)
        self.assertEqual(stopped.kind, "stopped")


if __name__ == "__main__":
    unittest.main()
