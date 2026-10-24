"""Tests for isolated simulator execution and report handling."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
import sys
import tempfile
import textwrap
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from simulation.pvtracer_sim.runner import run_case


class RunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.sim = self.root / "simulation"
        self.sim.mkdir()
        (self.sim / "decks").mkdir()
        self.deck = self.sim / "decks" / "basic.cir"
        self.deck.write_text(
            "* test\n.include \"../models/model.lib\"\n.param R=${R}\n.end\n",
            encoding="utf-8",
        )
        (self.sim / "models").mkdir()
        self.model = self.sim / "models" / "model.lib"
        self.model_bytes = b"* model original bytes\r\nR1 a b 1k\r\n"
        self.model.write_bytes(self.model_bytes)
        self.output = self.root / "runs"
        self.fake = self.root / "fake-ngspice"
        self.case = {
            "schema_version": 1,
            "id": "unit_case",
            "description": "runner unit case",
            "deck": "decks/basic.cir",
            "parameters": {"R": 1234},
            "requirements": ["R5-TEST"],
            "qualification": False,
            "limitations": ["fixture only"],
            "required_outputs": ["answer.dat"],
            "checks": [{"id": "answer", "kind": "value"}],
            "timeout_s": 2,
        }
        self._make_fake()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _make_fake(self, mode: str = "success", delay: float = 0, symlink_target: Path | None = None) -> None:
        code = textwrap.dedent(f"""\
            #!{sys.executable}
            import os, pathlib, sys, time
            if '--version' in sys.argv:
                print('ngspice fake 1.0')
                raise SystemExit(0)
            assert sys.argv[1:4] == ['-n', '-D', 'ngbehavior=psa']
            time.sleep({delay!r})
            deck = pathlib.Path(sys.argv[-1]).read_text()
            assert '1234' in deck
            assert 'simulation/pvtracer_sim' not in deck
            print('caller HOME=' + os.environ.get('HOME', ''))
            print('fake run')
            if {mode!r} == 'success':
                pathlib.Path('answer.dat').write_text('scale value\\n0 1\\n')
            elif {mode!r} == 'error':
                print('Error: fake simulator failure')
            elif {mode!r} == 'measure':
                pathlib.Path('answer.dat').write_text('scale value\\n0 1\\n')
                print('Measurement target failed!')
            elif {mode!r} == 'nonzero':
                raise SystemExit(7)
            elif {mode!r} == 'symlink':
                pathlib.Path('answer.dat').symlink_to({str(symlink_target) if symlink_target else ''!r})
            elif {mode!r} == 'stale':
                pass
        """)
        self.fake.write_text(code, encoding="utf-8")
        self.fake.chmod(0o755)

    def _evaluate(self, case, run_dir):
        self.assertEqual((Path(run_dir) / "answer.dat").read_text(), "scale value\n0 1\n")
        return {"status": "PASS", "metrics": [{"id": "ok", "value": 1}], "reasons": []}

    def _run(self, case=None, timeout=None):
        evaluator = types.ModuleType("simulation.pvtracer_sim.measurements")
        evaluator.evaluate_case = self._evaluate
        with patch.dict(sys.modules, {evaluator.__name__: evaluator}):
            return run_case(case or self.case, simulation_root=self.sim, output_root=self.output,
                            executable=self.fake, timeout_s=timeout)

    def test_snapshots_inputs_hashes_and_writes_atomic_report(self):
        report = self._run()
        self.assertEqual(report["status"], "PASS")
        run_dir = Path(report["run_dir"])
        manifest = json.loads((run_dir / "manifest.json").read_text())
        self.assertEqual(manifest["case_sha256"], hashlib.sha256((run_dir / "case.json").read_bytes()).hexdigest())
        dep = next(item for item in manifest["dependencies"] if item["source"].endswith("model.lib"))
        self.assertEqual(dep["sha256"], hashlib.sha256(self.model_bytes).hexdigest())
        self.assertEqual((run_dir / dep["snapshot"]).read_bytes(), self.model_bytes)
        self.assertEqual((run_dir / "inputs" / "decks" / "basic.cir").read_bytes(), self.deck.read_bytes())
        self.assertEqual(manifest["runnable_deck"], "netlist/decks/basic.cir")
        runnable = {item["path"]: item["sha256"] for item in manifest["runnable_files"]}
        rendered_deck = (run_dir / "netlist" / "decks" / "basic.cir").read_bytes()
        self.assertEqual(runnable["netlist/decks/basic.cir"], hashlib.sha256(rendered_deck).hexdigest())
        self.assertIn("netlist/models/model.lib", runnable)
        self.assertIsNone(manifest["launcher"])
        self.assertEqual(json.loads((run_dir / "result.json").read_text())["status"], "PASS")
        self.assertTrue((run_dir / "stdout.log").is_file())
        self.assertTrue((run_dir / "stderr.log").is_file())
        self.assertIn("caller HOME=" + os.environ.get("HOME", ""), (run_dir / "stdout.log").read_text())
        self.assertEqual(manifest["startup"]["mode"], "-n")
        self.assertEqual(manifest["startup"]["compatibility"], "ngbehavior=psa")
        self.assertNotIn("home", {item.name for item in run_dir.iterdir()})

    def test_nonzero_and_reported_simulator_errors_are_invalid(self):
        self._make_fake("nonzero")
        self.assertEqual(self._run()["status"], "INVALID")
        self._make_fake("error")
        report = self._run()
        self.assertEqual(report["status"], "INVALID")
        self.assertIn("simulator", report["reasons"][0])

    def test_control_deck_requires_completion_even_if_output_exists(self):
        self.deck.write_text("* ${R}\n.control\nop\n.endc\n.end\n", encoding="utf-8")
        report = self._run()
        self.assertEqual(report["status"], "INVALID")
        self.assertIn("completion marker", report["reasons"][0])
        self._make_fake("measure")
        report = self._run()
        self.assertEqual(report["status"], "INVALID")
        self.assertIn("simulator", report["reasons"][0])

    def test_missing_output_stale_files_and_missing_include_are_invalid(self):
        self._make_fake("stale")
        self.output.mkdir()
        # A file from a prior or unrelated run cannot satisfy this run.
        (self.output / "answer.dat").write_text("stale\n")
        self.assertEqual(self._run()["status"], "INVALID")
        self.deck.write_text(".include \"absent.lib\"\n.end\n")
        report = self._run()
        self.assertEqual(report["status"], "INVALID")
        self.assertIn("missing circuit dependency", report["reasons"][0])
        self.deck.write_text(".include\n.end\n")
        report = self._run()
        self.assertEqual(report["status"], "INVALID")
        self.assertIn("malformed dependency directive", report["reasons"][0])

    def test_required_output_symlink_cannot_escape_run_directory(self):
        outside = self.root / "outside.dat"
        outside.write_text("scale value\n0 1\n")
        self._make_fake("symlink", symlink_target=outside)
        report = self._run()
        self.assertEqual(report["status"], "INVALID")
        self.assertIn("answer.dat", report["reasons"][0])

    def test_timeout_preserves_bounded_diagnostics(self):
        self._make_fake(delay=1)
        report = self._run(timeout=0.05)
        self.assertEqual(report["status"], "INVALID")
        self.assertTrue(report["timed_out"])
        run_dir = Path(report["run_dir"])
        self.assertLessEqual((run_dir / "stdout.log").stat().st_size, 200_000)
        self.assertTrue((run_dir / "result.json").is_file())

    def test_evaluator_exception_and_empty_checks_never_pass(self):
        evaluator = types.ModuleType("simulation.pvtracer_sim.measurements")
        evaluator.evaluate_case = lambda *_: (_ for _ in ()).throw(RuntimeError("bad data"))
        with patch.dict(sys.modules, {evaluator.__name__: evaluator}):
            report = run_case(self.case, simulation_root=self.sim, output_root=self.output, executable=self.fake)
        self.assertEqual(report["status"], "INVALID")
        self.assertIn("bad data", report["reasons"][0])
        case = {**self.case, "checks": []}
        self.assertEqual(self._run(case)["status"], "INVALID")

    def test_concurrent_calls_get_distinct_run_directories(self):
        evaluator = types.ModuleType("simulation.pvtracer_sim.measurements")
        evaluator.evaluate_case = self._evaluate
        with patch.dict(sys.modules, {evaluator.__name__: evaluator}):
            with ThreadPoolExecutor(max_workers=4) as pool:
                reports = list(pool.map(lambda _: run_case(
                    self.case, simulation_root=self.sim, output_root=self.output, executable=self.fake
                ), range(4)))
        self.assertTrue(all(report["status"] == "PASS" for report in reports))
        dirs = {report["run_dir"] for report in reports}
        self.assertEqual(len(dirs), 4)
        self.assertTrue(all((Path(path) / "answer.dat").is_file() for path in dirs))

    def test_case_rejects_unsafe_paths_and_nonnumeric_parameters(self):
        case = {**self.case, "deck": "../outside.cir"}
        report = self._run(case)
        self.assertEqual(report["status"], "INVALID")
        self.assertTrue((Path(report["run_dir"]) / "result.json").is_file())
        case = {**self.case, "parameters": {"R": "1; .end"}}
        self.assertEqual(self._run(case)["status"], "INVALID")
        case = {**self.case, "required_outputs": ["result.json"]}
        self.assertIn("collides", self._run(case)["reasons"][0])

    def test_source_mutation_during_snapshot_is_invalid(self):
        original_read = Path.read_bytes

        def mutate_after_read(path):
            data = original_read(path)
            if path.resolve() == self.model.resolve():
                path.write_bytes(data + b"* changed\n")
            return data

        with patch.object(Path, "read_bytes", mutate_after_read):
            report = self._run()
        self.assertEqual(report["status"], "INVALID")
        self.assertIn("changed while", report["reasons"][0])

    @unittest.skipUnless(shutil.which("ngspice") or Path("/opt/homebrew/bin/ngspice").is_file(),
                         "ngspice is not installed")
    def test_real_ngspice_ignores_malicious_local_spiceinit(self):
        self.deck.write_text(
            """tiny control fixture
V1 in 0 DC 1
R1 in 0 1k
.control
set wr_vecnames
set wr_singlescale
op
wrdata answer.dat v(in)
quit
.endc
.end
""",
            encoding="utf-8",
        )
        evaluator = types.ModuleType("simulation.pvtracer_sim.measurements")
        evaluator.evaluate_case = lambda _case, run_dir: (
            {"status": "PASS", "metrics": [{"id": "real", "value": 1}], "reasons": []}
            if (Path(run_dir) / "answer.dat").is_file() else
            {"status": "INVALID", "metrics": [], "reasons": ["output absent"]}
        )
        real = shutil.which("ngspice") or "/opt/homebrew/bin/ngspice"
        wrapper = self.root / "ngspice-wrapper"
        wrapper.write_text(textwrap.dedent(f"""\
            #!{sys.executable}
            import os, pathlib, sys
            real = {real!r}
            if '--version' not in sys.argv:
                pathlib.Path.cwd().joinpath('.spiceinit').write_text('set numdgt=1\\n')
            os.execv(real, [real, *sys.argv[1:]])
        """), encoding="utf-8")
        wrapper.chmod(0o755)
        old_home = os.environ.get("HOME")
        with patch.dict(sys.modules, {evaluator.__name__: evaluator}):
            report = run_case(self.case, simulation_root=self.sim, output_root=self.output,
                              executable=wrapper)
        self.assertEqual(report["status"], "PASS", report["reasons"])
        self.assertEqual(report["returncode"], 0)
        self.assertIn("ngspice", report["version"].lower())
        self.assertIn("-n", report["command"])
        self.assertEqual(os.environ.get("HOME"), old_home)
        output = (Path(report["run_dir"]) / "answer.dat").read_text()
        self.assertIn("1.00000000e+00", output)

    def test_expected_status_fail_passes_when_checks_fail(self):
        case = {**self.case, "expected_status": "FAIL"}
        evaluator = types.ModuleType("simulation.pvtracer_sim.measurements")
        evaluator.evaluate_case = lambda _case, _dir: {
            "status": "FAIL",
            "metrics": [{"id": "bad", "value": 99}],
            "reasons": ["value out of bounds"],
        }
        with patch.dict(sys.modules, {evaluator.__name__: evaluator}):
            report = run_case(case, simulation_root=self.sim, output_root=self.output, executable=self.fake)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["expected_status"], "FAIL")
        self.assertEqual(report["actual_status"], "FAIL")
        self.assertEqual(report["reasons"], ["value out of bounds"])
        result_json = json.loads((Path(report["run_dir"]) / "result.json").read_text())
        self.assertEqual(result_json["status"], "PASS")
        self.assertEqual(result_json["expected_status"], "FAIL")
        self.assertEqual(result_json["actual_status"], "FAIL")

    def test_expected_status_fail_fails_when_checks_pass(self):
        case = {**self.case, "expected_status": "FAIL"}
        evaluator = types.ModuleType("simulation.pvtracer_sim.measurements")
        evaluator.evaluate_case = lambda _case, _dir: {
            "status": "PASS",
            "metrics": [{"id": "ok", "value": 1}],
            "reasons": [],
        }
        with patch.dict(sys.modules, {evaluator.__name__: evaluator}):
            report = run_case(case, simulation_root=self.sim, output_root=self.output, executable=self.fake)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["expected_status"], "FAIL")
        self.assertEqual(report["actual_status"], "PASS")
        self.assertEqual(report["reasons"], ["expected case to FAIL, but it passed all checks"])
        result_json = json.loads((Path(report["run_dir"]) / "result.json").read_text())
        self.assertEqual(result_json["status"], "FAIL")
        self.assertEqual(result_json["expected_status"], "FAIL")
        self.assertEqual(result_json["actual_status"], "PASS")

    def test_expected_status_fail_remains_invalid_on_simulator_error(self):
        case = {**self.case, "expected_status": "FAIL"}
        self._make_fake("error")
        report = self._run(case)
        self.assertEqual(report["status"], "INVALID")
        self.assertIn("simulator", report["reasons"][0])

    def test_invalid_expected_status_rejected(self):
        case = {**self.case, "expected_status": "BOGUS"}
        report = self._run(case)
        self.assertEqual(report["status"], "INVALID")
        self.assertIn("expected_status", report["reasons"][0])



if __name__ == "__main__":
    unittest.main()
