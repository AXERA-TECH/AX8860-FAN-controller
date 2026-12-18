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
install_dir=/opt/ax8860-fan-pwm
module_dir="$install_dir/modules/$(uname -r)"
module=ax8860_uart2_live.ko
unit=ax8860-npu-temp.service
unit_path="/etc/systemd/system/$unit"

fail() { echo "$*" >&2; exit 1; }
require() {
    for cmd in "$@"; do
        command -v "$cmd" >/dev/null || fail "Missing command: $cmd"
    done
}

# Select the service manager before modifying the installed files.
. /etc/os-release
require flock insmod modinfo mktemp
case "$ID" in
    debian)
        [[ -d /run/systemd/system ]] || fail "Debian requires systemd"
        require python3 make gcc systemctl
        previous=$unit_path
        ;;
    buildroot)
        [[ ! -d /run/systemd/system ]] || fail "Expected AXHelix Buildroot with BusyBox init"
        require tar sha256sum setsid mountpoint mount umount
        mountpoint -q /opt || fail "/opt must be mounted before deployment"
        previous=$install_dir/service
        ;;
    *) fail "Unsupported distribution: $ID" ;;
esac

mkdir -p /run/lock
exec 9>/run/lock/ax8860-uart2-deploy.lock
flock -x 9
if [[ -z $boot && ! -e $previous && ! -L $previous ]]; then
    boot=enable
fi

mkdir -p "$install_dir"
stage=$(mktemp -d "$install_dir/.deploy.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
if [[ $ID == debian ]]; then
    "$source_dir/kernel/build-module.sh" "$stage/$module"
    cp /proc/version "$stage/kernel-version"
    python=/usr/bin/python3
else
    assets=$source_dir/buildroot
    (cd "$assets" && sha256sum -c SHA256SUMS)
    [[ $(uname -m) == aarch64 && $(<"$assets/kernel-version") == "$(< /proc/version)" ]] ||
        fail "Buildroot kernel differs from the packaged BSP. Rebuild the module as described in README.md."
    cp "$assets/$module" "$assets/kernel-version" "$assets/boot.py" "$stage/"
    vermagic=$(modinfo -F vermagic "$stage/$module")
    [[ ${vermagic%% *} == "$(uname -r)" ]] || fail "Incompatible module: $vermagic"
    python=$install_dir/python/bin/python3.11
    if [[ ! -d $install_dir/python ]]; then
        tar -xzf "$assets/python3.11-aarch64.tar.gz" -C "$stage"
        python=$stage/python/bin/python3.11
    fi
    "$python" -I -B -S "$stage/boot.py" check
fi
"$python" -I -B -S "$source_dir/send-npu-temp.py" --help >/dev/null

# Replace files by rename so an existing supervisor never reads a partial script.
cp "$source_dir"/{enable-uart2.sh,start-npu-temp.sh,service,send-npu-temp.py} "$stage/"
chmod 0755 "$stage"/{enable-uart2.sh,start-npu-temp.sh,service}
mkdir -p "$module_dir"
mv -f "$stage/$module" "$module_dir/"
mv -f "$stage"/* "$install_dir/"
if [[ $ID == debian ]]; then
    install -D -m 0644 "$source_dir/$unit" "$unit_path"
    # Retain the old command for existing Debian installations.
    mkdir -p /usr/local/sbin
    ln -sfT "$install_dir/start-npu-temp.sh" /usr/local/sbin/ax8860-npu-temp-start
    systemctl daemon-reload
fi

"$install_dir/start-npu-temp.sh" --rate "$rate" --no-start
if [[ -n $boot ]]; then
    "$install_dir/service" "$boot"
fi
if "$start"; then
    "$install_dir/service" restart
    echo "UART2 temperature service running at $rate frames/s"
fi
