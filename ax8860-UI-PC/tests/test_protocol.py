import random
import unittest

from ax8860_monitor.monitor import Monitor
from ax8860_monitor.protocol import (
    FRAME_SIZE,
    FrameParser,
    crc8,
    encode_frame,
    encode_ipv4,
)


class FrameParserTests(unittest.TestCase):
    def test_crc_catalogue_vector_and_full_protocol_example(self):
        self.assertEqual(crc8(b"123456789"), 0xF4)
        frame = encode_frame(3385, "10.126.29.209")
        self.assertEqual(frame, bytes.fromhex("A5 5A 39 0D 0A 7E 1D D1 2C"))
        self.assertEqual(len(frame), FRAME_SIZE)
        parsed = FrameParser().feed(frame)
        self.assertEqual(len(parsed.frames), 1)
        self.assertEqual(parsed.frames[0].celsius, 33.85)
        self.assertEqual(parsed.frames[0].ipv4, "10.126.29.209")
        self.assertTrue(parsed.frames[0].has_valid_ip)

    def test_missing_or_zero_ip_is_encoded_as_four_zero_bytes(self):
        for value in (None, "", "0.0.0.0", " 0.0.0.0 "):
            frame = encode_frame(3385, value)
            self.assertEqual(len(frame), FRAME_SIZE)
            self.assertEqual(frame[4:8], b"\x00\x00\x00\x00")
            parsed = FrameParser().feed(frame)
            self.assertEqual(parsed.frames[0].ipv4, "0.0.0.0")
            self.assertFalse(parsed.frames[0].has_valid_ip)

    def test_ipv4_accepts_text_and_four_bytes_and_rejects_invalid_values(self):
        self.assertEqual(encode_ipv4(" 10.126.29.209 "), bytes.fromhex("0A 7E 1D D1"))
        self.assertEqual(encode_ipv4(bytearray.fromhex("C0 A8 01 0A")), bytes.fromhex("C0 A8 01 0A"))
        for value in ("256.1.1.1", "192.168.1", "not-an-ip", b"\x01\x02\x03", b"\x01\x02\x03\x04\x05"):
            with self.assertRaises(ValueError):
                encode_ipv4(value)

    def test_signed_minimum_negative_and_maximum_temperature(self):
        parser = FrameParser()
        frames = parser.feed(encode_frame(-32768) + encode_frame(-15) + encode_frame(32767)).frames
        self.assertEqual([frame.centidegrees for frame in frames], [-32768, -15, 32767])

    def test_fragmented_frames_and_concatenated_frames(self):
        parser = FrameParser()
        frame = encode_frame(3385)
        self.assertEqual(parser.feed(b"noise" + frame[:1]).discarded_bytes, 5)
        self.assertEqual(parser.feed(frame[1:8]).frames, ())
        first_tail = parser.feed(frame[8:] + encode_frame(3210) + encode_frame(4012))
        self.assertEqual([entry.centidegrees for entry in first_tail.frames], [3385, 3210, 4012])

    def test_rejects_bad_crc_and_recovers_next_frame(self):
        bad = bytearray(encode_frame(3385))
        bad[8] ^= 0x80
        parser = FrameParser()
        result = parser.feed(b"\x00\x7e" + bad + encode_frame(3210))
        self.assertEqual([entry.centidegrees for entry in result.frames], [3210])
        self.assertEqual(result.crc_errors, 1)
        self.assertGreaterEqual(result.discarded_bytes, 3)

    def test_preserves_overlapping_frame_header_when_resynchronizing(self):
        # 坏帧从偏移 0 开始，偏移 2 起另有合法帧，确保失败后只前移一字节。
        embedded = encode_frame(1234)
        corrupt_prefix = b"\xa5\x5a"
        parser = FrameParser()
        result = parser.feed(corrupt_prefix + embedded)
        self.assertEqual([entry.centidegrees for entry in result.frames], [1234])
        self.assertGreaterEqual(result.crc_errors, 1)

    def test_trailing_header_byte_is_retained_across_noise(self):
        parser = FrameParser()
        result = parser.feed(b"\x01\x02\xa5")
        self.assertEqual(result.discarded_bytes, 2)
        self.assertEqual(parser.feed(b"\x5a" + encode_frame(100)[2:]).frames[0].centidegrees, 100)

    def test_deterministic_chunked_stream_decoding(self):
        randomizer = random.Random(8860)
        expected = [randomizer.randint(-32768, 32767) for _ in range(500)]
        stream = b"".join(encode_frame(value, "10.126.29.209") for value in expected)
        parser = FrameParser()
        actual = []
        offset = 0
        while offset < len(stream):
            chunk_size = randomizer.randint(1, 13)
            actual.extend(frame.centidegrees for frame in parser.feed(stream[offset:offset + chunk_size]).frames)
            offset += chunk_size
        self.assertEqual(actual, expected)


class WatchdogTests(unittest.TestCase):
    def test_waiting_error_recovery_and_retriggered_timeout(self):
        monitor = Monitor()
        monitor.open(2.0)
        self.assertEqual(monitor.state(2.999), "waiting")
        self.assertEqual(monitor.state(3.0), "error")

        parser = FrameParser()
        monitor.receive(parser.feed(encode_frame(3385)), FRAME_SIZE, 3.1)
        self.assertEqual(monitor.state(3.1), "valid")
        self.assertEqual(monitor.state(4.099), "valid")
        # 3.1 是二进制浮点数，略晚于实际的一秒以免恰好处在舍入边界。
        self.assertEqual(monitor.state(4.101), "error")

    def test_invalid_data_does_not_refresh_watchdog(self):
        parser = FrameParser()
        monitor = Monitor()
        monitor.open(0.0)
        bad = bytearray(encode_frame(3385))
        bad[8] ^= 0x01
        result = parser.feed(bad)
        monitor.receive(result, FRAME_SIZE, 0.9)
        self.assertEqual(monitor.crc_errors, 1)
        self.assertEqual(monitor.state(1.0), "error")

    def test_device_error_close_and_reopen_reset_state(self):
        monitor = Monitor()
        monitor.open(10.0)
        monitor.fault = "device disconnected"
        self.assertEqual(monitor.state(10.0), "error")
        self.assertEqual(monitor.fault, "device disconnected")
        monitor.close()
        self.assertEqual(monitor.state(10.0), "closed")
        monitor.open(11.0)
        self.assertIsNone(monitor.fault)
        self.assertEqual(monitor.valid_frames, 0)
        self.assertEqual(monitor.crc_errors, 0)


if __name__ == "__main__":
    unittest.main()
