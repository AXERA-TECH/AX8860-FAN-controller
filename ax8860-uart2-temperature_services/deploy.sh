#!/usr/bin/env bash
set -euo pipefail

boot=
rate=10
start=true
while (( $# )); do
    case "$1" in
        --enable) boot=enable ;;
        --disable) boot=disable ;;
        --rate)
            (( $# >= 2 )) || { echo "--rate requires a value" >&2; exit 2; }
            rate=$2
            shift
            ;;
        --no-start) start=false ;;
        -h|--help)
            echo "Usage: $0 [--enable | --disable] [--rate FPS] [--no-start]"
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            exit 2
            ;;
    esac
    shift
done
if [[ ! "$rate" =~ ^([1-9]|[1-9][0-9]|100)$ ]]; then
    echo "--rate requires an integer from 1 to 100 frames/s" >&2
    exit 2
fi
if (( EUID != 0 )); then
    echo "Run this script as root" >&2
    exit 1
fi

source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
install_dir=/usr/local/lib/ax8860-uart2
module_dir="$install_dir/modules/$(uname -r)"
start_command=/usr/local/sbin/ax8860-npu-temp-start
unit=ax8860-npu-temp.service
unit_path="/etc/systemd/system/$unit"

for command in python3 make gcc modinfo insmod flock systemctl; do
    command -v "$command" >/dev/null || { echo "Missing command: $command" >&2; exit 1; }
done

mkdir -p /run/lock
exec 9>/run/lock/ax8860-uart2-deploy.lock
flock -x 9

if [[ -z "$boot" && ! -e "$unit_path" && ! -L "$unit_path" ]]; then
    boot=enable
fi

stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
"$source_dir/kernel/build-module.sh" "$stage/ax8860_uart2_live.ko"

install -D -m 0644 -- "$stage/ax8860_uart2_live.ko" "$module_dir/ax8860_uart2_live.ko"
install -D -m 0755 -- "$source_dir/enable-uart2.sh" "$install_dir/enable-uart2.sh"
install -D -m 0644 -- "$source_dir/send-npu-temp.py" "$install_dir/send-npu-temp.py"
install -D -m 0755 -- "$source_dir/start-npu-temp.sh" "$start_command"
install -D -m 0644 -- "$source_dir/$unit" "$unit_path"
systemctl daemon-reload
"$start_command" --rate "$rate" --no-start
if [[ -n "$boot" ]]; then
    systemctl "$boot" "$unit"
fi
if "$start"; then
    systemctl restart "$unit"
    echo "UART2 temperature service running at $rate frames/s"
fi
