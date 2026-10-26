"""Focused failure-path tests for the model initialization diagnostic."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from simulation.diagnostics.model_initialization import _run_case, _session_directory


class ModelInitializationRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_reused_root_preserves_prior_session_snapshot_and_report(self):
        first = _session_directory(self.root)
        (first / "input_snapshot").mkdir()
        old_model = first / "input_snapshot/model.lib"
        old_model.write_text("original vendor bytes")
        (first / "report.json").write_text('{"status":"INVALID"}')
        second = _session_directory(self.root)
        (second / "input_snapshot").mkdir()
        (second / "input_snapshot/model.lib").write_text("changed vendor bytes")
        self.assertNotEqual(first, second)
        self.assertEqual(old_model.read_text(), "original vendor bytes")
        self.assertEqual((first / "report.json").read_text(), '{"status":"INVALID"}')

    def test_reused_output_does_not_allow_stale_trace_to_pass(self):
        old = self.root / "trial"
        old.mkdir()
        stale = old / "trace.dat"
        stale.write_text("time truth_v reported_v\n0 0.4 0.4\n0.001 0.4 0.4\n")
        completed = subprocess.CompletedProcess([], 0, stdout="ngspice-47 done\n", stderr="")
        with patch("simulation.diagnostics.model_initialization.shutil.which", return_value="/fake/ngspice"), \
             patch("simulation.diagnostics.model_initialization.subprocess.run", return_value=completed):
            result = _run_case("trial", ".options method=gear\n", self.root,
                               "/fake/ngspice", 1.0, 0.001, 0.001, False)
        self.assertEqual(result["status"], "INVALID")
        self.assertIn("trace", result["reason"])
        self.assertNotEqual(Path(result["run_dir"]), old)
        self.assertIn("0.4 0.4", stale.read_text())

    def test_timeout_saves_full_partial_stdout_and_stderr(self):
        failure = subprocess.TimeoutExpired(["ngspice"], 1.0,
                                            output=b"complete partial stdout\n",
                                            stderr=b"complete partial stderr\n")
        with patch("simulation.diagnostics.model_initialization.shutil.which", return_value="/fake/ngspice"), \
             patch("simulation.diagnostics.model_initialization.subprocess.run", side_effect=failure):
            result = _run_case("timeout", "* deck\n", self.root,
                               "/fake/ngspice", 1.0, 0.001, 0.001, True)
        run_dir = Path(result["run_dir"])
        self.assertEqual(result["status"], "INVALID")
        self.assertEqual((run_dir / "stdout.log").read_text(), "complete partial stdout\n")
        self.assertEqual((run_dir / "stderr.log").read_text(), "complete partial stderr\n")

    def test_execution_oserror_is_reported_as_invalid(self):
        with patch("simulation.diagnostics.model_initialization.shutil.which", return_value="/missing/ngspice"), \
             patch("simulation.diagnostics.model_initialization.subprocess.run",
                   side_effect=FileNotFoundError("missing executable")):
            result = _run_case("missing", "* deck\n", self.root,
                               "/missing/ngspice", 1.0, 0.001, 0.001, False)
        self.assertEqual(result["status"], "INVALID")
        self.assertIn("could not execute ngspice", result["reason"])
        self.assertTrue((Path(result["run_dir"]) / "stderr.log").is_file())


if __name__ == "__main__":
    unittest.main()
