from pathlib import Path

from PIL import Image


PROJECT_DIR = Path(__file__).resolve().parents[1]
SOURCE_IMAGE = PROJECT_DIR / "Docments" / "logo.bmp"
OUTPUT_C = PROJECT_DIR / "Source" / "display" / "logo_data.c"
OUTPUT_H = PROJECT_DIR / "Source" / "display" / "logo_data.h"

LOGO_WIDTH = 64
LOGO_HEIGHT = 13
ROW_BYTES = (LOGO_WIDTH + 7) // 8
LOGO_BYTES = ROW_BYTES * LOGO_HEIGHT

image = Image.open(SOURCE_IMAGE).convert("L")
if image.size != (LOGO_WIDTH, LOGO_HEIGHT):
    raise ValueError(f"Expected 64x13 image, got {image.size}")

pixels = image.load()
data = bytearray(LOGO_BYTES)
for y in range(LOGO_HEIGHT):
    for x in range(LOGO_WIDTH):
        # White source pixels remain dark on OLED; non-white pixels are lit.
        if pixels[x, y] < 128:
            index = y * ROW_BYTES + x // 8
            data[index] |= 1 << (7 - (x & 7))

OUTPUT_H.write_text(
    """#ifndef LOGO_DATA_H
#define LOGO_DATA_H

#include <stdint.h>

#define LOGO_WIDTH                    64U
#define LOGO_HEIGHT                   13U
#define LOGO_ROW_BYTES                8U

extern const uint8_t LogoBitmap[LOGO_ROW_BYTES * LOGO_HEIGHT];

#endif
""",
    encoding="ascii",
    newline="\n",
)

lines = [
    '#include "logo_data.h"',
    "",
    "const uint8_t LogoBitmap[LOGO_ROW_BYTES * LOGO_HEIGHT] =",
    "{",
]
for row in range(LOGO_HEIGHT):
    start = row * ROW_BYTES
    values = data[start : start + ROW_BYTES]
    text = ", ".join(f"0x{value:02X}U" for value in values)
    lines.append(f"    {text},")
lines.extend(["};", ""])
OUTPUT_C.write_text("\n".join(lines), encoding="ascii", newline="\n")
