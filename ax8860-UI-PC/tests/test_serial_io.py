import queue
import threading
import unittest

import serial

from ax8860_monitor.serial_io import SerialReader


class FakeSerialConnection:
    def __init__(self, payload):
        self.remaining = bytearray(payload)
        self.idle = threading.Event()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    @property
    def in_waiting(self):
        return len(self.remaining)

    def read(self, size):
        if not self.remaining:
            self.idle.wait(0.05)
            return b""
        payload = bytes(self.remaining[:size])
        del self.remaining[:size]
        return payload


class SerialReaderTests(unittest.TestCase):
    def test_opens_with_protocol_settings_and_emits_valid_frames(self):
        settings = {}

        def factory(**kwargs):
            settings.update(kwargs)
            return FakeSerialConnection(
                bytes.fromhex("A5 5A 39 0D 0A 7E 1D D1 2C")
            )

        reader = SerialReader("COM_TEST", 115200, serial_factory=factory)
        reader.start()
        opened = reader.events.get(timeout=2)
        data = reader.events.get(timeout=2)
        reader.stop()
        reader.join(timeout=2)
        self.assertFalse(reader.is_alive())

        self.assertEqual(opened.kind, "opened")
        self.assertEqual(data.kind, "data")
        self.assertEqual(data.byte_count, 9)
        self.assertEqual(data.result.frames[0].celsius, 33.85)
        self.assertEqual(data.result.frames[0].ipv4, "10.126.29.209")
        self.assertEqual(settings["port"], "COM_TEST")
        self.assertEqual(settings["baudrate"], 115200)
        self.assertEqual(settings["bytesize"], serial.EIGHTBITS)
        self.assertEqual(settings["parity"], serial.PARITY_NONE)
        self.assertEqual(settings["stopbits"], serial.STOPBITS_ONE)
        self.assertEqual(settings["xonxoff"], False)
        self.assertEqual(settings["rtscts"], False)
        self.assertEqual(settings["dsrdtr"], False)

    def test_internal_demo_emits_nine_byte_frame_with_demo_ip(self):
        reader = SerialReader("demo", 115200, demo=True)
        reader.start()
        opened = reader.events.get(timeout=2)
        data = reader.events.get(timeout=2)
        reader.stop()
        reader.join(timeout=2)

        self.assertEqual(opened.kind, "opened")
        self.assertEqual(data.kind, "data")
        self.assertEqual(data.byte_count, 9)
        frame = data.result.frames[0]
        self.assertEqual(len(frame.raw), 9)
        self.assertEqual(frame.ipv4, "10.126.29.209")

    def test_reports_port_open_errors_to_the_interface(self):
        def fail_to_open(**_kwargs):
            raise serial.SerialException("port is already in use")

        reader = SerialReader("COM_TEST", 115200, serial_factory=fail_to_open)
        reader.start()
        error = reader.events.get(timeout=2)
        stopped = reader.events.get(timeout=2)
        reader.join(timeout=2)
        self.assertFalse(reader.is_alive())
        self.assertEqual(error.kind, "error")
        self.assertIn("already in use", error.message)
        self.assertEqual(stopped.kind, "stopped")


if __name__ == "__main__":
    unittest.main()
