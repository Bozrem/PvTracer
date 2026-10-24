"""Contract checks for screening adapter composition and validation."""
from pathlib import Path
import unittest

from simulation.pvtracer_sim.screening.adapters import (
    adapter_metadata, get_adapter, list_adapters, render_deck,
    validate_parameters,
)
from simulation.pvtracer_sim.screening.contracts import normalize_experiment
from simulation.pvtracer_sim.screening.protocol import build_schedule


SIMULATION_ROOT = Path(__file__).resolve().parents[1]


def experiment(adapter="ideal", adapter_parameters=None, condition_parameters=None, supply_v=3.3):
    return normalize_experiment({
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
    })


class ScreeningAdapterTests(unittest.TestCase):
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
        self.assertEqual(ids, {"ideal", "offset", "slow", "compliance", "pvtracer-perovskite"})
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
        self.assertNotIn("+V(VCOMP)", deck)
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
        self.assertNotIn("truth_v", deck.split("E_VREAD", 1)[-1].split(".control", 1)[0])
        unsupported = experiment("pvtracer-perovskite", condition_parameters={"IPH": 0.004})
        with self.assertRaisesRegex(ValueError, "unsupported parameters"):
            validate_parameters(unsupported, unsupported["conditions"][0])


if __name__ == "__main__":
    unittest.main()
