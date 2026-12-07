import random
import unittest

from ax8860_monitor.monitor import Monitor
from ax8860_monitor.protocol import FrameParser, crc8, encode_frame


class FrameParserTests(unittest.TestCase):
    def test_crc_catalogue_vector_and_readme_example(self):
        self.assertEqual(crc8(b"123456789"), 0xF4)
        frame = encode_frame(3385)
        self.assertEqual(frame, bytes.fromhex("A5 5A 39 0D 75"))
        parsed = FrameParser().feed(frame)
        self.assertEqual(len(parsed.frames), 1)
        self.assertEqual(parsed.frames[0].celsius, 33.85)

    def test_signed_minimum_negative_and_maximum_temperature(self):
        parser = FrameParser()
        frames = parser.feed(encode_frame(-32768) + encode_frame(-15) + encode_frame(32767)).frames
        self.assertEqual([frame.centidegrees for frame in frames], [-32768, -15, 32767])

    def test_fragmented_frames_and_concatenated_frames(self):
        parser = FrameParser()
        frame = encode_frame(3385)
        self.assertEqual(parser.feed(b"noise" + frame[:1]).discarded_bytes, 5)
        self.assertEqual(parser.feed(frame[1:4]).frames, ())
        first_tail = parser.feed(frame[4:] + encode_frame(3210) + encode_frame(4012))
        self.assertEqual([entry.centidegrees for entry in first_tail.frames], [3385, 3210, 4012])

    def test_rejects_bad_crc_and_recovers_next_frame(self):
        bad = bytearray(encode_frame(3385))
        bad[4] ^= 0x80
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
        stream = b"".join(encode_frame(value) for value in expected)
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
        monitor.receive(parser.feed(encode_frame(3385)), 5, 3.1)
        self.assertEqual(monitor.state(3.1), "valid")
        self.assertEqual(monitor.state(4.099), "valid")
        # 3.1 是二进制浮点数，略晚于实际的一秒以免恰好处在舍入边界。
        self.assertEqual(monitor.state(4.101), "error")

    def test_invalid_data_does_not_refresh_watchdog(self):
        parser = FrameParser()
        monitor = Monitor()
        monitor.open(0.0)
        bad = bytearray(encode_frame(3385))
        bad[4] ^= 0x01
        result = parser.feed(bad)
        monitor.receive(result, 5, 0.9)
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
