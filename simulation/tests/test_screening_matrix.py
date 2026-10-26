"""Unit tests for the standard 12-case screening matrix and cross-circuit comparison reporting.

Rule 3 & 5 Compliance:
- Verifies exact composition of authoritative 12-condition screening matrix.
- Verifies schema compliance of all generated experiments under contracts.py.
- Verifies acceptance limit assignments from limits.py.
- Verifies structured JSON comparison and GitHub-flavored markdown report formatting.
- Verifies CLI argument parsing and error handling.
"""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from simulation.pvtracer_sim.screening.cli import add_parser, execute
from simulation.pvtracer_sim.screening.contracts import ContractError, normalize_experiment
from simulation.pvtracer_sim.screening.limits import CHANNELS, build_experiment_limits
from simulation.pvtracer_sim.screening.matrix import (
    _render_markdown_report,
    _stated_cell_parameters,
    build_screening_matrix,
    run_screening_matrix,
)


class ScreeningMatrixCompositionTests(unittest.TestCase):
    """Test composition, structure, and profile specialization of the 12-case matrix."""

    def test_matrix_contains_exactly_twelve_items(self) -> None:
        """Matrix must contain exactly 12 items for both perovskite and tandem profiles."""
        for profile in ("perovskite", "tandem"):
            items = build_screening_matrix(profile)
            self.assertEqual(len(items), 12, f"Matrix for {profile} must have 12 items")
            item_numbers = [it["matrix_item"] for it in items]
            self.assertEqual(item_numbers, list(range(1, 13)), f"Item numbers must be 1..12 in {profile}")

    def test_unsupported_profile_raises_value_error(self) -> None:
        """Unsupported profiles must be rejected."""
        with self.assertRaises(ValueError):
            build_screening_matrix("unsupported_channel")

    def test_item_01_mpp_hold_structure(self) -> None:
        """Item 1: 4 illumination levels (100%, 50%, 10%, 1%) with single-diode sources."""
        for profile in ("perovskite", "tandem"):
            items = build_screening_matrix(profile)
            item1 = items[0]
            self.assertEqual(item1["matrix_item"], 1)
            self.assertFalse(item1["informational"])
            self.assertEqual(len(item1["experiments"]), 4)
            expected_suffixes = ["100pct", "50pct", "10pct", "01pct"]
            for exp, suffix in zip(item1["experiments"], expected_suffixes):
                self.assertIn(suffix, exp["id"])
                self.assertEqual(exp["source"]["kind"], "single_diode")
                self.assertGreater(exp["source"]["iph_a"], 0.0)
                # Ensure protocol holds at analytic Vmpp
                cmd = exp["protocol"]["commands_v"][0]
                self.assertGreater(cmd, 0.0)

    def test_item_02_reg01_informational(self) -> None:
        """Item 2: REG-01 hold (+100 mV) must be marked informational."""
        for profile in ("perovskite", "tandem"):
            items = build_screening_matrix(profile)
            item2 = items[1]
            self.assertEqual(item2["matrix_item"], 2)
            self.assertTrue(item2["informational"])
            self.assertEqual(len(item2["experiments"]), 1)
            exp = item2["experiments"][0]
            self.assertEqual(exp["protocol"]["commands_v"], [0.100])

    def test_item_03_sweep_endpoint_limits(self) -> None:
        """Item 3: 0 V sweep endpoint scored strictly against [0, +3 mV]."""
        for profile in ("perovskite", "tandem"):
            items = build_screening_matrix(profile)
            item3 = items[2]
            self.assertEqual(item3["matrix_item"], 3)
            self.assertFalse(item3["informational"])
            exp = item3["experiments"][0]
            self.assertEqual(exp["protocol"]["commands_v"][-1], 0.0)
            self.assertEqual(exp["limits"]["terminal_min_v"], 0.0)
            self.assertEqual(exp["limits"]["terminal_max_v"], 0.003)

    def test_item_04_fast_curve_timing(self) -> None:
        """Item 4: 60-point fast curve in 100 ms with ACQ-02 sampling offsets."""
        for profile in ("perovskite", "tandem"):
            items = build_screening_matrix(profile)
            item4 = items[3]
            self.assertEqual(item4["matrix_item"], 4)
            exp = item4["experiments"][0]
            self.assertEqual(len(exp["protocol"]["commands_v"]), 60)
            self.assertAlmostEqual(exp["protocol"]["point_period_s"] * 60, 0.100, places=6)
            self.assertEqual(exp["protocol"]["sample_offsets_s"], [0.0, 0.0001, 0.0002, 0.0003])
            # Condition settle is 1.2 ms, so samples are at 1.2, 1.3, 1.4, 1.5 ms
            self.assertEqual(exp["conditions"][0]["settle_s"], 0.0012)

    def test_item_05_adjacent_step_dyn02(self) -> None:
        """Item 5: Adjacent step response scored against 1 ms DYN-02 settling."""
        items_p = build_screening_matrix("perovskite")
        exp_p = items_p[4]["experiments"][0]
        step_p = round(exp_p["protocol"]["commands_v"][0] - exp_p["protocol"]["commands_v"][1], 3)
        self.assertAlmostEqual(step_p, 0.021, places=3)
        self.assertEqual(exp_p["limits"]["settling_limit_s"], 0.001)

        items_t = build_screening_matrix("tandem")
        exp_t = items_t[4]["experiments"][0]
        step_t = round(exp_t["protocol"]["commands_v"][0] - exp_t["protocol"]["commands_v"][1], 3)
        self.assertAlmostEqual(step_t, 0.088, places=3)
        self.assertEqual(exp_t["limits"]["settling_limit_s"], 0.001)

    def test_item_06_large_positioning_budget(self) -> None:
        """Item 6: Large positioning step scored against ACQ-05 10 ms budget."""
        for profile in ("perovskite", "tandem"):
            items = build_screening_matrix(profile)
            item6 = items[5]
            self.assertEqual(item6["matrix_item"], 6)
            exp = item6["experiments"][0]
            self.assertEqual(exp["limits"]["settling_limit_s"], 0.010)
            self.assertGreater(exp["protocol"]["point_period_s"], 0.010)

    def test_item_07_capacitance_sweep(self) -> None:
        """Item 7: Capacitance sweep across 0, 10 nF, 100 nF, 1 µF, and 10 µF (informational)."""
        for profile in ("perovskite", "tandem"):
            items = build_screening_matrix(profile)
            item7 = items[6]
            self.assertEqual(item7["matrix_item"], 7)
            self.assertEqual(len(item7["experiments"]), 5)
            caps = [exp["source"]["capacitance_f"] for exp in item7["experiments"]]
            self.assertEqual(caps, [0.0, 10.0e-9, 100.0e-9, 1.0e-6, 10.0e-6])
            # 10 µF experiment description indicates informational
            self.assertIn("informational", item7["experiments"][-1]["description"])

    def test_item_08_supply_envelope(self) -> None:
        """Item 8: Supply voltage envelope (3.135 V, 3.3 V, 3.465 V) per ENV-02."""
        for profile in ("perovskite", "tandem"):
            items = build_screening_matrix(profile)
            item8 = items[7]
            self.assertEqual(item8["matrix_item"], 8)
            exp = item8["experiments"][0]
            supplies = [c["supply_v"] for c in exp["conditions"]]
            self.assertEqual(supplies, [3.135, 3.300, 3.465])

    def test_item_09_temperature_envelope(self) -> None:
        """Item 9: Temperature envelope (-15 °C, +25 °C, +65 °C) per ENV-03."""
        for profile in ("perovskite", "tandem"):
            items = build_screening_matrix(profile)
            item9 = items[8]
            self.assertEqual(item9["matrix_item"], 9)
            exp = item9["experiments"][0]
            temps = [c["temperature_c"] for c in exp["conditions"]]
            self.assertEqual(temps, [-15.0, 25.0, 65.0])

    def test_item_10_harness_resistance(self) -> None:
        """Item 10: Harness resistance (0 Ω, 0.6 Ω, 1.2 Ω loop) per ENV-04."""
        for profile in ("perovskite", "tandem"):
            items = build_screening_matrix(profile)
            item10 = items[9]
            self.assertEqual(item10["matrix_item"], 10)
            exp = item10["experiments"][0]
            self.assertEqual(len(exp["conditions"]), 3)
            # Verify R_FORCE_LEAD parameters
            r_forces = [c["parameters"]["R_FORCE_LEAD"] for c in exp["conditions"]]
            self.assertEqual(r_forces, [0.0, 0.3, 0.6])

    def test_item_11_component_tolerances(self) -> None:
        """Item 11: One-at-a-time component tolerance sweeps."""
        for profile in ("perovskite", "tandem"):
            items = build_screening_matrix(profile)
            item11 = items[10]
            self.assertEqual(item11["matrix_item"], 11)
            exp = item11["experiments"][0]
            # 6 components * 2 perturbations = 12 conditions
            self.assertEqual(len(exp["conditions"]), 12)
            c_ids = [c["id"] for c in exp["conditions"]]
            for part in ("rfb", "rdiff", "rshunt", "cint", "rint", "cdiff"):
                self.assertIn(f"{part}_plus", " ".join(c_ids))
                self.assertIn(f"{part}_minus", " ".join(c_ids))

    def test_item_12_sim06_worst_case(self) -> None:
        """Item 12: SIM-06 worst-case stress condition with tightened 1 µs timestep."""
        for profile in ("perovskite", "tandem"):
            items = build_screening_matrix(profile)
            item12 = items[11]
            self.assertEqual(item12["matrix_item"], 12)
            exp = item12["experiments"][0]
            cond = exp["conditions"][0]
            self.assertEqual(cond["temperature_c"], 65.0)
            self.assertEqual(cond["supply_v"], 3.135)
            self.assertEqual(cond["parameters"]["R_FORCE_LEAD"], 0.6)
            self.assertEqual(cond["max_timestep_s"], 1.0e-6)
            self.assertEqual(exp["source"]["capacitance_f"], 100.0e-9)


class ScreeningMatrixSchemaComplianceTests(unittest.TestCase):
    """Test that all 12 matrix items strictly conform to the screening contract schema."""

    def test_all_matrix_experiments_normalize_perovskite(self) -> None:
        """All perovskite experiments must pass normalize_experiment without ContractError."""
        items = build_screening_matrix("perovskite")
        for item in items:
            for exp in item["experiments"]:
                norm = normalize_experiment(exp)
                self.assertIsInstance(norm, dict)
                self.assertEqual(norm["schema_version"], 1)

    def test_all_matrix_experiments_normalize_tandem(self) -> None:
        """All tandem experiments must pass normalize_experiment without ContractError."""
        items = build_screening_matrix("tandem")
        for item in items:
            for exp in item["experiments"]:
                norm = normalize_experiment(exp)
                self.assertIsInstance(norm, dict)
                self.assertEqual(norm["schema_version"], 1)

    def test_condition_ids_unique_within_experiments(self) -> None:
        """Every condition within an experiment must have a unique ID."""
        for profile in ("perovskite", "tandem"):
            items = build_screening_matrix(profile)
            for item in items:
                for exp in item["experiments"]:
                    cids = [c["id"] for c in exp["conditions"]]
                    self.assertEqual(len(cids), len(set(cids)), f"Duplicate condition ID in {exp['id']}")

    def test_timing_contract_constraints_satisfied(self) -> None:
        """All protocol and condition timing constraints must be satisfied."""
        for profile in ("perovskite", "tandem"):
            items = build_screening_matrix(profile)
            for item in items:
                for exp in item["experiments"]:
                    period = exp["protocol"]["point_period_s"]
                    trans = exp["protocol"]["transition_s"]
                    offsets = exp["protocol"]["sample_offsets_s"]
                    self.assertLess(trans, period)
                    for cond in exp["conditions"]:
                        settle = cond["settle_s"]
                        # First sample at or after transition
                        self.assertGreaterEqual(settle + offsets[0], trans)
                        # Last sample strictly before next point
                        self.assertLess(settle + offsets[-1], period)
                    if "settling_limit_s" in exp["limits"]:
                        self.assertLess(exp["limits"]["settling_limit_s"], period)


class ScreeningMatrixReportFormattingTests(unittest.TestCase):
    """Test structured comparison JSON and Markdown report generation with equal prominence per Rule 3."""

    def setUp(self) -> None:
        self.sample_data = {
            "schema_version": 1,
            "profile": "perovskite",
            "timestamp": "20261025T200000Z",
            "overall_status": "PASS",
            "baseline": {
                "channel_circuit": "circuits/channel.cir",
                "overall_status": "PASS",
                "stats": {"PASS": 10, "FAIL": 1, "INVALID": 1},
            },
            "candidate": {
                "channel_circuit": "circuits/candidate.cir",
                "overall_status": "PASS",
                "stats": {"PASS": 12, "FAIL": 0, "INVALID": 0},
            },
            "comparison_rows": [
                {
                    "matrix_item": 1,
                    "item_title": "MPP Hold",
                    "item_description": "MPP hold test",
                    "experiment_id": "matrix_01_mpp_hold_100pct",
                    "condition_id": "light_100pct",
                    "informational": False,
                    "baseline": {
                        "status": "PASS",
                        "min_margin": 0.005,
                        "voltage_margin": 0.005,
                        "current_margin": 0.001,
                        "command_margin": None,
                        "settling_time_s": None,
                        "reasons": [],
                    },
                    "candidate": {
                        "status": "PASS",
                        "min_margin": 0.008,
                        "voltage_margin": 0.008,
                        "current_margin": 0.002,
                        "command_margin": None,
                        "settling_time_s": None,
                        "reasons": [],
                    },
                    "verdict": "UNCHANGED",
                    "delta_margin": 0.003,
                },
                {
                    "matrix_item": 2,
                    "item_title": "REG-01 Hold",
                    "item_description": "REG-01 hold test",
                    "experiment_id": "matrix_02_reg01_hold",
                    "condition_id": "nominal",
                    "informational": True,
                    "baseline": {
                        "status": "FAIL",
                        "min_margin": -0.002,
                        "voltage_margin": -0.002,
                        "current_margin": 0.001,
                        "command_margin": None,
                        "settling_time_s": None,
                        "reasons": ["voltage readout error exceeded allowance"],
                    },
                    "candidate": {
                        "status": "PASS",
                        "min_margin": 0.001,
                        "voltage_margin": 0.001,
                        "current_margin": 0.002,
                        "command_margin": None,
                        "settling_time_s": None,
                        "reasons": [],
                    },
                    "verdict": "IMPROVED",
                    "delta_margin": 0.003,
                },
                {
                    "matrix_item": 3,
                    "item_title": "Sweep Endpoint",
                    "item_description": "Sweep endpoint test",
                    "experiment_id": "matrix_03_sweep_endpoint",
                    "condition_id": "endpoint",
                    "informational": False,
                    "baseline": {
                        "status": "INVALID",
                        "min_margin": None,
                        "voltage_margin": None,
                        "current_margin": None,
                        "command_margin": None,
                        "settling_time_s": None,
                        "reasons": ["simulation timestep non-convergence"],
                    },
                    "candidate": {
                        "status": "PASS",
                        "min_margin": 0.002,
                        "voltage_margin": 0.002,
                        "current_margin": 0.001,
                        "command_margin": None,
                        "settling_time_s": None,
                        "reasons": [],
                    },
                    "verdict": "IMPROVED",
                    "delta_margin": None,
                },
            ],
        }

    def test_markdown_report_rendering_dual_circuit(self) -> None:
        """Dual-circuit markdown report renders comparison headers, verdict, and equal prominence badges."""
        md = _render_markdown_report(self.sample_data)
        self.assertIn("# Standard Screening Matrix Report — Perovskite Channel", md)
        self.assertIn("Baseline Circuit:", md)
        self.assertIn("Candidate Circuit:", md)
        # Check summary table has PASS, FAIL, INVALID columns
        self.assertIn("| Configuration | Total Conditions | PASS | FAIL | INVALID | Overall |", md)
        # Check matrix comparison table headers
        self.assertIn("| Item | Matrix Case | Condition | Baseline | Candidate | Baseline Margin | Candidate Margin | Delta | Verdict |", md)
        # Check badges for PASS, FAIL, INVALID
        self.assertIn("**PASS**", md)
        self.assertIn("**FAIL**", md)
        self.assertIn("**INVALID**", md)
        self.assertIn("**IMPROVED**", md)
        # Check reasons section
        self.assertIn("voltage readout error exceeded allowance", md)
        self.assertIn("simulation timestep non-convergence", md)

    def test_markdown_report_rendering_single_circuit(self) -> None:
        """Single-circuit report (baseline only) renders properly without candidate columns."""
        single_data = copy.deepcopy(self.sample_data)
        single_data["candidate"] = None
        for r in single_data["comparison_rows"]:
            r["candidate"] = None
            r["verdict"] = "BASELINE_ONLY"
            r["delta_margin"] = None

        md = _render_markdown_report(single_data)
        self.assertIn("# Standard Screening Matrix Report — Perovskite Channel", md)
        self.assertNotIn("Candidate Circuit:", md)
        self.assertIn("| Item | Matrix Case | Condition | Status | Min Margin | Voltage Margin | Current Margin | Notes |", md)


class ScreeningMatrixCliTests(unittest.TestCase):
    """Test CLI argument parsing and dispatch for 'screen matrix' subcommand."""

    def test_cli_parser_defaults(self) -> None:
        """Verify default argument parsing for 'screen matrix'."""
        parser = argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="command")
        add_parser(sub)

        args = parser.parse_args(["screen", "matrix"])
        self.assertEqual(args.command, "screen")
        self.assertEqual(args.screen_command, "matrix")
        self.assertEqual(args.profile, "perovskite")
        self.assertIsNone(args.candidate)
        self.assertIsNone(args.output)
        self.assertIsNone(args.items)
        self.assertEqual(args.jobs, 1)
        self.assertFalse(args.json)

    def test_cli_parser_overrides(self) -> None:
        """Verify explicit argument overrides for 'screen matrix'."""
        parser = argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="command")
        add_parser(sub)

        args = parser.parse_args([
            "screen", "matrix",
            "--profile", "tandem",
            "--candidate", "circuits/candidate.cir",
            "--output", "/tmp/matrix_out",
            "--items", "1,3,5",
            "--jobs", "4",
            "--timeout", "30.0",
            "--json",
        ])
        self.assertEqual(args.profile, "tandem")
        self.assertEqual(args.candidate, "circuits/candidate.cir")
        self.assertEqual(args.output, Path("/tmp/matrix_out"))
        self.assertEqual(args.items, "1,3,5")
        self.assertEqual(args.jobs, 4)
        self.assertEqual(args.timeout, 30.0)
        self.assertTrue(args.json)

    @patch("simulation.pvtracer_sim.screening.matrix.run_screening_matrix")
    def test_cli_execute_matrix_dispatch(self, mock_run: MagicMock) -> None:
        """Verify CLI execution correctly dispatches to run_screening_matrix."""
        mock_run.return_value = {
            "overall_status": "PASS",
            "baseline_status": "PASS",
            "candidate_status": None,
            "md_path": "/tmp/out/matrix_comparison.md",
            "json_path": "/tmp/out/matrix_comparison.json",
            "comparison_json": {"status": "PASS"},
            "comparison_md": "# Report",
        }

        parser = argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="command")
        add_parser(sub)

        args = parser.parse_args(["screen", "matrix", "--items", "1,2"])
        code = execute(args)
        self.assertEqual(code, 0)
        mock_run.assert_called_once_with(
            profile="perovskite",
            candidate_circuit=None,
            output_dir=None,
            executable=None,
            timeout_s=None,
            jobs=1,
            selected_items=[1, 2],
        )

    def test_cli_execute_invalid_items_syntax(self) -> None:
        """Invalid non-integer --items must raise error and exit with code 2."""
        parser = argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="command")
        add_parser(sub)

        args = parser.parse_args(["screen", "matrix", "--items", "1,foo,3"])
        code = execute(args)
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
