import json
import hashlib
from pathlib import Path
import tempfile
import unittest

from simulation.pvtracer_sim.cli import coverage, load_cases, main, replay_inputs


class CLITests(unittest.TestCase):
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
