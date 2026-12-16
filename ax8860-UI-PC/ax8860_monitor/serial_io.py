"""串口 I/O 在后台线程执行，通过队列把带接收时间的数据交给界面。"""

from dataclasses import dataclass
import math
import queue
import threading
import time
from typing import Callable

import serial

from .protocol import FrameParser, ParseResult, encode_frame


@dataclass(frozen=True)
class SerialEvent:
    kind: str
    timestamp: float
    result: ParseResult | None = None
    byte_count: int = 0
    message: str = ""


class SerialReader(threading.Thread):
    def __init__(
        self,
        port: str,
        baudrate: int,
        *,
        demo: bool = False,
        serial_factory: Callable = serial.Serial,
    ) -> None:
        super().__init__(name="ax8860-serial", daemon=True)
        self.port = port
        self.baudrate = baudrate
        self.demo = demo
        self.events: queue.Queue[SerialEvent] = queue.Queue()
        self._stop_event = threading.Event()
        self._demo_mode = "normal"
        self._serial_factory = serial_factory

    def stop(self) -> None:
        self._stop_event.set()

    def set_demo_mode(self, mode: str) -> None:
        if mode not in {"normal", "silence", "corrupt"}:
            raise ValueError(f"Unknown demo mode: {mode}")
        self._demo_mode = mode

    def run(self) -> None:
        parser = FrameParser()
        try:
            if self.demo:
                self.events.put(SerialEvent("opened", time.monotonic()))
                self._run_demo(parser)
                return
            with self._serial_factory(
                port=self.port,
                baudrate=self.baudrate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=0.05,
                xonxoff=False,
                rtscts=False,
                dsrdtr=False,
            ) as connection:
                if self._stop_event.is_set():
                    return
                self.events.put(SerialEvent("opened", time.monotonic()))
                while not self._stop_event.is_set():
                    data = connection.read(min(max(connection.in_waiting, 1), 4096))
                    received_at = time.monotonic()
                    if data:
                        self.events.put(SerialEvent("data", received_at, parser.feed(data), len(data)))
        except (serial.SerialException, OSError, ValueError) as exc:
            if not self._stop_event.is_set():
                self.events.put(SerialEvent("error", time.monotonic(), message=str(exc)))
        finally:
            self.events.put(SerialEvent("stopped", time.monotonic()))

    def _run_demo(self, parser: FrameParser) -> None:
        started = time.monotonic()
        while not self._stop_event.is_set():
            now = time.monotonic()
            if self._demo_mode != "silence":
                temperature = round((43.0 + 4.5 * math.sin((now - started) / 7)) * 100)
                raw = encode_frame(temperature, "10.126.29.209")
                if self._demo_mode == "corrupt":
                    raw = raw[:-1] + bytes([raw[-1] ^ 0xFF])
                self.events.put(SerialEvent("data", now, parser.feed(raw), len(raw)))
            self._stop_event.wait(0.1)
