"""Offline checks for the boot hook, deployment options and Buildroot assets."""
import hashlib
from pathlib import Path
import runpy
import subprocess
import tarfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "buildroot"
boot = runpy.run_path(str(ASSETS / "boot.py"))
update = boot["update"]
ORIGINAL = b"#!/bin/sh\nauto_drv\n\n# unrelated vendor commands\nexit 0"


class DeploymentTests(unittest.TestCase):
    def test_repeated_enable_and_disable(self):
        enabled = update(ORIGINAL, True)
        self.assertEqual(enabled.count(boot["HOOK"]), 1)
        self.assertEqual(update(enabled, True), enabled)
        self.assertEqual(update(enabled, False), ORIGINAL)
        self.assertEqual(update(ORIGINAL, False), ORIGINAL)
        subprocess.run(["sh", "-n"], input=enabled, check=True)

    def test_refuse_ambiguous_script(self):
        for script in (b"exit 0", ORIGINAL + b"\nauto_drv\n",
                       ORIGINAL + b"\n/opt/ax8860-fan-pwm/service start\n",
                       update(ORIGINAL, True).replace(b"service start", b"service restart")):
            with self.subTest(script=script), self.assertRaises(ValueError):
                update(script, True)

    def test_invalid_rates_fail_before_install(self):
        for script in ("deploy.sh", "start-npu-temp.sh"):
            for args in ([], ["0"], ["101"], ["1.5"], ["-1"]):
                with self.subTest(script=script, args=args):
                    result = subprocess.run([ROOT / script, "--rate", *args], capture_output=True)
                    self.assertEqual(result.returncode, 2)

    def test_buildroot_bundle(self):
        for line in (ASSETS / "SHA256SUMS").read_text().splitlines():
            digest, filename = line.split()
            self.assertEqual(hashlib.sha256((ASSETS / filename).read_bytes()).hexdigest(), digest)
        module = (ASSETS / "ax8860_uart2_live.ko").read_bytes()
        release = (ASSETS / "kernel-version").read_bytes().split()[2]
        self.assertIn(b"vermagic=" + release + b" ", module)
        self.assertIn((ROOT / "kernel/uart2-live.dtbo").read_bytes(), module)
        with tarfile.open(ASSETS / "python3.11-aarch64.tar.gz") as runtime:
            self.assertTrue(runtime.getmember("python/bin/python3.11").mode & 0o111)
            self.assertTrue(runtime.getmember("python/COPYRIGHT").isfile())


if __name__ == "__main__":
    unittest.main()
