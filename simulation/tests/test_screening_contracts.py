"""Contract and schedule tests for screening schema v1."""
from __future__ import annotations

import copy
import math
import unittest

from simulation.pvtracer_sim.screening.contracts import ContractError, normalize_experiment
from simulation.pvtracer_sim.screening.protocol import build_schedule


def experiment() -> dict:
    return {
        "schema_version": 1,
        "id": "unit_screen",
        "adapter": "ideal",
        "source": {"isc_a": 0.02, "resistance_ohm": 100.0},
        "protocol": {
            "commands_v": [-1.0, 1.0],
            "point_period_s": 2.0,
            "transition_s": 0.2,
            "sample_offsets_s": [0.1, 0.2],
            "precondition_s": 0.5,
        },
        "conditions": [{
            "id": "room",
            "temperature_c": 25,
            "supply_v": 3.3,
            "settle_s": 0.3,
            "max_timestep_s": 0.1,
        }],
        "limits": {
            "voltage_readout_v": {"absolute": 0.01, "relative": 0.001},
            "current_readout_a": {"absolute": 0.0001, "relative": 0.001},
            "command_v": {"absolute": 0.02, "relative": 0},
        },
    }


class NormalizeExperimentTests(unittest.TestCase):
    def test_defaults_and_idempotence(self) -> None:
        raw = experiment()
        normalized = normalize_experiment(raw)
        self.assertEqual(normalized["description"], "")
        self.assertEqual(normalized["channel_circuit"], "circuits/channel.cir")
        self.assertEqual(normalized["booster_circuit"], "ideal")
        self.assertEqual(normalized["source"]["capacitance_f"], 0.0)
        self.assertEqual(normalized["protocol"]["initial_voltage_v"], 0.0)
        self.assertEqual(normalized["protocol"]["sample_offsets_s"], [0.1, 0.2])
        self.assertEqual(normalized["conditions"][0]["seed"], 0)
        self.assertEqual(normalized["conditions"][0]["parameters"], {})
        self.assertEqual(normalize_experiment(normalized), normalized)
        self.assertEqual(set(normalized), {
            "schema_version", "id", "adapter", "description", "source", "protocol", "conditions", "limits",
            "channel_circuit", "booster_circuit",
        })

    def test_channel_circuit_validation(self) -> None:
        obj = experiment()
        obj["channel_circuit"] = "circuits/candidates/channel_integral.cir"
        normalized = normalize_experiment(obj)
        self.assertEqual(normalized["channel_circuit"], "circuits/candidates/channel_integral.cir")

        for bad in ("/absolute/path.cir", "../outside.cir", "nested/../../bad.cir", "", "   ", 123, None, True):
            bad_obj = experiment()
            bad_obj["channel_circuit"] = bad
            with self.subTest(bad=bad), self.assertRaises(ContractError):
                normalize_experiment(bad_obj)

    def test_booster_circuit_validation(self) -> None:
        obj = experiment()
        obj["booster_circuit"] = "circuits/candidates/booster_dual_feedback.cir"
        normalized = normalize_experiment(obj)
        self.assertEqual(normalized["booster_circuit"], "circuits/candidates/booster_dual_feedback.cir")

        obj_ideal = experiment()
        obj_ideal["booster_circuit"] = "ideal"
        self.assertEqual(normalize_experiment(obj_ideal)["booster_circuit"], "ideal")

        obj_none = experiment()
        obj_none["booster_circuit"] = None
        self.assertEqual(normalize_experiment(obj_none)["booster_circuit"], "ideal")

        for bad in ("/absolute/path.cir", "../outside.cir", "nested/../../bad.cir", "", "   ", 123, True):
            bad_obj = experiment()
            bad_obj["booster_circuit"] = bad
            with self.subTest(bad=bad), self.assertRaises(ContractError):
                normalize_experiment(bad_obj)

    def test_rejects_unknown_keys_at_contract_boundaries(self) -> None:
        cases = []
        obj = experiment(); obj["extra"] = 1; cases.append(obj)
        obj = experiment(); obj["source"]["voltage_v"] = 0; cases.append(obj)
        obj = experiment(); obj["protocol"]["wait_s"] = 4; cases.append(obj)
        obj = experiment(); obj["conditions"][0]["mystery"] = 2; cases.append(obj)
        obj = experiment(); obj["limits"]["voltage_readout_v"]["tolerance"] = 1; cases.append(obj)
        for obj in cases:
            with self.subTest(obj=obj):
                with self.assertRaises(ContractError):
                    normalize_experiment(obj)

    def test_rejects_non_json_values_nonfinite_and_boolean_numbers(self) -> None:
        for mutate in (
            lambda x: x["source"].update(isc_a=True),
            lambda x: x["protocol"].update(initial_voltage_v=float("nan")),
            lambda x: x["conditions"][0].update(supply_v=float("inf")),
            lambda x: x["conditions"][0].update(parameters={"x": (1, 2)}),
            lambda x: x["limits"].update(voltage_readout_v={"absolute": False, "relative": 0}),
        ):
            obj = experiment(); mutate(obj)
            with self.assertRaises(ContractError):
                normalize_experiment(obj)

    def test_critical_values_are_required_and_ranges_are_checked(self) -> None:
        for section, key in (("source", "isc_a"), ("protocol", "commands_v"), ("protocol", "point_period_s"), ("conditions", "settle_s")):
            obj = experiment()
            if section == "conditions":
                del obj[section][0][key]
            else:
                del obj[section][key]
            with self.subTest(section=section, key=key), self.assertRaises(ContractError):
                normalize_experiment(obj)
        obj = experiment(); obj["source"]["resistance_ohm"] = 0
        with self.assertRaises(ContractError): normalize_experiment(obj)
        obj = experiment(); obj["conditions"][0]["temperature_c"] = -273.16
        with self.assertRaises(ContractError): normalize_experiment(obj)
        obj = experiment(); obj["id"] = "../bad"
        with self.assertRaises(ContractError): normalize_experiment(obj)

    def test_ids_are_unique_and_safe(self) -> None:
        obj = experiment(); obj["conditions"].append(copy.deepcopy(obj["conditions"][0]))
        with self.assertRaisesRegex(ContractError, "duplicate condition"):
            normalize_experiment(obj)

    def test_optional_limits_and_static_isc_rule(self) -> None:
        obj = experiment()
        obj["limits"].update({"isc_a": {"absolute": 0.001, "relative": 0.02}, "terminal_min_v": -2, "terminal_max_v": 2,
                              "settling_band_v": 0.01, "settling_limit_s": 1.5})
        normalized = normalize_experiment(obj)
        self.assertEqual(normalized["limits"]["terminal_min_v"], -2.0)
        obj["source"]["capacitance_f"] = 1e-6
        with self.assertRaisesRegex(ContractError, "requires zero"):
            normalize_experiment(obj)
        obj = experiment(); obj["limits"]["settling_band_v"] = 0.1
        with self.assertRaisesRegex(ContractError, "supplied together"):
            normalize_experiment(obj)

    def test_rejects_impossible_sample_and_observation_timing(self) -> None:
        obj = experiment(); obj["conditions"][0]["settle_s"] = 0.05
        with self.assertRaisesRegex(ContractError, "first sample"):
            normalize_experiment(obj)
        obj = experiment(); obj["conditions"][0]["settle_s"] = 1.9
        with self.assertRaisesRegex(ContractError, "before the next"):
            normalize_experiment(obj)


class BuildScheduleTests(unittest.TestCase):
    def test_sample_times_command_ramps_and_last_full_horizon(self) -> None:
        exp = normalize_experiment(experiment())
        schedule = build_schedule(exp, exp["conditions"][0])
        self.assertEqual(schedule["points"], [
            {"index": 0, "command_v": -1.0, "step_at_s": 0.5,
             "sample_times_s": [0.9, 1.0], "observation_end_s": 2.5},
            {"index": 1, "command_v": 1.0, "step_at_s": 2.5,
             "sample_times_s": [2.9, 3.0], "observation_end_s": 4.5},
        ])
        self.assertEqual(schedule["pwl"], [(0.0, 0.0), (0.5, 0.0), (0.7, -1.0), (2.5, -1.0), (2.7, 1.0)])
        self.assertEqual(schedule["stop_s"], 4.5)

    def test_zero_precondition_starts_transition_at_zero_without_duplicate(self) -> None:
        obj = experiment(); obj["protocol"]["precondition_s"] = 0
        obj["conditions"][0]["settle_s"] = 0.1
        obj["protocol"]["sample_offsets_s"] = [0.1]
        obj["conditions"][0]["max_timestep_s"] = 0.2
        exp = normalize_experiment(obj)
        schedule = build_schedule(exp, exp["conditions"][0])
        self.assertEqual(schedule["pwl"][0], (0.0, 0.0))
        self.assertEqual(schedule["pwl"][1], (0.2, -1.0))
        self.assertEqual(schedule["points"][0]["sample_times_s"], [0.2])

    def test_max_timestep_must_resolve_sampling_spacing(self) -> None:
        obj = experiment(); obj["conditions"][0]["max_timestep_s"] = 0.11
        exp = normalize_experiment(obj)
        with self.assertRaisesRegex(ContractError, "shortest transition/sample spacing"):
            build_schedule(exp, exp["conditions"][0])

    def test_rejects_unlisted_or_modified_condition(self) -> None:
        exp = normalize_experiment(experiment())
        with self.assertRaises(ContractError):
            build_schedule(exp, {**exp["conditions"][0], "id": "other"})
        altered = dict(exp["conditions"][0], supply_v=5.0)
        with self.assertRaisesRegex(ContractError, "differs"):
            build_schedule(exp, altered)


if __name__ == "__main__":
    unittest.main()
