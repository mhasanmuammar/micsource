#!/usr/bin/env python3
"""Stub-backed tests for the MicSource QR pairing CLI workflow.

These exercise ``micsource wireless-pair-qr`` end to end against a stubbed
``adb``: the QR payload is generated host-side, the phone's pairing service is
discovered over mDNS by the generated service name, the password is piped to
``adb pair`` on stdin (never argv), and the separate connect endpoint is used
afterwards. A second test pins the manual fallback when no pairing service
appears.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "linux-install/assets"
CLI = ASSETS / "micsource"

SERVICE_NAME = "studio-test1234"
PASSWORD = "secret9!x"


class PairingQrCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="micsource-pairqr-")
        self.home = Path(self.temp.name)
        self.data = self.home / ".local/share/micsource"
        self.config_dir = self.home / ".config/micsource"
        self.data.mkdir(parents=True)
        self.config_dir.mkdir(parents=True)
        # Mirror the installed layout: the helper and vendored segno live in the
        # data dir so the CLI's Python snippet can import them.
        shutil.copy2(ASSETS / "micsource_pairing.py", self.data / "micsource_pairing.py")
        shutil.copytree(ASSETS / "segno", self.data / "segno")
        self.stub = self.home / "adb-stub"
        self.stub.write_text("""#!/bin/bash
set -eu
printf 'ARGS=%s\\n' "$*"
case " $* " in
  *' pair '*)
    cat >"$PAIR_INPUT_LOG"
    if [ -n "${PAIR_FAIL:-}" ]; then echo 'pairing failed' >&2; exit 1; fi
    echo 'Successfully paired';;
  *' devices -l '*) printf 'List of devices attached\\n192.168.1.20:38000 device product:test model:Phone\\n';;
  *' connect '*) echo 'connected to 192.168.1.20:38000';;
  *' mdns services '*)
    if [ -n "${PAIR_SERVICE_NAME:-}" ]; then
      printf '%s _adb-tls-pairing._tcp 192.168.1.20:41000\\n' "$PAIR_SERVICE_NAME"
    fi
    printf 'phone _adb-tls-connect._tcp 192.168.1.20:38000\\n';;
esac
""")
        self.stub.chmod(0o755)
        (self.config_dir / "config.ini").write_text(
            f"[adb]\nadb_path = {self.stub}\nserver_port = 5042\n"
            "\n[device]\nserial =\n")
        self.pair_input = self.home / "pair-stdin"

    def tearDown(self):
        self.temp.cleanup()

    def run_cli(self, *args, extra_env=None):
        env = os.environ.copy()
        env.update({
            "HOME": str(self.home),
            "PAIR_INPUT_LOG": str(self.pair_input),
            "MICSOURCE_PAIR_SERVICE_NAME": SERVICE_NAME,
            "MICSOURCE_PAIR_PASSWORD": PASSWORD,
            "PAIR_SERVICE_NAME": SERVICE_NAME,
            "MICSOURCE_PAIR_ATTEMPTS": "2",
            "MICSOURCE_PAIR_SLEEP": "0",
        })
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            ["bash", str(CLI), *args], env=env,
            capture_output=True, text=True, timeout=20)

    def test_qr_pair_pipes_password_on_stdin_and_connects(self):
        result = self.run_cli("wireless-pair-qr")
        self.assertEqual(result.returncode, 0, result.stderr)
        # Password reached adb pair on stdin, not argv.
        self.assertEqual(self.pair_input.read_text(), PASSWORD + "\n")
        self.assertIn("ARGS=-P 5042 pair 192.168.1.20:41000", result.stdout)
        self.assertNotIn(PASSWORD, result.stdout + result.stderr)
        # The separate connect endpoint was used and persisted as the serial.
        self.assertIn("ARGS=-P 5042 connect 192.168.1.20:38000", result.stdout)
        config = (self.config_dir / "config.ini").read_text()
        self.assertIn("serial = 192.168.1.20:38000", config)

    def test_qr_pair_falls_back_when_no_pairing_service(self):
        result = self.run_cli("wireless-pair-qr",
                              extra_env={"PAIR_SERVICE_NAME": ""})
        self.assertEqual(result.returncode, 0, result.stderr)
        # warn() writes to stdout in this CLI; the fallback guidance is there.
        self.assertIn("Manual fallback", result.stdout)
        self.assertIn("wireless-pair", result.stdout)
        # No pairing attempt was made.
        self.assertFalse(self.pair_input.exists())
        self.assertNotIn(" pair ", result.stdout)

    def test_failed_pair_leaves_existing_connection_usable(self):
        # A previously connected serial must survive a failed QR pairing.
        (self.config_dir / "config.ini").write_text(
            f"[adb]\nadb_path = {self.stub}\nserver_port = 5042\n"
            "\n[device]\nserial = 192.168.1.20:38000\n")
        result = self.run_cli("wireless-pair-qr",
                              extra_env={"PAIR_FAIL": "1"})
        self.assertNotEqual(result.returncode, 0)
        # The password still reached adb pair on stdin, never argv.
        self.assertEqual(self.pair_input.read_text(), PASSWORD + "\n")
        self.assertNotIn(PASSWORD, result.stdout + result.stderr)
        # The existing serial is untouched (no disconnect/clear on failure).
        config = (self.config_dir / "config.ini").read_text()
        self.assertIn("serial = 192.168.1.20:38000", config)


if __name__ == "__main__":
    unittest.main()