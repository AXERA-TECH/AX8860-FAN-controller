#!/usr/bin/env bash
set -euo pipefail

rate=10
start=true
while (( $# )); do
    case "$1" in
        --rate)
            (( $# >= 2 )) || { echo "--rate requires a value" >&2; exit 2; }
            rate=$2
            shift
            ;;
        --no-start) start=false ;;
        -h|--help)
            echo "Usage: $0 [--rate FPS] [--no-start]"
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

config=/etc/default/ax8860-npu-temp
mkdir -p /etc/default /run/lock
exec 8>/run/lock/ax8860-uart2-rate.lock
flock -x 8
pending_config=$(mktemp /etc/default/.ax8860-npu-temp.XXXXXXXX)
trap 'rm -f -- "$pending_config"' EXIT
printf 'NPU_TEMP_RATE=%s\n' "$rate" > "$pending_config"
chmod 0644 "$pending_config"
mv -fT -- "$pending_config" "$config"

if "$start"; then
    systemctl restart ax8860-npu-temp.service
    echo "UART2 temperature service running at $rate frames/s"
fi
