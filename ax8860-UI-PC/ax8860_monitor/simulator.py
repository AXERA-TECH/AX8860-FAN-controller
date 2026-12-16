"""模拟 AX8860P 主板，按九字节温度/IPv4 协议向串口发送数据帧。"""

from dataclasses import dataclass
import queue
import threading
import time
from typing import Callable

import serial

from .protocol import encode_frame, encode_ipv4


MIN_RATE_HZ = 1
MAX_RATE_HZ = 100
MIN_TEMPERATURE_CENTIDEGREES = 0
MAX_TEMPERATURE_CENTIDEGREES = 10_000


@dataclass(frozen=True)
class SenderEvent:
    kind: str
    timestamp: float
    raw: bytes = b""
    centidegrees: int = 0
    message: str = ""


class SimulatedBoardSender(threading.Thread):
    """在后台线程中稳定发送模拟帧，界面线程可随时修改发送参数。"""

    def __init__(
        self,
        port: str,
        *,
        rate_hz: int = 10,
        temperature_centidegrees: int = 5000,
        ipv4: str = "0.0.0.0",
        serial_factory: Callable = serial.Serial,
    ) -> None:
        super().__init__(name="ax8860-board-simulator", daemon=True)
        self.port = port
        self.events: queue.Queue[SenderEvent] = queue.Queue()
        self._serial_factory = serial_factory
        self._condition = threading.Condition()
        self._stop_requested = False
        self._rate_hz = self._validate_rate(rate_hz)
        self._temperature_centidegrees = self._validate_temperature(
            temperature_centidegrees
        )
        self._ipv4 = encode_ipv4(ipv4)

    @staticmethod
    def _validate_rate(rate_hz: int) -> int:
        rate = int(rate_hz)
        if not MIN_RATE_HZ <= rate <= MAX_RATE_HZ:
            raise ValueError(f"rate_hz must be between {MIN_RATE_HZ} and {MAX_RATE_HZ}")
        return rate

    @staticmethod
    def _validate_temperature(temperature_centidegrees: int) -> int:
        temperature = int(temperature_centidegrees)
        if not (
            MIN_TEMPERATURE_CENTIDEGREES
            <= temperature
            <= MAX_TEMPERATURE_CENTIDEGREES
        ):
            raise ValueError(
                "temperature_centidegrees must be between "
                f"{MIN_TEMPERATURE_CENTIDEGREES} and "
                f"{MAX_TEMPERATURE_CENTIDEGREES}"
            )
        return temperature

    @property
    def rate_hz(self) -> int:
        with self._condition:
            return self._rate_hz

    @property
    def temperature_centidegrees(self) -> int:
        with self._condition:
            return self._temperature_centidegrees

    @property
    def ipv4(self) -> str:
        with self._condition:
            return ".".join(str(value) for value in self._ipv4)

    def set_rate_hz(self, rate_hz: int) -> None:
        rate = self._validate_rate(rate_hz)
        with self._condition:
            self._rate_hz = rate
            self._condition.notify_all()

    def set_temperature_centidegrees(self, temperature_centidegrees: int) -> None:
        temperature = self._validate_temperature(temperature_centidegrees)
        with self._condition:
            self._temperature_centidegrees = temperature
            self._condition.notify_all()

    def set_ipv4(self, ipv4: str) -> None:
        packed = encode_ipv4(ipv4)
        with self._condition:
            self._ipv4 = packed
            self._condition.notify_all()

    def stop(self) -> None:
        with self._condition:
            self._stop_requested = True
            self._condition.notify_all()

    def _next_send_settings(
        self, last_sent: float | None
    ) -> tuple[int, int, bytes] | None:
        """等到下一发送时刻，并在参数调整时立即重算等待时间。"""
        with self._condition:
            while not self._stop_requested:
                if last_sent is None:
                    return (
                        self._rate_hz,
                        self._temperature_centidegrees,
                        self._ipv4,
                    )
                delay = last_sent + 1.0 / self._rate_hz - time.monotonic()
                if delay <= 0:
                    return (
                        self._rate_hz,
                        self._temperature_centidegrees,
                        self._ipv4,
                    )
                self._condition.wait(delay)
        return None

    def run(self) -> None:
        last_sent: float | None = None
        try:
            with self._serial_factory(
                port=self.port,
                baudrate=115200,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=0.05,
                write_timeout=0.05,
                xonxoff=False,
                rtscts=False,
                dsrdtr=False,
            ) as connection:
                with self._condition:
                    if self._stop_requested:
                        return
                self.events.put(SenderEvent("opened", time.monotonic()))
                while True:
                    settings = self._next_send_settings(last_sent)
                    if settings is None:
                        break
                    _, centidegrees, ipv4 = settings
                    raw = encode_frame(centidegrees, ipv4)
                    written = connection.write(raw)
                    if written != len(raw):
                        raise serial.SerialTimeoutException(
                            f"仅写入 {written}/{len(raw)} 字节"
                        )
                    last_sent = time.monotonic()
                    self.events.put(
                        SenderEvent(
                            "sent",
                            last_sent,
                            raw=raw,
                            centidegrees=centidegrees,
                        )
                    )
        except (serial.SerialException, OSError, ValueError) as exc:
            with self._condition:
                stopping = self._stop_requested
            if not stopping:
                self.events.put(SenderEvent("error", time.monotonic(), message=str(exc)))
        finally:
            self.events.put(SenderEvent("stopped", time.monotonic()))
