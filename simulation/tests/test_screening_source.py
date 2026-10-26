"""Unit and integration tests for physically shaped cell sources and SIM-03 validation."""
from __future__ import annotations

import copy
import math
from pathlib import Path
import tempfile
import unittest

from simulation.pvtracer_sim.screening.adapters import (
    compute_source_mpp,
    get_adapter,
    norton_mpp,
    render_deck,
    single_diode_current_a,
    single_diode_di_dv,
    single_diode_isc_a,
    single_diode_mpp,
    single_diode_voc_v,
    validate_cell_sim03,
)
from simulation.pvtracer_sim.screening.contracts import ContractError, normalize_experiment
from simulation.pvtracer_sim.screening.engine import run_experiment
from simulation.pvtracer_sim.screening.protocol import build_schedule
from simulation.pvtracer_sim.screening.source import (
    K_BOLTZMANN,
    Q_ELEM,
    T_NOMINAL_C,
    T_NOMINAL_K,
    derive_is_a,
    thermal_voltage_v,
)

SIMULATION_ROOT = Path(__file__).resolve().parents[1]


def _base_experiment(source: dict | None = None) -> dict:
    return {
        "schema_version": 1,
        "id": "cell_source_test",
        "adapter": "ideal",
        "source": source or {"isc_a": 0.003, "resistance_ohm": 400.0},
        "protocol": {
            "initial_voltage_v": 0.0,
            "commands_v": [0.0, 0.5, 1.0],
            "point_period_s": 0.01,
            "transition_s": 0.001,
            "sample_offsets_s": [0.005],
            "precondition_s": 0.001,
        },
        "conditions": [{
            "id": "nominal",
            "temperature_c": 25.0,
            "supply_v": 3.3,
            "settle_s": 0.001,
            "max_timestep_s": 0.0001,
            "seed": 0,
            "parameters": {},
        }],
        "limits": {
            "voltage_readout_v": {"absolute": 0.01, "relative": 0.001},
            "current_readout_a": {"absolute": 0.0001, "relative": 0.001},
            "command_v": {"absolute": 0.02, "relative": 0.0},
        },
    }


class ContractsSourceTests(unittest.TestCase):
    """Test schema contract normalization and validation for Norton and single-diode sources."""

    def test_default_norton_normalization(self) -> None:
        raw = _base_experiment({"isc_a": 0.003, "resistance_ohm": 400.0})
        normalized = normalize_experiment(raw)
        src = normalized["source"]
        self.assertEqual(src["kind"], "norton")
        self.assertEqual(src["isc_a"], 0.003)
        self.assertEqual(src["resistance_ohm"], 400.0)
        self.assertEqual(src["capacitance_f"], 0.0)
        # Idempotence
        self.assertEqual(normalize_experiment(normalized), normalized)

    def test_single_diode_with_is_and_n(self) -> None:
        raw = _base_experiment({
            "kind": "single_diode",
            "iph_a": 0.003,
            "is_a": 1e-14,
            "n": 1.757,
            "rs_ohm": 0.5,
            "rsh_ohm": 100000.0,
            "capacitance_f": 1e-6,
        })
        normalized = normalize_experiment(raw)
        src = normalized["source"]
        self.assertEqual(src["kind"], "single_diode")
        self.assertEqual(src["iph_a"], 0.003)
        self.assertEqual(src["is_a"], 1e-14)
        self.assertEqual(src["n"], 1.757)
        self.assertEqual(src["rs_ohm"], 0.5)
        self.assertEqual(src["rsh_ohm"], 100000.0)
        self.assertEqual(src["capacitance_f"], 1e-6)
        # Derived Voc and Isc must be populated and physical
        self.assertAlmostEqual(src["voc_v"], 1.2008, places=3)
        self.assertAlmostEqual(src["isc_a"], 0.003, places=5)
        # Idempotence
        self.assertEqual(normalize_experiment(normalized), normalized)

    def test_single_diode_with_voc_and_diode_alias(self) -> None:
        raw = _base_experiment({
            "kind": "diode",  # alias for single_diode
            "iph_a": 0.003,
            "voc_v": 1.20,
            "n": 1.757,
            "rsh_ohm": 100000.0,
        })
        normalized = normalize_experiment(raw)
        src = normalized["source"]
        self.assertEqual(src["kind"], "single_diode")
        self.assertEqual(src["iph_a"], 0.003)
        self.assertEqual(src["voc_v"], 1.20)
        self.assertEqual(src["rs_ohm"], 0.0)  # default
        self.assertEqual(src["capacitance_f"], 0.0)  # default
        # Derived Is must be positive and close to 1e-14
        self.assertGreater(src["is_a"], 0.0)
        self.assertAlmostEqual(src["is_a"], 1e-14, delta=2e-15)
        # Idempotence
        self.assertEqual(normalize_experiment(normalized), normalized)

    def test_single_diode_voc_default_ideality(self) -> None:
        raw = _base_experiment({
            "kind": "single_diode",
            "iph_a": 0.010,
            "voc_v": 0.60,
            "rsh_ohm": 50000.0,
        })
        normalized = normalize_experiment(raw)
        src = normalized["source"]
        self.assertEqual(src["n"], 1.0)
        self.assertGreater(src["is_a"], 0.0)

    def test_reject_unsupported_kind(self) -> None:
        raw = _base_experiment({"kind": "two_diode", "isc_a": 0.003, "resistance_ohm": 400.0})
        with self.assertRaises(ContractError) as ctx:
            normalize_experiment(raw)
        self.assertIn("unsupported source.kind", str(ctx.exception))

    def test_reject_missing_single_diode_parameters(self) -> None:
        # Missing both is_a and voc_v
        raw = _base_experiment({"kind": "single_diode", "iph_a": 0.003, "rsh_ohm": 1e5})
        with self.assertRaises(ContractError):
            normalize_experiment(raw)

        # is_a without n
        raw = _base_experiment({"kind": "single_diode", "iph_a": 0.003, "rsh_ohm": 1e5, "is_a": 1e-14})
        with self.assertRaises(ContractError):
            normalize_experiment(raw)

        # Missing rsh_ohm
        raw = _base_experiment({"kind": "single_diode", "iph_a": 0.003, "voc_v": 1.2})
        with self.assertRaises(ContractError):
            normalize_experiment(raw)

    def test_reject_unphysical_single_diode_parameters(self) -> None:
        # Iph <= Voc / Rsh (photocurrent cannot sustain open-circuit voltage through shunt)
        raw = _base_experiment({"kind": "single_diode", "iph_a": 1e-6, "voc_v": 1.20, "rsh_ohm": 100.0})
        with self.assertRaises(ContractError) as ctx:
            normalize_experiment(raw)
        self.assertIn("unphysical", str(ctx.exception))

        # Negative rs_ohm
        raw = _base_experiment({"kind": "single_diode", "iph_a": 0.003, "voc_v": 1.20, "rsh_ohm": 1e5, "rs_ohm": -1.0})
        with self.assertRaises(ContractError):
            normalize_experiment(raw)

        # Negative capacitance
        raw = _base_experiment({"kind": "single_diode", "iph_a": 0.003, "voc_v": 1.20, "rsh_ohm": 1e5, "capacitance_f": -1e-6})
        with self.assertRaises(ContractError):
            normalize_experiment(raw)

        # Non-finite values
        raw = _base_experiment({"kind": "single_diode", "iph_a": float("inf"), "voc_v": 1.20, "rsh_ohm": 1e5})
        with self.assertRaises(ContractError):
            normalize_experiment(raw)


class SourcePhysicsAndSIM03Tests(unittest.TestCase):
    """Test physical equations, analytic solvers, MPP, and SIM-03 compliance."""

    def setUp(self) -> None:
        self.perovskite = {
            "kind": "single_diode",
            "iph_a": 3.0e-3,
            "is_a": 1.0e-14,
            "n": 1.757,
            "rs_ohm": 0.5,
            "rsh_ohm": 100000.0,
            "capacitance_f": 1.0e-6,
        }
        self.silicon = {
            "kind": "single_diode",
            "iph_a": 8.5e-3,
            "is_a": 1.0e-11,
            "n": 3.575,
            "rs_ohm": 0.5,
            "rsh_ohm": 100000.0,
            "capacitance_f": 100.0e-9,
        }
        self.tandem = {
            "kind": "single_diode",
            "iph_a": 17.0e-3,
            "is_a": 1.0e-11,
            "n": 9.466,
            "rs_ohm": 0.5,
            "rsh_ohm": 200000.0,
            "capacitance_f": 100.0e-9,
        }

    def test_thermal_voltage(self) -> None:
        vt_27 = thermal_voltage_v(27.0)
        self.assertAlmostEqual(vt_27, 0.02586493, places=6)
        vt_25 = thermal_voltage_v(25.0)
        self.assertAlmostEqual(vt_25, 0.02569250, places=6)
        with self.assertRaises(ValueError):
            thermal_voltage_v(-300.0)

    def test_derive_is_a(self) -> None:
        is_perov = derive_is_a(3e-3, 1.200786, 1e5, 1.757)
        self.assertAlmostEqual(is_perov, 1.0e-14, delta=1e-16)

        # Unphysical: iph <= voc / rsh
        with self.assertRaises(ValueError):
            derive_is_a(1e-4, 2.0, 1e3, 1.0)

    def test_calibrated_cells_match_specification(self) -> None:
        # Perovskite: Voc ~ 1.20 V, Isc ~ 3.00 mA
        voc_p = single_diode_voc_v(self.perovskite)
        isc_p = single_diode_isc_a(self.perovskite)
        self.assertAlmostEqual(voc_p, 1.2008, places=3)
        self.assertAlmostEqual(isc_p * 1000, 3.0, places=4)

        # Silicon: Voc ~ 1.90 V, Isc ~ 8.50 mA
        voc_s = single_diode_voc_v(self.silicon)
        isc_s = single_diode_isc_a(self.silicon)
        self.assertAlmostEqual(voc_s, 1.9010, places=3)
        self.assertAlmostEqual(isc_s * 1000, 8.5, places=4)

        # Tandem: Voc ~ 5.20 V, Isc ~ 17.00 mA
        voc_t = single_diode_voc_v(self.tandem)
        isc_t = single_diode_isc_a(self.tandem)
        self.assertAlmostEqual(voc_t, 5.2034, places=3)
        self.assertAlmostEqual(isc_t * 1000, 17.0, places=4)

    def test_zero_series_resistance(self) -> None:
        cell_rs0 = dict(self.perovskite, rs_ohm=0.0)
        isc = single_diode_isc_a(cell_rs0)
        # When Rs = 0, terminal Isc at V=0 is exactly Iph
        self.assertEqual(isc, cell_rs0["iph_a"])
        # Derivative at V=0: dI/dV = -(Is/(n*Vt) + 1/Rsh)
        vt = thermal_voltage_v(27.0)
        expected_di = -(cell_rs0["is_a"] / (cell_rs0["n"] * vt) + 1.0 / cell_rs0["rsh_ohm"])
        self.assertAlmostEqual(single_diode_di_dv(cell_rs0, 0.0), expected_di, places=8)

    def test_analytical_di_dv_matches_finite_difference(self) -> None:
        eps = 1e-6
        for v in [0.0, 0.3, 0.8, 1.054, 1.18]:
            i = single_diode_current_a(self.perovskite, v)
            di_ana = single_diode_di_dv(self.perovskite, v, i)
            i_step = single_diode_current_a(self.perovskite, v + eps)
            di_num = (i_step - i) / eps
            self.assertAlmostEqual(di_ana, di_num, delta=max(1e-7, abs(di_ana) * 1e-4))
            self.assertLess(di_ana, 0.0)

    def test_mpp_realistic_fraction(self) -> None:
        mpp = single_diode_mpp(self.perovskite)
        voc = single_diode_voc_v(self.perovskite)
        isc = single_diode_isc_a(self.perovskite)

        # In a solar cell, Vmpp sits at ~85-90% of Voc, unlike Norton's 50%
        v_fraction = mpp["vmpp_v"] / voc
        self.assertGreater(v_fraction, 0.80)
        self.assertLess(v_fraction, 0.95)

        # Impp sits at ~90-98% of Isc, unlike Norton's 50%
        i_fraction = mpp["impp_a"] / isc
        self.assertGreater(i_fraction, 0.90)
        self.assertLess(i_fraction, 0.99)

        # Fill factor sits at ~80-85%, far exceeding Norton's 25%
        self.assertGreater(mpp["fill_factor"], 0.75)
        self.assertLess(mpp["fill_factor"], 0.90)

        # Verification that dP/dV = I + V * dI/dV == 0 at Vmpp
        di_mpp = single_diode_di_dv(self.perovskite, mpp["vmpp_v"], mpp["impp_a"])
        dp_dv = mpp["impp_a"] + mpp["vmpp_v"] * di_mpp
        self.assertAlmostEqual(dp_dv, 0.0, delta=1e-8)

    def test_norton_mpp(self) -> None:
        norton = {"kind": "norton", "isc_a": 0.003, "resistance_ohm": 400.0}
        mpp = compute_source_mpp(norton)
        self.assertEqual(mpp["fill_factor"], 0.25)
        self.assertEqual(mpp["voc_v"], 1.20)
        self.assertEqual(mpp["vmpp_v"], 0.60)
        self.assertEqual(mpp["impp_a"], 0.0015)
        self.assertEqual(mpp["pmpp_w"], 0.60 * 0.0015)

    def test_validate_cell_sim03_passes_calibrated_cells(self) -> None:
        for name, cell in (("perovskite", self.perovskite), ("silicon", self.silicon), ("tandem", self.tandem)):
            with self.subTest(cell=name):
                report = validate_cell_sim03(cell)
                self.assertEqual(report["status"], "PASS")
                self.assertTrue(report["monotonic"])
                self.assertTrue(report["polarity_valid"])
                self.assertLess(report["kcl_max_residual_a"], 1e-12)
                self.assertGreater(report["fill_factor"], 0.70)
                self.assertEqual(report["reasons"], [])

    def test_validate_cell_sim03_passes_norton(self) -> None:
        report = validate_cell_sim03({"kind": "norton", "isc_a": 0.003, "resistance_ohm": 400.0})
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["kind"], "norton")
        self.assertEqual(report["fill_factor"], 0.25)

    def test_validate_cell_sim03_rejects_unphysical_cells(self) -> None:
        # Negative Rsh
        bad1 = dict(self.perovskite, rsh_ohm=-10.0)
        rep1 = validate_cell_sim03(bad1)
        self.assertEqual(rep1["status"], "INVALID")

        # Negative Is
        bad2 = dict(self.perovskite, is_a=-1e-12)
        rep2 = validate_cell_sim03(bad2)
        self.assertEqual(rep2["status"], "INVALID")

        # Negative Iph
        bad3 = dict(self.perovskite, iph_a=-0.003)
        rep3 = validate_cell_sim03(bad3)
        self.assertEqual(rep3["status"], "INVALID")

        # Unphysical Voc derivation where Iph <= Voc / Rsh
        bad4 = {"kind": "single_diode", "iph_a": 1e-6, "voc_v": 1.20, "rsh_ohm": 1000.0}
        rep4 = validate_cell_sim03(bad4)
        self.assertEqual(rep4["status"], "INVALID")


class AdaptersRenderDeckTests(unittest.TestCase):
    """Test deck generation, byte-identical Norton preservation, and single-diode rendering."""

    def test_norton_baseline_byte_identical(self) -> None:
        """Verify that default and explicit Norton sources render 100% byte-identical output to baseline."""
        raw_implicit = _base_experiment({"isc_a": 0.003, "resistance_ohm": 400.0})
        raw_explicit = _base_experiment({"kind": "norton", "isc_a": 0.003, "resistance_ohm": 400.0})
        exp_impl = normalize_experiment(raw_implicit)
        exp_expl = normalize_experiment(raw_explicit)

        cond = exp_impl["conditions"][0]
        sched = build_schedule(exp_impl, cond)

        deck_impl = render_deck(exp_impl, cond, sched, SIMULATION_ROOT)
        deck_expl = render_deck(exp_expl, cond, sched, SIMULATION_ROOT)

        self.assertEqual(deck_impl, deck_expl)
        self.assertIn("* Shared Norton cell: I(V)=I0-V/R; source and truth are common to every adapter.", deck_impl)
        self.assertIn("I_CELL cell_n cell_p DC 0.003\nR_CELL cell_p cell_n 400", deck_impl)

    def test_single_diode_deck_topology(self) -> None:
        raw = _base_experiment({
            "kind": "single_diode",
            "iph_a": 0.003,
            "is_a": 1e-14,
            "n": 1.757,
            "rs_ohm": 0.5,
            "rsh_ohm": 100000.0,
            "capacitance_f": 1e-6,
        })
        exp = normalize_experiment(raw)
        cond = exp["conditions"][0]
        sched = build_schedule(exp, cond)

        deck = render_deck(exp, cond, sched, SIMULATION_ROOT)

        # Single-diode header
        self.assertIn("* Shared single-diode cell: source and truth are common to every adapter.", deck)
        # Elements connected to cell_int
        self.assertIn("I_PH cell_n cell_int DC 0.003", deck)
        self.assertIn("R_SH cell_int cell_n 100000", deck)
        self.assertIn("D_CELL cell_int cell_n D_CELL_MODEL", deck)
        self.assertIn(".model D_CELL_MODEL D (IS=1e-14 N=1.757)", deck)
        # Series resistor between cell_p and cell_int
        self.assertIn("R_S cell_p cell_int 0.5", deck)
        # Capacitor
        self.assertIn("C_CELL cell_int cell_n 1e-06", deck)
        # Truth probe
        self.assertIn("V_TRUTH cell_p dut_plus DC 0", deck)

    def test_single_diode_deck_rs_zero(self) -> None:
        raw = _base_experiment({
            "kind": "single_diode",
            "iph_a": 0.003,
            "voc_v": 1.20,
            "rsh_ohm": 100000.0,
            "rs_ohm": 0.0,
            "capacitance_f": 0.0,
        })
        exp = normalize_experiment(raw)
        cond = exp["conditions"][0]
        sched = build_schedule(exp, cond)

        deck = render_deck(exp, cond, sched, SIMULATION_ROOT)

        # Direct connection to cell_p without R_S
        self.assertIn("I_PH cell_n cell_p DC 0.003", deck)
        self.assertIn("R_SH cell_p cell_n 100000", deck)
        self.assertIn("D_CELL cell_p cell_n D_CELL_MODEL", deck)
        self.assertNotIn("R_S cell_p", deck)
        self.assertNotIn("C_CELL", deck)


class EndToEndSingleDiodeScreeningTests(unittest.TestCase):
    """End-to-end execution of a screening experiment using a single-diode cell."""

    def test_single_diode_screening_run(self) -> None:
        raw = _base_experiment({
            "kind": "single_diode",
            "iph_a": 0.003,
            "is_a": 1e-14,
            "n": 1.757,
            "rs_ohm": 0.5,
            "rsh_ohm": 100000.0,
        })
        # Verify simulation runs and passes on ideal adapter
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_root = Path(tmp_dir)
            result = run_experiment(raw, simulation_root=SIMULATION_ROOT, output_root=out_root)
            self.assertEqual(result["status"], "PASS")
            cond = result["conditions"][0]
            self.assertEqual(cond["status"], "PASS")
            self.assertEqual(cond["simulation_result"]["status"], "PASS")
            samples = cond["screening_result"]["samples"]
            self.assertEqual(len(samples), 3)


if __name__ == "__main__":
    unittest.main()
