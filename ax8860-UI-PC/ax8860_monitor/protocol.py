"""A5 5A / int16 温度 / IPv4 / CRC-8 九字节流式协议。"""

from dataclasses import dataclass
import ipaddress


HEADER = b"\xa5\x5a"
IPV4_SIZE = 4
FRAME_SIZE = 9


def crc8(data: bytes | bytearray) -> int:
    """CRC-8: poly=0x07, init=0, refin/refout=false, xorout=0。"""
    crc = 0
    for value in data:
        crc ^= value
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


@dataclass(frozen=True)
class TemperatureFrame:
    raw: bytes
    centidegrees: int
    ip: bytes

    @property
    def celsius(self) -> float:
        return self.centidegrees / 100.0

    @property
    def ipv4(self) -> str:
        return ".".join(str(value) for value in self.ip)

    @property
    def has_valid_ip(self) -> bool:
        return any(self.ip)


@dataclass(frozen=True)
class ParseResult:
    frames: tuple[TemperatureFrame, ...]
    crc_errors: int
    discarded_bytes: int


class FrameParser:
    """处理半帧、粘包和噪声；CRC 失败时只前移一个字节重新找帧头。"""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def feed(self, data: bytes) -> ParseResult:
        self._buffer.extend(data)
        frames: list[TemperatureFrame] = []
        crc_errors = 0
        discarded = 0
        offset = 0
        while offset < len(self._buffer):
            header = self._buffer.find(HEADER, offset)
            if header < 0:
                # 尾部 A5 可能是下一帧帧头的第一个字节。
                keep = int(self._buffer[-1] == HEADER[0])
                discarded += len(self._buffer) - offset - keep
                offset = len(self._buffer) - keep
                break
            discarded += header - offset
            offset = header
            if len(self._buffer) - header < FRAME_SIZE:
                break
            raw = bytes(self._buffer[header : header + FRAME_SIZE])
            if crc8(raw[:8]) == raw[8]:
                frames.append(
                    TemperatureFrame(
                        raw,
                        int.from_bytes(raw[2:4], "little", signed=True),
                        raw[4:8],
                    )
                )
                offset += FRAME_SIZE
            else:
                crc_errors += 1
                discarded += 1
                offset += 1
        del self._buffer[:offset]
        return ParseResult(tuple(frames), crc_errors, discarded)


def encode_ipv4(ipv4: str | bytes | bytearray | None) -> bytes:
    """将 IPv4 编码为 4 字节；空地址表示未获得有效 IP。"""
    if ipv4 is None:
        return bytes(IPV4_SIZE)
    if isinstance(ipv4, str):
        text = ipv4.strip()
        if not text:
            return bytes(IPV4_SIZE)
        try:
            return ipaddress.IPv4Address(text).packed
        except ipaddress.AddressValueError as exc:
            raise ValueError(f"无效的 IPv4 地址：{ipv4}") from exc
    if isinstance(ipv4, (bytes, bytearray)):
        packed = bytes(ipv4)
        if len(packed) == IPV4_SIZE:
            return packed
    raise ValueError("IPv4 必须是点分十进制字符串或 4 字节地址")


def encode_frame(
    centidegrees: int,
    ipv4: str | bytes | bytearray | None = None,
) -> bytes:
    """按协议打包温度与 IPv4 地址；未提供 IP 时填充全零。"""
    payload = (
        HEADER
        + centidegrees.to_bytes(2, "little", signed=True)
        + encode_ipv4(ipv4)
    )
    return payload + bytes([crc8(payload)])
