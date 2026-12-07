"""独立于 GUI 的温度状态及 1 秒有效帧看门狗。"""

from dataclasses import dataclass

from .protocol import ParseResult, TemperatureFrame


TIMEOUT_SECONDS = 1.0


@dataclass
class Monitor:
    opened_at: float | None = None
    last_valid_at: float | None = None
    last_frame: TemperatureFrame | None = None
    valid_frames: int = 0
    crc_errors: int = 0
    discarded_bytes: int = 0
    received_bytes: int = 0
    fault: str | None = None

    def open(self, now: float) -> None:
        self.opened_at = now
        self.last_valid_at = None
        self.last_frame = None
        self.valid_frames = 0
        self.crc_errors = 0
        self.discarded_bytes = 0
        self.received_bytes = 0
        self.fault = None

    def close(self) -> None:
        self.opened_at = None
        self.last_valid_at = None
        self.last_frame = None
        self.fault = None

    def receive(self, result: ParseResult, byte_count: int, now: float) -> None:
        if self.opened_at is None or self.fault:
            return
        self.received_bytes += byte_count
        self.crc_errors += result.crc_errors
        self.discarded_bytes += result.discarded_bytes
        self.valid_frames += len(result.frames)
        if result.frames:
            self.last_valid_at = now
            self.last_frame = result.frames[-1]

    def state(self, now: float) -> str:
        if self.fault:
            return "error"
        if self.opened_at is None:
            return "closed"
        reference = self.last_valid_at if self.last_valid_at is not None else self.opened_at
        if now - reference >= TIMEOUT_SECONDS:
            return "error"
        return "valid" if self.last_frame is not None else "waiting"

    def age(self, now: float) -> float | None:
        if self.last_valid_at is None:
            return None
        return max(0.0, now - self.last_valid_at)
