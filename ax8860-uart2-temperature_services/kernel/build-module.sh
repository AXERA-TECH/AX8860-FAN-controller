#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 1 ]]; then
    echo "Usage: $0 OUTPUT.ko" >&2
    exit 2
fi

source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
release=${KERNEL_RELEASE:-$(uname -r)}
kernel_build=${KERNEL_BUILD_DIR:-/lib/modules/$release/build}
if [[ ! -r "$kernel_build/Module.symvers" ]]; then
    echo "Missing prepared BSP kernel headers for $release: $kernel_build" >&2
    exit 1
fi

build_dir=$(mktemp -d)
trap 'rm -rf -- "$build_dir"' EXIT
cp -- "$source_dir/Kbuild" "$source_dir/ax8860_uart2_live.c" "$build_dir/"

if command -v dtc >/dev/null; then
    dtc -I dts -O dtb -o "$build_dir/uart2-live.dtbo" "$source_dir/uart2-live-overlay.dts"
else
    cp -- "$source_dir/uart2-live.dtbo" "$build_dir/"
fi

python3 - "$build_dir" <<'PY'
import sys
from pathlib import Path

directory = Path(sys.argv[1])
data = (directory / "uart2-live.dtbo").read_bytes()
lines = [
    "    " + ", ".join(f"0x{byte:02x}" for byte in data[offset:offset + 12]) + ","
    for offset in range(0, len(data), 12)
]
(directory / "overlay_data.h").write_text(
    "static const unsigned char uart2_overlay[] __aligned(8) = {\n"
    + "\n".join(lines)
    + "\n};\n",
    encoding="ascii",
)
PY

make -s -C "$kernel_build" M="$build_dir" modules
module="$build_dir/ax8860_uart2_live.ko"
vermagic=$(modinfo -F vermagic "$module")
if [[ ${vermagic%% *} != "$release" ]]; then
    echo "Module vermagic '$vermagic' does not match $release" >&2
    exit 1
fi
install -m 0644 -- "$module" "$1"
