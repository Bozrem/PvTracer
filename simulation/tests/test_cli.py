import json
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from simulation.pvtracer_sim.cli import coverage, load_cases, main, replay_inputs


class CLITests(unittest.TestCase):
    def test_analog_readout_case_loads_and_runs_through_cli(self):
        case = next(case for case in load_cases() if case["id"] == "analog_readout_settling")
        self.assertEqual(case["suite"], "readout")
        self.assertEqual(set(case["parameters"]), {"MAX_STEP", "RELTOL", "ABSTOL", "VNTOL"})
        self.assertEqual(len(case["checks"]), 2)
        self.assertTrue(all(check["kind"] == "value" and check["limit"] == 9.765625e-6
                            for check in case["checks"]))
        ngspice = shutil.which("ngspice") or Path("/opt/homebrew/bin/ngspice")
        if not Path(ngspice).is_file():
            self.skipTest("ngspice is not installed")
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as directory:
            proc = subprocess.run(
                [sys.executable, "-m", "simulation.pvtracer_sim", "run", "analog_readout_settling",
                 "--output", directory, "--ngspice", str(ngspice)],
                cwd=root, capture_output=True, text=True, timeout=60, check=False,
            )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS    analog_readout_settling", proc.stdout)

    def test_evidence_does_not_close_requirement(self):
        with tempfile.TemporaryDirectory() as directory:
            spec = Path(directory) / "spec.md"
            spec.write_text("**SIM-01 — Test.**\n**SIM-02 — Other.**\n")
            result = coverage([{"case_id": "example", "status": "PASS", "requirements": ["SIM-01"]}], spec)
            self.assertEqual(result["qualification_status"], "NOT_ASSESSED")
            self.assertEqual(result["requirements"]["SIM-02"]["status"], "NOT_RUN")
            self.assertEqual(result["requirements"]["SIM-01"]["status"], "EVIDENCE_AVAILABLE")

    def test_duplicate_cases_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "cases").mkdir()
            for name in ("a", "b"):
                (root / "cases" / f"{name}.json").write_text(json.dumps({"id": "same"}))
            with self.assertRaises(ValueError):
                load_cases(root)

    def test_unknown_case_has_nonzero_exit(self):
        self.assertEqual(main(["run", "definitely_not_a_case"]), 2)

    def test_replay_rejects_tampered_case(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "case.json").write_text('{"id":"original"}')
            digest = hashlib.sha256((root / "case.json").read_bytes()).hexdigest()
            (root / "manifest.json").write_text(json.dumps({"case_sha256": digest}))
            (root / "case.json").write_text('{"id":"changed"}')
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                replay_inputs(root)


if __name__ == "__main__":
    unittest.main()
