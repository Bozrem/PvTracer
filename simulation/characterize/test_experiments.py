"""Exercise the same simulator path as circuit development with known references."""

import contextlib
import csv
from dataclasses import replace
import io
import json
import math
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from simulation.characterize.circuit import load_circuit
from simulation.characterize.cli import _profile, main
from simulation.characterize.experiments import calibrate, run_experiment
from simulation.characterize.provenance import _runtime_files, run_metadata
from simulation.characterize.scenarios import nominal
from simulation.characterize.spice import run_spice

REFERENCES = Path(__file__).resolve().parent / "references"


@unittest.skipUnless(shutil.which("ngspice"), "ngspice unavailable")
class ReferenceExperiments(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.conditions = nominal("perovskite")

    def characterize(self, reference, experiment, **kwargs):
        circuit = load_circuit(REFERENCES / f"{reference}.json")
        result = run_experiment(circuit, experiment, self.conditions,
                                self.root / f"{reference}-{experiment}", **kwargs)
        self.assertNotIn("unavailable", result, result.get("unavailable"))
        return result

    def test_working_sweep_reports_independent_terminal_truth(self):
        result = self.characterize("ideal", "sweep")
        points = result["points"]
        settling = result["settling"]
        self.assertEqual(len(settling["points"]), 60)
        self.assertEqual(settling["points"][0]["status"], "no_transition")
        self.assertAlmostEqual(settling["points"][1]["update_s"],
                               result["point_updates_s"][1])
        self.assertAlmostEqual(settling["points"][-1]["dwell_end_s"],
                               result["point_updates_s"][-1] + self.conditions.dwell_s)
        self.assertEqual(len(points), 60)
        self.assertTrue(all(len(p["sample_times_s"]) == 4 for p in points))
        endpoint = points[-1]
        self.assertEqual(endpoint["command_v"], 0)
        self.assertLess(abs(endpoint["tracking_error_v"]), 0.001)
        # Steady current near short circuit is about 3 mA for this fixture.
        self.assertAlmostEqual(endpoint["terminal_i"], 0.003, delta=10e-6)
        self.assertLess(result["errors"]["voltage_error_v"]["max_abs"]["value"], 1e-8)
        self.assertLess(result["errors"]["current_error_a"]["max_abs"]["value"], 1e-8)

    def test_long_dwell_sweep_measures_bounded_transition_before_dwell_cutoff(self):
        conditions = replace(self.conditions, dwell_s=0.02, precondition_s=0.002)
        circuit = load_circuit(REFERENCES / "ideal.json")
        result = run_experiment(circuit, "sweep", conditions, self.root / "long-dwell")
        self.assertNotIn("unavailable", result)
        point = result["settling"]["points"][1]
        self.assertEqual(point["status"], "settled")
        self.assertGreater(point["settle_s"], 0)
        self.assertLessEqual(point["settle_s"], conditions.dwell_s)
        self.assertAlmostEqual(point["update_s"], result["point_updates_s"][1])
        final = result["settling"]["points"][-1]
        self.assertAlmostEqual(final["dwell_end_s"] - final["update_s"], conditions.dwell_s)

    def test_offsets_are_measured_separately_and_calibration_only_changes_readout(self):
        ideal = self.characterize("ideal", "step")
        faulty = load_circuit(REFERENCES / "offset.json")
        calibration = calibrate(faulty, self.conditions, self.root / "calibration")
        offset = self.characterize("offset", "step", calibration=calibration)
        signals = offset["transient"]["signals"]
        clean = ideal["transient"]["signals"]
        corrected = offset["calibrated_transient"]["signals"]
        self.assertAlmostEqual(signals["voltage_error_v"]["late_mean"], 0.010, delta=1e-6)
        self.assertAlmostEqual(signals["current_error_a"]["late_mean"], 400e-6, delta=1e-8)
        self.assertAlmostEqual(signals["tracking_error_v"]["late_mean"] -
                               clean["tracking_error_v"]["late_mean"], 0.005, delta=1e-4)
        self.assertAlmostEqual(corrected["voltage_error_v"]["late_mean"], 0, delta=1e-6)
        self.assertAlmostEqual(corrected["current_error_a"]["late_mean"], 0, delta=1e-8)
        self.assertEqual(corrected["tracking_error_v"], signals["tracking_error_v"])

    def test_ringing_is_visible_in_full_waveform_even_with_accurate_readout(self):
        ideal = self.characterize("ideal", "step")["transient"]
        ringing = self.characterize("ringing", "step")["transient"]
        self.assertGreater(ringing["signals"]["terminal_v"]["max"] -
                           ideal["signals"]["terminal_v"]["max"], 0.010)
        self.assertGreater(ringing["delay_errors"][0.001]["tracking_error_v"]["max_abs"],
                           0.010)
        self.assertLess(ringing["signals"]["voltage_error_v"]["max_abs"], 1e-8)

    def test_cli_runs_same_seed_schedule_at_each_temperature(self):
        with contextlib.redirect_stdout(io.StringIO()):
            status = main([str(REFERENCES / "offset.json"), "sweep", "--output",
                           str(self.root), "--temperature", "27", "--temperature",
                           "60", "--seed", "42", "--jitter", "0.2"])
        self.assertEqual(status, 0)  # Measured defects do not cause a process failure.
        run_path, = self.root.glob("*/run.json")
        run = json.loads(run_path.read_text())
        cold, warm = [json.loads((run_path.parent / p).read_text()) for p in run["cases"]]
        self.assertEqual(cold["point_updates_s"], warm["point_updates_s"])
        self.assertEqual(len(cold["settling"]["points"]), 60)
        self.assertEqual(cold["settling"]["points"][0]["status"], "no_transition")
        transitions = cold["settling"]["points"][1:]
        self.assertTrue(transitions)
        self.assertTrue(all(point["status"] == "reference_uncertain" and
                            point["settle_s"] is None for point in transitions))
        with (run_path.parent / "delays.csv").open(newline="") as stream:
            temperatures = {float(row["temperature_c"]) for row in csv.DictReader(stream)}
        self.assertEqual(temperatures, {27, 60})

    def test_sense_leakage_keeps_truth_outside_the_readout_path(self):
        (self.root / "leak.cir").write_text("""* Sense leakage oracle
.subckt REF force_p force_n sense_p sense_n command sweep_en supply ground readout_v readout_i exposed
R_load force_p force_n 100
R_input sense_p exposed 1Meg
E_read readout_v ground exposed sense_n 1
V_read_i readout_i ground 0
.ends REF
""")
        descriptor = self.root / "leak.json"
        descriptor.write_text(json.dumps({
            "kind": "channel", "subckt": "REF", "netlist": "leak.cir",
            "leakage_pins": {"input": "exposed"},
        }))
        fixture = self.root / "fixture.json"
        fixture.write_text(json.dumps({
            "harness": {"sense_r_ohm": [2, .275]},
            "leakage": {"input": {"current_a": 1e-9, "to": "ground"}},
        }))
        with contextlib.redirect_stdout(io.StringIO()):
            status = main([str(descriptor), "step", "--fixture", str(fixture),
                           "--output", str(self.root / "runs")])
        self.assertEqual(status, 0)
        result_path, = (self.root / "runs").glob("*/case-001/result.json")
        measured = json.loads(result_path.read_text())["transient"]["signals"]
        self.assertAlmostEqual(measured["voltage_error_v"]["late_mean"], -(1e6 + 2) * 1e-9, delta=1e-9)
        self.assertAlmostEqual(measured["terminal_i"]["end"],
                               .003 * (1 - measured["terminal_v"]["end"] / 1.2), delta=1e-12)

    def test_static_offsets_use_independent_truth_at_every_point(self):
        for experiment in ("readout", "compliance"):
            with self.subTest(experiment=experiment):
                result = self.characterize("offset", experiment)
                self.assertEqual(len(result["loads"]), 2 if experiment == "readout" else 1)
                for load in result["loads"]:
                    self.assertNotIn("unavailable", load)
                    self.assertEqual(len(load["points"]), 5)
                    for point in load["points"]:
                        self.assertAlmostEqual(point["voltage_error_v"], .010, delta=1e-8)
                        self.assertAlmostEqual(point["current_error_a"], .0004, delta=1e-8)
                        # 100 A/V sink, 5 mV command offset, and fixture R=Voc/Isc.
                        expected_v = (100 * (point["command_v"] + .005) + load["isc_a"]) / (
                            100 + load["isc_a"] / self.conditions.voc_v)
                        self.assertAlmostEqual(point["terminal_v"], expected_v, delta=1e-7)

    def test_incomplete_static_and_calibration_traces_are_unavailable(self):
        def shortened(*args, **kwargs):
            trace = run_spice(*args, **kwargs)
            # Retain every accepted sample, but remove the last 1 ms of the run.
            count = sum(t <= trace["time"][-1] - .001 for t in trace["time"])
            return {name: values[:count] for name, values in trace.items()}

        with patch("simulation.characterize.experiments.run_spice", side_effect=shortened):
            with contextlib.redirect_stdout(io.StringIO()):
                status = main([str(REFERENCES / "ideal.json"), "compliance",
                               "--output", str(self.root)])
            self.assertEqual(status, 1)
            result_path, = self.root.glob("*/case-001/result.json")
            result = json.loads(result_path.read_text())
            self.assertIn("before requested stop", result["loads"][0]["unavailable"])
            with self.assertRaisesRegex(ValueError, "before requested stop"):
                calibrate(load_circuit(REFERENCES / "ideal.json"), self.conditions,
                          self.root / "calibration")

    def test_booster_load_application_release_and_response_against_rc(self):
        # Independent reference: Zout=1/(1+s*100us), 25 mA gives 25 mV droop.
        (self.root / "rc.cir").write_text('''* RC reference
.subckt RC supply reference output ground
Eref internal ground reference ground 1
Rout internal output 1
Cout output ground 100u
.ends RC
''')
        descriptor = self.root / "rc.json"
        descriptor.write_text(json.dumps({"kind": "booster", "subckt": "RC", "netlist": "rc.cir"}))
        circuit = load_circuit(descriptor)
        step = run_experiment(circuit, "load-step", self.conditions, self.root / "step")
        self.assertNotIn("unavailable", step)
        application = step["application"]
        release = step["release"]
        self.assertAlmostEqual(application["signals"]["tracking_error_v"]["late_mean"], -.025, delta=1e-8)
        self.assertAlmostEqual(release["signals"]["tracking_error_v"]["late_mean"], 0, delta=1e-8)
        # Account for the fixture's 1 us linear load edge, not an ideal step.
        decay = (1e-4 / 1e-6) * math.expm1(1e-6 / 1e-4) * math.exp(-.001 / 1e-4)
        self.assertAlmostEqual(application["delay_errors"][.001]["tracking_error_v"]["signed_at_delay"],
                               -.025 * (1 - decay), delta=1e-7)
        self.assertAlmostEqual(release["delay_errors"][.001]["tracking_error_v"]["signed_at_delay"],
                               -.025 * decay, delta=1e-7)
        response = run_experiment(circuit, "response", self.conditions, self.root / "response")
        self.assertNotIn("unavailable", response)
        self.assertEqual(response["peak_frequency_hz"], 1)
        self.assertAlmostEqual(response["peak_magnitude"], abs(1 / (1 + 2j * math.pi * 1e-4)), delta=1e-9)
        self.assertAlmostEqual(response["bias"]["output_v"], .2375, delta=1e-9)


class CliProfileInferenceTests(unittest.TestCase):
    def test_profile_infers_cell_tokens_and_rejects_ambiguous_names(self):
        self.assertEqual(_profile(Path("tandem.json")), "tandem")
        self.assertEqual(_profile(Path("tandem-source-comp.json")), "tandem")
        self.assertEqual(_profile(Path("silicon-shunt-1r05.json")), "silicon")
        self.assertEqual(_profile(Path("perovskite_linear_5.json")), "perovskite")
        with self.assertRaisesRegex(ValueError, "ambiguous cell profile"):
            _profile(Path("tandem-perovskite-pair.json"))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(_profile(Path("custom_channel.json"), "channel"), "perovskite")
        self.assertIn("defaulting to 'perovskite'", buf.getvalue())
        buf_booster = io.StringIO()
        with contextlib.redirect_stdout(buf_booster):
            self.assertEqual(_profile(Path("booster_270.json"), "booster"), "perovskite")
        self.assertEqual(buf_booster.getvalue(), "")


class ProvenanceAndCliGridTests(unittest.TestCase):
    def test_runtime_files_exclude_unit_tests_and_circuit_fingerprint_tracks_netlist(self):
        runtime = _runtime_files()
        self.assertFalse(any(p.name.startswith("test_") and p.suffix == ".py" for p in runtime))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            netlist = root / "dut.cir"
            netlist.write_text(".subckt DUT a b\nR1 a b 10\n.ends DUT\n", encoding="utf-8")
            desc = root / "dut.json"
            desc.write_text(json.dumps({"kind": "booster", "subckt": "DUT", "netlist": "dut.cir"}), encoding="utf-8")
            meta1 = run_metadata(desc)
            netlist.write_text(".subckt DUT a b\nR1 a b 20\n.ends DUT\n", encoding="utf-8")
            meta2 = run_metadata(desc)
            self.assertEqual(meta1["framework_fingerprint"], meta2["framework_fingerprint"])
            self.assertNotEqual(meta1["circuit_fingerprint"], meta2["circuit_fingerprint"])

    @unittest.skipUnless(shutil.which("ngspice"), "ngspice unavailable")
    def test_parallel_cli_propagates_numerics_and_sweeps_multi_condition_grid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fix_a = root / "fix_a.json"
            fix_a.write_text(json.dumps({"harness": {"force_r_ohm": [0.1, 0.1]}}), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                status1 = main([
                    str(REFERENCES / "ideal.json"), "step",
                    "--supply-v", "3.135", "--supply-v", "3.465",
                    "--mode", "hold", "--mode", "sweep",
                    "--fixture", "none", "--fixture", str(fix_a),
                    "--precondition-ms", "2", "--observation-ms", "2",
                    "--abstol-a", "1e-10", "--vntol-v", "1e-5",
                    "--jobs", "1", "--output", str(root / "seq"),
                ])
                status2 = main([
                    str(REFERENCES / "ideal.json"), "step",
                    "--supply-v", "3.135", "--supply-v", "3.465",
                    "--mode", "hold", "--mode", "sweep",
                    "--fixture", "none", "--fixture", str(fix_a),
                    "--precondition-ms", "2", "--observation-ms", "2",
                    "--abstol-a", "1e-10", "--vntol-v", "1e-5",
                    "--jobs", "4", "--output", str(root / "par"),
                ])
            self.assertEqual(status1, 0)
            self.assertEqual(status2, 0)
            seq_manifest = json.loads(next((root / "seq").glob("*/run.json")).read_text())
            par_manifest = json.loads(next((root / "par").glob("*/run.json")).read_text())
            self.assertEqual(len(seq_manifest["cases"]), 8)
            self.assertEqual(len(par_manifest["cases"]), 8)
            self.assertIn("fixture", par_manifest["additional_inputs"])
            seq_dir = next((root / "seq").glob("*"))
            par_dir = next((root / "par").glob("*"))
            for rel in par_manifest["cases"]:
                s_res = json.loads((seq_dir / rel).read_text())
                p_res = json.loads((par_dir / rel).read_text())
                self.assertEqual(s_res["conditions"], p_res["conditions"])
                self.assertEqual(
                    s_res["transient"]["signals"]["tracking_error_v"],
                    p_res["transient"]["signals"]["tracking_error_v"],
                )
                inputs = json.loads((par_dir / Path(rel).parent / "trace/inputs.json").read_text())
                self.assertEqual(inputs["settings"]["abstol"], 1e-10)
                self.assertEqual(inputs["settings"]["vntol"], 1e-5)
