from pathlib import Path

from PIL import Image


PROJECT_DIR = Path(__file__).resolve().parents[1]
SOURCE_IMAGE = PROJECT_DIR / "Docments" / "风扇.bmp"
OUTPUT_C = PROJECT_DIR / "Source" / "display" / "fan_frames.c"
OUTPUT_H = PROJECT_DIR / "Source" / "display" / "fan_frames.h"

FRAME_COUNT = 25
FRAME_WIDTH = 48
FRAME_HEIGHT = 48
BYTES_PER_ROW = (FRAME_WIDTH + 7) // 8
FRAME_BYTES = BYTES_PER_ROW * FRAME_HEIGHT


def frame_bytes(image: Image.Image) -> bytes:
    result = bytearray(FRAME_BYTES)
    pixels = image.load()

    for y in range(FRAME_HEIGHT):
        for x in range(FRAME_WIDTH):
            # Black source pixels become illuminated OLED pixels (bit 1).
            if pixels[x, y] < 128:
                index = y * BYTES_PER_ROW + x // 8
                result[index] |= 1 << (7 - (x & 7))
    return bytes(result)


source = Image.open(SOURCE_IMAGE).convert("L")
if source.size != (FRAME_WIDTH, FRAME_HEIGHT):
    raise ValueError(f"Expected 48x48 image, got {source.size}")

frames = []
for frame_index in range(FRAME_COUNT):
    angle = frame_index * 360.0 / FRAME_COUNT
    if frame_index == 0:
        rotated = source
    else:
        rotated = source.rotate(
            angle,
            resample=Image.Resampling.BICUBIC,
            expand=False,
            fillcolor=255,
        )
    frames.append(frame_bytes(rotated))

OUTPUT_H.write_text(
    """#ifndef FAN_FRAMES_H
#define FAN_FRAMES_H

#include <stdint.h>

#define FAN_FRAME_COUNT               25U
#define FAN_FRAME_WIDTH               48U
#define FAN_FRAME_HEIGHT              48U
#define FAN_FRAME_ROW_BYTES           6U
#define FAN_FRAME_BYTES               288U

extern const uint8_t FanFrames[FAN_FRAME_COUNT][FAN_FRAME_BYTES];

#endif
""",
    encoding="ascii",
    newline="\n",
)

lines = [
    '#include "fan_frames.h"',
    "",
    "const uint8_t FanFrames[FAN_FRAME_COUNT][FAN_FRAME_BYTES] =",
    "{",
]

for frame_index, frame in enumerate(frames):
    lines.append(f"    {{ /* frame {frame_index:02d}: {frame_index * 14.4:.1f} deg */")
    for row in range(FRAME_HEIGHT):
        start = row * BYTES_PER_ROW
        values = frame[start : start + BYTES_PER_ROW]
        text = ", ".join(f"0x{value:02X}U" for value in values)
        lines.append(f"        {text},")
    lines.append("    },")

lines.extend(["};", ""])
OUTPUT_C.write_text("\n".join(lines), encoding="ascii", newline="\n")
