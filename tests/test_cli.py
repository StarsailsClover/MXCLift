from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def run_cli(*args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    full_env = os.environ.copy()
    full_env["PYTHONPATH"] = str(REPO) + os.pathsep + full_env.get("PYTHONPATH", "")
    if env:
        full_env.update(env)
    return subprocess.run(
        [sys.executable, "-m", "mxclift", *args],
        cwd=str(REPO), env=full_env, text=True, capture_output=True, timeout=120,
    )


def _sample() -> Path | None:
    candidates = [
        os.environ.get("MXCLIFT_TEST_SAMPLE", ""),
        str(REPO / "samples/mxc/default.mxc"),
        str(REPO.parents[1] / "samples/mxc/default.mxc"),
    ]
    for raw in candidates:
        if raw and Path(raw).is_file():
            return Path(raw)
    return None


class CliTests(unittest.TestCase):
    def test_version(self):
        proc = run_cli("--version")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("mxclift 26.0a1", proc.stdout)

    def test_help_lists_subcommands(self):
        proc = run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        for cmd in ("inspect", "validate", "diff", "matrix", "external", "restore", "repack", "migrate"):
            self.assertIn(cmd, proc.stdout)

    def test_inspect_invalid_container(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.mxc"
            bad.write_bytes(b"not a valid mxc file")
            proc = run_cli("inspect", str(bad))
            self.assertNotEqual(proc.returncode, 0)

    def test_validate_invalid_container_json(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.mxc"
            bad.write_bytes(b"not a valid mxc file")
            proc = run_cli("validate", str(bad), "--json")
            self.assertEqual(proc.returncode, 1)
            data = json.loads(proc.stdout)
            self.assertFalse(data["ok"])
            self.assertTrue(data["errors"])

    def test_external_help_proxy(self):
        proc = run_cli("external", "--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("usage:", proc.stdout.lower())

    def test_migrate_help(self):
        proc = run_cli("migrate", "--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("usage: mxclift migrate", proc.stdout.lower())
        self.assertIn("--out", proc.stdout)

    def test_migrate_missing_input_json(self):
        proc = run_cli("migrate", "does-not-exist.mxc", "--json")
        self.assertEqual(proc.returncode, 1)
        report = json.loads(proc.stdout)
        self.assertFalse(report["ok"])
        self.assertEqual(report["failed_stage"], "input")

    def test_inspect_validate_sample_if_available(self):
        sample = _sample()
        if sample is None:
            self.skipTest("no local .mxc sample available")
        proc = run_cli("inspect", str(sample), "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertTrue(report["verification_ok"])
        self.assertTrue(report["targets"])
        proc = run_cli("validate", str(sample), "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertTrue(report["ok"])
        self.assertEqual(report["failed"], 0)


if __name__ == "__main__":
    unittest.main()
