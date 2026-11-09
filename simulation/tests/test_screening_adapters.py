"""Contract checks for screening adapter composition and validation."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from simulation.pvtracer_sim.screening.adapters import (
    adapter_metadata, get_adapter, list_adapters, render_deck,
    validate_parameters,
)
from simulation.pvtracer_sim.screening.contracts import normalize_experiment
from simulation.pvtracer_sim.screening.engine import run_experiment
from simulation.pvtracer_sim.screening.protocol import build_schedule


SIMULATION_ROOT = Path(__file__).resolve().parents[1]


def experiment(adapter="ideal", adapter_parameters=None, condition_parameters=None, supply_v=3.3, channel_circuit=None, booster_circuit=None):
    payload = {
        "schema_version": 1,
        "id": "adapter-test",
        "adapter": adapter,
        "source": {"isc_a": 0.003, "resistance_ohm": 100.0},
        "protocol": {
            "initial_voltage_v": 0.1,
            "commands_v": [0.2],
            "precondition_s": 0.001,
            "point_period_s": 0.01,
            "transition_s": 0.001,
            "sample_offsets_s": [0.001],
        },
        "conditions": [{
            "id": "nominal", "temperature_c": 25.0, "supply_v": supply_v,
            "settle_s": 0.001, "max_timestep_s": 0.0001, "seed": 1,
            "parameters": condition_parameters or {},
        }],
        "adapter_parameters": adapter_parameters or {},
        "limits": {
            "voltage_readout_v": {"absolute": 0.01, "relative": 0.0},
            "current_readout_a": {"absolute": 0.0001, "relative": 0.0},
            "command_v": {"absolute": 0.01, "relative": 0.0},
        },
    }
    if channel_circuit is not None:
        payload["channel_circuit"] = channel_circuit
    if booster_circuit is not None:
        payload["booster_circuit"] = booster_circuit
    return normalize_experiment(payload)


class ScreeningAdapterTests(unittest.TestCase):
    def test_physical_defaults_follow_config_without_refitting_decoder(self):
        exp = experiment("pvtracer-tandem")
        condition = exp["conditions"][0]
        config = json.loads((SIMULATION_ROOT / "config/channels.json").read_text())
        config["profiles"]["tandem"]["parameters"].update(RSHUNT=0.6, CINT=20e-9)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "config").mkdir()
            (root / "config/channels.json").write_text(json.dumps(config))
            deck = render_deck(exp, condition, build_schedule(exp, condition), root)
        self.assertIn("RSHUNT=0.6", deck)
        self.assertIn("CINT=2e-08", deck)
        self.assertIn("(200*0.511)", deck)
        self.assertIn("(499000/174000)", deck)

    def test_common_parallel_resistor_override_reaches_both_branches(self):
        exp = experiment("pvtracer-perovskite", condition_parameters={"RFB_PAR": 1e6})
        condition = exp["conditions"][0]
        deck = render_deck(exp, condition, build_schedule(exp, condition), SIMULATION_ROOT)
        self.assertIn("RFB_P_PAR=1000000", deck)
        self.assertIn("RFB_N_PAR=1000000", deck)
        exp["conditions"][0]["parameters"]["RFB_P_PAR"] = 2e6
        deck = render_deck(exp, condition, build_schedule(exp, condition), SIMULATION_ROOT)
        self.assertIn("RFB_P_PAR=2000000", deck)
        self.assertIn("RFB_N_PAR=1000000", deck)

    def test_registry_metadata_is_json_compatible_and_complete(self):
        ids = {item["id"] for item in list_adapters()}
        self.assertEqual(ids, {"ideal", "offset", "slow", "compliance", "pvtracer-perovskite", "pvtracer-tandem"})
        for adapter_id in ids:
            self.assertEqual(adapter_metadata(adapter_id)["id"], adapter_id)
            self.assertTrue(adapter_metadata(get_adapter(adapter_id))["limitations"])

    def test_common_harness_and_canonical_trace_are_shared(self):
        for adapter_id in ("ideal", "offset", "slow", "compliance"):
            exp = experiment(adapter_id, {"voltage_offset_v": 0.012} if adapter_id == "offset" else None)
            condition = exp["conditions"][0]
            deck = render_deck(exp, condition, build_schedule(exp, condition), SIMULATION_ROOT)
            for fragment in ("I_CELL cell_n cell_p", "R_CELL cell_p cell_n", "V_TRUTH cell_p dut_plus",
                             ".temp 25", "let truth_v", "let truth_i", "let command_v",
                             "let reported_v", "let reported_i", "wrdata trace.dat command_v truth_v truth_i reported_v reported_i",
                             "set numdgt=15", "quit\n.endc\n.end"):
                self.assertIn(fragment, deck, (adapter_id, fragment))
            self.assertIn("V_ADAPTER_CURRENT", deck)

    def test_slow_compliance_and_temperature_transfer_parameters_render(self):
        slow = experiment("slow", {"actuator_tau_s": 0.002, "voltage_tau_s": 0.003,
                                    "current_tau_s": 0.004, "voltage_tempco_v_per_c": 1e-4})
        condition = dict(slow["conditions"][0], temperature_c=35.0)
        deck = render_deck(slow, condition, build_schedule(slow, slow["conditions"][0]), SIMULATION_ROOT)
        self.assertIn("C_ACT_LPF", deck)
        self.assertIn("C_VLPF", deck)
        self.assertIn("C_ILPF", deck)
        self.assertIn("0.001", deck)
        self.assertNotIn(" uic", deck)
        clipped = experiment("compliance", {"compliance_min_v": 0.05, "compliance_max_v": 0.15})
        condition = clipped["conditions"][0]
        deck = render_deck(clipped, condition, build_schedule(clipped, condition), SIMULATION_ROOT)
        self.assertIn("min(max(V(command_v)", deck)
        self.assertIn("0.15", deck)

    def test_invalid_adapter_parameters_fail_closed(self):
        exp = experiment("offset")
        exp["adapter_parameters"]["voltage_gain"] = float("nan")
        with self.assertRaisesRegex(ValueError, "finite"):
            validate_parameters(exp, exp["conditions"][0])
        exp = experiment("ideal", condition_parameters={"not_a_parameter": 1.0})
        with self.assertRaisesRegex(ValueError, "unsupported parameters"):
            validate_parameters(exp, exp["conditions"][0])
        exp = experiment("slow", {"actuator_tau_s": -1.0})
        with self.assertRaisesRegex(ValueError, "nonnegative"):
            validate_parameters(exp, exp["conditions"][0])

    def test_perovskite_overrides_change_circuit_but_not_nominal_decoder(self):
        exp = experiment("pvtracer-perovskite", condition_parameters={"RSHUNT": 3.2, "R_FORCE_LEAD": 0.3})
        condition = exp["conditions"][0]
        deck = render_deck(exp, condition, build_schedule(exp, condition), SIMULATION_ROOT)
        self.assertIn("RSHUNT=3.2", deck)
        self.assertIn("R_FORCE_LEAD=0.3", deck)
        self.assertIn("(499000/698000)", deck)
        self.assertIn("(200*3.01)", deck)
        self.assertIn("V(VCOMP)", deck.split("E_IREAD", 1)[-1].split(".control", 1)[0])
        self.assertNotIn("V(dut_plus)", deck.split("E_IREAD", 1)[-1].split(".control", 1)[0])
        self.assertIn("V_VCOMP VCOMP 0 DC 0.25", deck)
        self.assertIn("V_SET VSET 0 PWL (0 0.389879759519038", deck)
        self.assertIn("0.002 0.529759519038076", deck)
        self.assertIn(" uic", deck)
        changed_supply = experiment("pvtracer-perovskite", supply_v=4.1)
        changed_condition = changed_supply["conditions"][0]
        changed_deck = render_deck(changed_supply, changed_condition,
                                   build_schedule(changed_supply, changed_condition), SIMULATION_ROOT)
        self.assertIn("V_3V3 3V3 0 DC 4.1", changed_deck)
        self.assertNotIn("V_3V3 3V3 0 DC 3.3", changed_deck)
        self.assertIn("X_INA190 FORCE_P DRAIN IMEAS VBIAS 3V3 3V3 0 INA190A4", deck)
        self.assertIn("V_ISHUNT dut_plus force_p_cell", deck)
        self.assertIn("V(VMEAS)", deck)
        self.assertNotIn("V(dut_plus)", deck.split("E_IREAD", 1)[-1].split(".control", 1)[0])
        self.assertNotIn("truth_v", deck.split("E_VREAD", 1)[-1].split(".control", 1)[0])
        unsupported = experiment("pvtracer-perovskite", condition_parameters={"IPH": 0.004})
        with self.assertRaisesRegex(ValueError, "unsupported parameters"):
            validate_parameters(unsupported, unsupported["conditions"][0])

    def test_tandem_uses_fixed_effective_feedback_decoder_and_overrideable_physics(self):
        exp = experiment("pvtracer-tandem", condition_parameters={
            "RSHUNT": 0.55, "RFB": 400000, "RFB_PAR": 400000,
        })
        condition = exp["conditions"][0]
        deck = render_deck(exp, condition, build_schedule(exp, condition), SIMULATION_ROOT)
        self.assertIn("RSHUNT=0.55", deck)
        self.assertIn("RFB=400000", deck)
        self.assertIn("RFB_P_PAR=400000", deck)
        self.assertIn("RFB_N_PAR=400000", deck)
        self.assertIn("(499000/174000)", deck)
        self.assertIn("(200*0.511)", deck)
        self.assertIn("(499000+174000)", deck)
        self.assertIn("V(VCOMP)", deck.split("E_IREAD", 1)[-1].split(".control", 1)[0])
        self.assertNotIn("V(dut_plus)", deck.split("E_IREAD", 1)[-1].split(".control", 1)[0])

    def test_sweep_mode_is_numeric_binary_and_reaches_channel_pin(self):
        for value, expected in ((0, "DC 0"), (1, "DC 3.3")):
            exp = experiment("pvtracer-tandem", condition_parameters={"SWEEP_EN": value})
            condition = exp["conditions"][0]
            deck = render_deck(exp, condition, build_schedule(exp, condition), SIMULATION_ROOT)
            self.assertIn(f"V_SWEEP_EN SWEEP_EN 0 {expected}", deck)
            self.assertIn("VSET SWEEP_EN 3V3", deck)
        for value in (-1, 0.5, 2):
            exp = experiment("pvtracer-tandem", condition_parameters={"SWEEP_EN": value})
            with self.assertRaisesRegex(ValueError, "SWEEP_EN"):
                validate_parameters(exp, exp["conditions"][0])

    def test_real_adapter_initialization_is_binary_and_defaults_to_uic(self):
        exp = experiment("pvtracer-perovskite")
        condition = exp["conditions"][0]
        deck = render_deck(exp, condition, build_schedule(exp, condition), SIMULATION_ROOT)
        self.assertIn("INITIALIZE_OP=0: transient with UIC", deck)
        tran_line = next(line for line in deck.splitlines() if line.startswith("tran "))
        self.assertTrue(tran_line.endswith(" uic"))
        explicit_zero = experiment("pvtracer-perovskite", condition_parameters={"INITIALIZE_OP": 0})
        zero_condition = explicit_zero["conditions"][0]
        zero_deck = render_deck(explicit_zero, zero_condition,
                                build_schedule(explicit_zero, zero_condition), SIMULATION_ROOT)
        self.assertEqual(deck, zero_deck)
        for vector, node in (("diag_vmeas", "VMEAS"), ("diag_servo", "SERVO_OUT"),
                             ("diag_gate", "GATE"), ("diag_source", "SOURCE"),
                             ("diag_drain", "DRAIN"), ("diag_force_p", "FORCE_P")):
            self.assertIn(f"let {vector} = v({node})", deck)
            self.assertIn(vector, deck.split("wrdata trace.dat", 1)[1])
        exp = experiment("pvtracer-perovskite", condition_parameters={"INITIALIZE_OP": 1})
        condition = exp["conditions"][0]
        deck = render_deck(exp, condition, build_schedule(exp, condition), SIMULATION_ROOT)
        self.assertIn("INITIALIZE_OP=1: transient without UIC only", deck)
        tran_line = next(line for line in deck.splitlines() if line.startswith("tran "))
        self.assertFalse(tran_line.endswith(" uic"))
        for value in (-1, 0.5, 2):
            exp = experiment("pvtracer-perovskite", condition_parameters={"INITIALIZE_OP": value})
            with self.assertRaisesRegex(ValueError, "INITIALIZE_OP"):
                validate_parameters(exp, exp["conditions"][0])

    def test_default_behavior_is_byte_identical_to_baseline(self):
        exp_omitted = experiment("pvtracer-perovskite")
        exp_explicit = experiment("pvtracer-perovskite", channel_circuit="circuits/channel.cir")
        cond = exp_omitted["conditions"][0]
        sched = build_schedule(exp_omitted, cond)
        deck_omitted = render_deck(exp_omitted, cond, sched, SIMULATION_ROOT)
        deck_explicit = render_deck(exp_explicit, cond, sched, SIMULATION_ROOT)
        self.assertEqual(deck_omitted, deck_explicit)
        expected_include = f'.include "{(SIMULATION_ROOT / "circuits/channel.cir").resolve()}"'
        self.assertIn(expected_include, deck_omitted)
        self.assertIn(
            "X_CHANNEL FORCE_P VCOMP SENSE_P SENSE_N VSET SWEEP_EN 3V3 VBIAS VMEAS SERVO_OUT GATE_INJ GATE SOURCE DRAIN PVTRACER_CHANNEL "
            "RSHUNT=3.01 RDIFF_IN=499000 RFB=698000 RFB_PAR=1e+15 RFB_P_PAR=1e+15 RFB_N_PAR=1e+15 CDIFF=1e-10 "
            "RMEAS_IN=100000 RINT=100000 CINT=4.7e-08 RGATE=100 RGS=100000 RSW_PD=100000 "
            "R_SOURCE=30 RZ=3300 RZ_PLUS=3300 C_PLUS=4.7e-08 VAC_INJ=0",
            deck_omitted,
        )

    def test_candidate_circuit_selection_changes_deck_and_includes_candidate_file(self):
        exp_base = experiment("pvtracer-perovskite")
        cond_base = exp_base["conditions"][0]
        deck_base = render_deck(exp_base, cond_base, build_schedule(exp_base, cond_base), SIMULATION_ROOT)

        exp_cand = experiment("pvtracer-perovskite", channel_circuit="circuits/candidates/channel_type2.cir",
                              condition_parameters={"RZERO": 12000, "CHF": 2.5e-9})
        cond_cand = exp_cand["conditions"][0]
        deck_cand = render_deck(exp_cand, cond_cand, build_schedule(exp_cand, cond_cand), SIMULATION_ROOT)

        self.assertNotEqual(deck_base, deck_cand)
        expected_cand_include = f'.include "{(SIMULATION_ROOT / "circuits/candidates/channel_type2.cir").resolve()}"'
        self.assertIn(expected_cand_include, deck_cand)
        self.assertNotIn("circuits/channel.cir", deck_cand)
        self.assertIn("RZERO=12000", deck_cand)
        self.assertIn("CHF=2.5e-09", deck_cand)
        self.assertIn("(499000/698000)", deck_cand)
        self.assertIn("(200*3.01)", deck_cand)

    def test_candidate_parameter_with_explicit_declaration(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            (temp_root / "config").mkdir()
            (temp_root / "config/channels.json").write_text((SIMULATION_ROOT / "config/channels.json").read_text())
            (temp_root / "circuits" / "candidates").mkdir(parents=True)
            cand_cir = temp_root / "circuits" / "candidates" / "channel_explicit.cir"
            cand_cir.write_text(
                "* Candidate channel with explicit parameter declaration\n"
                "* PARAMS: R_SOURCE, C_PLUS\n"
                ".subckt PVTRACER_CHANNEL FORCE_P VCOMP SENSE_P SENSE_N VSET SWEEP_EN 3V3 VBIAS VMEAS SERVO_OUT GATE_INJ GATE SOURCE DRAIN\n"
                "+ PARAMS: RSHUNT=3.01 RDIFF_IN=499k RFB=698k RFB_PAR=1e15 RFB_P_PAR={RFB_PAR} RFB_N_PAR={RFB_PAR} CDIFF=100p "
                "RMEAS_IN=10k RINT=10k CINT=10n RGATE=47 RGS=100k RSW_PD=100k VAC_INJ=0\n"
                ".ends PVTRACER_CHANNEL\n"
            )
            exp = experiment("pvtracer-perovskite", channel_circuit="circuits/candidates/channel_explicit.cir",
                             condition_parameters={"R_SOURCE": 30.0, "C_PLUS": 4.7e-8})
            cond = exp["conditions"][0]
            deck = render_deck(exp, cond, build_schedule(exp, cond), temp_root)
            self.assertIn("R_SOURCE=30", deck)
            self.assertIn("C_PLUS=4.7e-08", deck)

    def test_missing_channel_circuit_fails_closed(self):
        exp_missing = experiment("pvtracer-perovskite", channel_circuit="circuits/candidates/nonexistent.cir")
        cond = exp_missing["conditions"][0]
        with self.assertRaises((FileNotFoundError, ValueError)):
            validate_parameters(exp_missing, cond, SIMULATION_ROOT)
        with self.assertRaises((FileNotFoundError, ValueError)):
            render_deck(exp_missing, cond, build_schedule(exp_missing, cond), SIMULATION_ROOT)

        with tempfile.TemporaryDirectory() as run_dir:
            result = run_experiment(exp_missing, output_root=run_dir, simulation_root=SIMULATION_ROOT)
            self.assertEqual("INVALID", result["status"])
            self.assertTrue(any("nonexistent.cir" in reason for reason in result["reasons"]))
            self.assertTrue((Path(result["run_dir"]) / "screening.json").is_file())

    def test_unaccepted_subcircuit_parameter_is_rejected(self):
        exp_default = experiment("pvtracer-perovskite", condition_parameters={"RZERO": 10000})
        with self.assertRaisesRegex(ValueError, "unsupported parameters for pvtracer-perovskite: RZERO"):
            validate_parameters(exp_default, exp_default["conditions"][0], SIMULATION_ROOT)

        exp_cand_valid = experiment("pvtracer-perovskite", channel_circuit="circuits/candidates/channel_type2.cir",
                                    condition_parameters={"RZERO": 10000, "CHF": 1e-9})
        params = validate_parameters(exp_cand_valid, exp_cand_valid["conditions"][0], SIMULATION_ROOT)
        self.assertEqual(params["RZERO"], 10000.0)
        self.assertEqual(params["CHF"], 1e-9)

        exp_cand_invalid = experiment("pvtracer-perovskite", channel_circuit="circuits/candidates/channel_type2.cir",
                                      condition_parameters={"TOTALLY_BOGUS": 123})
        with self.assertRaisesRegex(ValueError, "unsupported parameters for pvtracer-perovskite: TOTALLY_BOGUS"):
            validate_parameters(exp_cand_invalid, exp_cand_invalid["conditions"][0], SIMULATION_ROOT)

    def test_candidate_circuit_archive_snapshot_and_sha256_metadata(self):
        exp = experiment("pvtracer-perovskite", channel_circuit="circuits/candidates/channel_type2.cir")
        with tempfile.TemporaryDirectory() as run_dir, patch(
            "simulation.pvtracer_sim.screening.engine.run_case",
            return_value={"status": "PASS", "run_dir": run_dir, "reasons": []}
        ), patch(
            "simulation.pvtracer_sim.screening.engine._read_wrdata",
            return_value=({"time": [0.0, 0.01]}, "time")
        ), patch(
            "simulation.pvtracer_sim.screening.metrics.evaluate_trace",
            return_value={"status": "PASS", "metrics": [], "samples": [], "reasons": []}
        ):
            result = run_experiment(exp, output_root=run_dir, simulation_root=SIMULATION_ROOT)
            archive = Path(result["run_dir"])
            cand_path = SIMULATION_ROOT / "circuits/candidates/channel_type2.cir"
            expected_hash = hashlib.sha256(cand_path.read_bytes()).hexdigest()

            self.assertIn("channel_circuit", result)
            self.assertEqual("circuits/candidates/channel_type2.cir", result["channel_circuit"]["path"])
            self.assertEqual(expected_hash, result["channel_circuit"]["sha256"])
            self.assertTrue((archive / "channel_circuit.cir").is_file())
            self.assertEqual(expected_hash, hashlib.sha256((archive / "channel_circuit.cir").read_bytes()).hexdigest())

            manifest = json.loads((archive / "evidence_manifest.json").read_text())
            manifest_files = {entry["path"]: entry["sha256"] for entry in manifest["files"]}
            self.assertIn("channel_circuit.cir", manifest_files)
            self.assertEqual(expected_hash, manifest_files["channel_circuit.cir"])

    def test_default_booster_behavior_is_byte_identical_to_baseline(self):
        exp_omitted = experiment("pvtracer-perovskite")
        exp_ideal = experiment("pvtracer-perovskite", booster_circuit="ideal")
        exp_none = experiment("pvtracer-perovskite", booster_circuit=None)
        cond = exp_omitted["conditions"][0]
        sched = build_schedule(exp_omitted, cond)
        deck_omitted = render_deck(exp_omitted, cond, sched, SIMULATION_ROOT)
        deck_ideal = render_deck(exp_ideal, cond, sched, SIMULATION_ROOT)
        deck_none = render_deck(exp_none, cond, sched, SIMULATION_ROOT)
        self.assertEqual(deck_omitted, deck_ideal)
        self.assertEqual(deck_omitted, deck_none)
        self.assertIn("V_VCOMP VCOMP 0 DC 0.25", deck_omitted)
        self.assertNotIn("X_BOOSTER", deck_omitted)

    def test_real_booster_circuit_selection_changes_deck_and_omits_ideal_source(self):
        exp_ideal = experiment("pvtracer-perovskite")
        cond = exp_ideal["conditions"][0]
        sched = build_schedule(exp_ideal, cond)
        deck_ideal = render_deck(exp_ideal, cond, sched, SIMULATION_ROOT)

        exp_real = experiment("pvtracer-perovskite", booster_circuit="circuits/booster.cir")
        deck_real = render_deck(exp_real, cond, sched, SIMULATION_ROOT)
        self.assertNotEqual(deck_ideal, deck_real)
        expected_booster_include = f'.include "{(SIMULATION_ROOT / "circuits/booster.cir").resolve()}"'
        expected_opa_include = f'.include "{(SIMULATION_ROOT / "models/OPA2310.lib").resolve()}"'
        self.assertIn(expected_booster_include, deck_real)
        self.assertIn(expected_opa_include, deck_real)
        self.assertIn("X_BOOSTER 3V3 VBIAS VCOMP VCOMP_BOOSTER", deck_real)
        self.assertNotIn("V_VCOMP VCOMP 0 DC", deck_real)
        self.assertIn("X_HARNESS FORCE_P VCOMP", deck_real)
        self.assertIn("X_CHANNEL FORCE_P VCOMP", deck_real)
        self.assertIn("V(VCOMP)", deck_real)

        exp_cand = experiment("pvtracer-tandem", booster_circuit="circuits/candidates/booster_dual_feedback.cir")
        cond_cand = exp_cand["conditions"][0]
        sched_cand = build_schedule(exp_cand, cond_cand)
        deck_cand = render_deck(exp_cand, cond_cand, sched_cand, SIMULATION_ROOT)
        expected_cand_include = f'.include "{(SIMULATION_ROOT / "circuits/candidates/booster_dual_feedback.cir").resolve()}"'
        self.assertIn(expected_cand_include, deck_cand)
        self.assertIn("X_BOOSTER 3V3 VBIAS VCOMP VCOMP_BOOSTER_DUAL_FB", deck_cand)
        self.assertNotIn("V_VCOMP VCOMP 0 DC", deck_cand)

    def test_missing_booster_circuit_fails_closed(self):
        exp_missing = experiment("pvtracer-perovskite", booster_circuit="circuits/candidates/nonexistent_booster.cir")
        cond = exp_missing["conditions"][0]
        with self.assertRaises((FileNotFoundError, ValueError)):
            validate_parameters(exp_missing, cond, SIMULATION_ROOT)
        with self.assertRaises((FileNotFoundError, ValueError)):
            render_deck(exp_missing, cond, build_schedule(exp_missing, cond), SIMULATION_ROOT)

        with tempfile.TemporaryDirectory() as run_dir:
            result = run_experiment(exp_missing, output_root=run_dir, simulation_root=SIMULATION_ROOT)
            self.assertEqual("INVALID", result["status"])
            self.assertTrue(any("nonexistent_booster.cir" in reason for reason in result["reasons"]))
            self.assertTrue((Path(result["run_dir"]) / "screening.json").is_file())

    def test_booster_circuit_archive_snapshot_and_sha256_metadata(self):
        exp_real = experiment("pvtracer-perovskite", booster_circuit="circuits/booster.cir")
        with tempfile.TemporaryDirectory() as run_dir, patch(
            "simulation.pvtracer_sim.screening.engine.run_case",
            return_value={"status": "PASS", "run_dir": run_dir, "reasons": []}
        ), patch(
            "simulation.pvtracer_sim.screening.engine._read_wrdata",
            return_value=({"time": [0.0, 0.01]}, "time")
        ), patch(
            "simulation.pvtracer_sim.screening.metrics.evaluate_trace",
            return_value={"status": "PASS", "metrics": [], "samples": [], "reasons": []}
        ):
            result = run_experiment(exp_real, output_root=run_dir, simulation_root=SIMULATION_ROOT)
            archive = Path(result["run_dir"])
            booster_path = SIMULATION_ROOT / "circuits/booster.cir"
            expected_hash = hashlib.sha256(booster_path.read_bytes()).hexdigest()

            self.assertIn("booster_circuit", result)
            self.assertEqual("circuits/booster.cir", result["booster_circuit"]["path"])
            self.assertEqual(expected_hash, result["booster_circuit"]["sha256"])
            self.assertTrue((archive / "booster_circuit.cir").is_file())
            self.assertEqual(expected_hash, hashlib.sha256((archive / "booster_circuit.cir").read_bytes()).hexdigest())

            manifest = json.loads((archive / "evidence_manifest.json").read_text())
            manifest_files = {entry["path"]: entry["sha256"] for entry in manifest["files"]}
            self.assertIn("booster_circuit.cir", manifest_files)
            self.assertEqual(expected_hash, manifest_files["booster_circuit.cir"])

        exp_ideal = experiment("pvtracer-perovskite", booster_circuit="ideal")
        with tempfile.TemporaryDirectory() as run_dir, patch(
            "simulation.pvtracer_sim.screening.engine.run_case",
            return_value={"status": "PASS", "run_dir": run_dir, "reasons": []}
        ), patch(
            "simulation.pvtracer_sim.screening.engine._read_wrdata",
            return_value=({"time": [0.0, 0.01]}, "time")
        ), patch(
            "simulation.pvtracer_sim.screening.metrics.evaluate_trace",
            return_value={"status": "PASS", "metrics": [], "samples": [], "reasons": []}
        ):
            result_ideal = run_experiment(exp_ideal, output_root=run_dir, simulation_root=SIMULATION_ROOT)
            archive_ideal = Path(result_ideal["run_dir"])
            self.assertEqual({"type": "ideal", "voltage_v": 0.250}, result_ideal["booster_circuit"])
            self.assertFalse((archive_ideal / "booster_circuit.cir").is_file())

    def test_tandem_adapter_dynamically_binds_rz0_and_rsource(self):
        """Verify that pvtracer-tandem adapter renders RZ=0 and R_SOURCE=2.0 from channels.json, eliminating stale defaults."""
        exp = experiment("pvtracer-tandem")
        condition = exp["conditions"][0]
        deck = render_deck(exp, condition, build_schedule(exp, condition), SIMULATION_ROOT)
        self.assertIn("R_SOURCE=2", deck)
        self.assertIn("RZ=0", deck)
        self.assertIn("RZ_PLUS=0", deck)
        self.assertIn("C_PLUS=2.2e-08", deck)
        self.assertIn("CINT=2.2e-08", deck)
        self.assertIn("RINT=20000", deck)
        self.assertIn("RMEAS_IN=20000", deck)
        self.assertIn("RSHUNT=0.511", deck)
        # Ensure stale perovskite defaults are completely eradicated from the tandem instance
        self.assertNotIn("RZ=3300", deck)
        self.assertNotIn("R_SOURCE=30", deck)

    def test_corner_deck_render_and_validation_exports(self):
        """Verify corner deck rendering and validation functions work directly from adapters module."""
        from simulation.pvtracer_sim.screening.adapters import (
            DeckParameterMismatchError,
            render_corner_deck,
            validate_deck_parameters,
        )
        p_deck = render_corner_deck("perovskite", simulation_root=SIMULATION_ROOT)
        validate_deck_parameters(p_deck, "perovskite", simulation_root=SIMULATION_ROOT)

        t_deck = render_corner_deck("tandem", simulation_root=SIMULATION_ROOT)
        validate_deck_parameters(t_deck, "tandem", simulation_root=SIMULATION_ROOT)

        with self.assertRaises(DeckParameterMismatchError):
            validate_deck_parameters(t_deck, "perovskite", simulation_root=SIMULATION_ROOT)


if __name__ == "__main__":
    unittest.main()
