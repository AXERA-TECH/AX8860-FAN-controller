#!/usr/bin/env bash
set -euo pipefail

if [[ $# -gt 1 || ( $# -eq 1 && ${1:-} != --installed ) ]]; then
    echo "Usage: $0 [--installed]" >&2
    exit 2
fi
if (( EUID != 0 )); then
    echo "Run this script as root" >&2
    exit 1
fi

source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
dt=/sys/firmware/devicetree/base
uart_node="$dt/soc/uart@2e008000"
mux=/sys/kernel/debug/pinctrl/28204000.pinctrl/pinmux-pins
source_clock=/sys/kernel/debug/clk/clk_uart_sclk/clk_rate
uart_clock=/sys/class/tty/ttyS2/uartclk

fail() {
    echo "$*" >&2
    exit 1
}

uart_ready() {
    [[ -c /dev/ttyS2 && -L /sys/bus/platform/drivers/ax-apb-uart/2e008000.uart ]] &&
        grep -qiE '^2: uart:16550A .*mmio:0x2e008000([[:space:]]|$)' /proc/tty/driver/serial
}

confirm_uart_ready() {
    [[ -r "$uart_clock" && $(<"$uart_clock") == 200000000 ]] ||
        fail "ttyS2 does not report the expected 200 MHz UART clock"
    if [[ -r "$mux" ]]; then
        grep -q 'GPIO1_A06): device 2e008000.uart function UART2_RXD ' "$mux" &&
            grep -q 'GPIO1_A07): device 2e008000.uart function UART2_TXD ' "$mux" ||
            fail "ttyS2 is bound but UART2 does not own both TX/RX pins"
    fi
    echo "UART2 ready on /dev/ttyS2 at 200 MHz"
}

[[ -r "$uart_node/compatible" && -r "$dt/aliases/serial2" ]] ||
    fail "AXHelix UART2 device-tree node or serial2 alias is missing"
tr '\000' '\n' < "$dt/compatible" | grep -Fxq 'axera,axhelix' ||
    fail "This overlay requires an AXHelix device tree"
[[ $(tr -d '\000' < "$dt/aliases/serial2") == /soc/uart@2e008000 ]] ||
    fail "The serial2 alias does not identify AXHelix UART2"
tr '\000' '\n' < "$uart_node/compatible" | grep -Fxq 'axera,apb-uart' ||
    fail "UART2 does not use the expected AXERA UART driver"

mkdir -p /run/lock
exec 9>/run/lock/ax8860-uart2-enable.lock
flock -x 9

if [[ ! -d /run/systemd/system ]]; then
    # The AXHelix Buildroot image leaves debugfs unmounted at boot.
    if ! mountpoint -q /sys/kernel/debug; then
        mount -t debugfs debugfs /sys/kernel/debug
        trap 'umount /sys/kernel/debug' EXIT
    fi
    [[ -r $mux && -r $source_clock ]] || fail "UART2 pinmux or clock debug information missing"
fi

if uart_ready; then
    confirm_uart_ready
    exit 0
fi

[[ $(tr -d '\000' < "$uart_node/status") == disabled ]] ||
    fail "UART2 is enabled in the device tree but did not bind to ttyS2"

if [[ -r "$source_clock" && $(<"$source_clock") != 200000000 ]]; then
    fail "The AXHelix UART2 baud clock differs from the overlay's 200 MHz setting"
fi

if [[ -r "$mux" ]]; then
    grep -q 'GPIO1_A06): UNCLAIMED$' "$mux" &&
        grep -q 'GPIO1_A07): UNCLAIMED$' "$mux" ||
        fail "UART2 pin GPIO1_A06 or GPIO1_A07 is already in use"
fi

if [[ ${1:-} == --installed || ! -d /run/systemd/system ]]; then
    base=/opt/ax8860-fan-pwm
    [[ -r $base/kernel-version && $(<"$base/kernel-version") == "$(< /proc/version)" ]] ||
        fail "Kernel build changed or module not installed. Run deploy.sh with a matching BSP."
    module="$base/modules/$(uname -r)/ax8860_uart2_live.ko"
    [[ -r "$module" ]] || fail "No installed UART2 module for $(uname -r). Run deploy.sh."
else
    temp_dir=$(mktemp -d /run/ax8860-uart2-enable.XXXXXXXX)
    trap 'rm -rf -- "$temp_dir"' EXIT
    module="$temp_dir/ax8860_uart2_live.ko"
    "$source_dir/kernel/build-module.sh" "$module"
fi

insmod "$module"
for (( attempt = 0; attempt < 50; attempt++ )); do
    if uart_ready; then
        confirm_uart_ready
        exit 0
    fi
    sleep 0.1
done
fail "UART2 did not bind to ttyS2. Check dmesg for details."
