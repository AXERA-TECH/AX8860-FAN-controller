"""Manage only our block in the AXHelix BusyBox boot sequence."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile


DRIVER = Path("/soc/scripts/auto_load_all_drv.sh")
BACKUP = Path("/opt/ax8860-fan-pwm/auto_load_all_drv.sh.orig")
ANCHOR = b"\nauto_drv\n"
# Keep compatibility with the hook installed by earlier AXHelix images.
HOOK = b"""# AX8860 UART2 temperature sender (BusyBox boot)
if [ "$#" -eq 0 ] && [ -x /opt/ax8860-fan-pwm/service ]; then
    /opt/ax8860-fan-pwm/service start </dev/null >/run/ax8860-npu-temp-boot.log 2>&1 &
fi
"""


def update(script, enable):
    if script.count(ANCHOR) != 1:
        raise ValueError("Expected one auto_drv call in the BSP boot script")
    plain = script.replace(ANCHOR + HOOK, ANCHOR)
    if b"/opt/ax8860-fan-pwm/" in plain or HOOK.splitlines()[0] in plain:
        raise ValueError("Unrecognized UART2 boot hook, refusing to overwrite it")
    return plain.replace(ANCHOR, ANCHOR + HOOK) if enable else plain


def main(action):
    if str(DRIVER) not in Path("/etc/init.d/rcS").read_text().splitlines():
        raise ValueError("rcS does not call the expected AXHelix driver script")
    if DRIVER.is_symlink() or not os.access(DRIVER, os.X_OK):
        raise ValueError(f"Expected an executable file at {DRIVER}")
    script = DRIVER.read_bytes()
    new = update(script, action != "disable")
    if action == "is-enabled":
        print("enabled" if script == new else "disabled")
        return int(script != new)
    if action == "check" or script == new:
        return 0
    if not BACKUP.exists():
        subprocess.run(["cp", "-p", DRIVER, BACKUP], check=True)
    with tempfile.NamedTemporaryFile(dir=DRIVER.parent, delete=False) as tmp:
        path = Path(tmp.name)
    try:
        path.write_bytes(new)
        path.chmod(DRIVER.stat().st_mode)
        subprocess.run(["/bin/sh", "-n", str(path)], check=True)
        os.replace(path, DRIVER)
    finally:
        path.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("enable", "disable", "is-enabled", "check"):
        sys.exit(2)
    try:
        sys.exit(main(sys.argv[1]))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Cannot manage UART2 boot hook: {exc}", file=sys.stderr)
        sys.exit(2)
