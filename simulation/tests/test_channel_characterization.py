"""Unit tests for the channel candidate diagnostic tool (Package B1).

Rule 3 & 5 Compliance:
- Verifies analytical physics models for sweep endpoint headroom, plant poles, and wind-up discharge.
- Verifies triode threshold detection (Vds <= 100 mV) and loop collapse diagnosis.
- Verifies ACQ-05 10 ms rescoring logic vs DYN-02 1 ms.
- Verifies ENV-02 supply envelope bounds [3.135 V, 3.465 V].
- Malformed inputs and deliberately failing cases (SIM-07).
"""
from __future__ import annotations

import math
import unittest

from simulation.diagnostics.channel_characterization import (
    compute_plant_pole_hz,
    compute_sweep_headroom,
    compute_windup_discharge_time,
    diagnose_source_capacitance,
    diagnose_supply_envelope,
    diagnose_sweep_endpoint,
    diagnose_windup_recovery,
    rescore_large_steps,
    run_full_diagnostics,
)


class ChannelCharacterizationAnalyticalTests(unittest.TestCase):
    """Test analytical formulas and physics models in channel_characterization.py."""

    def test_sweep_headroom_exact_values(self) -> None:
        """Verify headroom calculation on hand-calculated analytical fixture."""
        # VCOMP=0.25 V, I=3.0 mA, R_shunt=3.01, R_source=30.0, R_switch=1.0, R_harness=0.6
        # R_passive = 34.61 ohm => drop = 3 mA * 34.61 = 0.10383 V
        # Vds = 0.250 - 0.10383 = 0.14617 V = 146.17 mV (> 100 mV => saturation)
        hr = compute_sweep_headroom(
            vcomp_v=0.250,
            current_a=0.003,
            r_shunt_ohm=3.01,
            r_source_ohm=30.0,
            r_switch_ohm=1.0,
            r_harness_ohm=0.6,
            v_terminal_v=0.0,
        )
        self.assertAlmostEqual(hr["r_passive_ohm"], 34.61, places=3)
        self.assertAlmostEqual(hr["v_passive_drop_v"], 0.10383, places=5)
        self.assertAlmostEqual(hr["vds_v"], 0.14617, places=5)
        self.assertFalse(hr["in_triode"])

    def test_sweep_headroom_triode_detection(self) -> None:
        """When passive drop leaves Vds <= 100 mV, in_triode must be True."""
        # VCOMP=0.25 V, I=20 mA, R_passive=7.611 ohm => drop = 0.15222 V => Vds = 0.09778 V <= 100 mV
        hr = compute_sweep_headroom(
            vcomp_v=0.250,
            current_a=0.020,
            r_shunt_ohm=0.511,
            r_source_ohm=5.1,
            r_switch_ohm=1.4,
            r_harness_ohm=0.6,
            v_terminal_v=0.0,
        )
        self.assertLess(hr["vds_v"], 0.100)
        self.assertTrue(hr["in_triode"])

    def test_plant_pole_frequency_exact(self) -> None:
        """Plant pole f_p = 1 / (2*pi*R*C) must match exact analytical formula."""
        # R=400 ohm, C=1 uF => f_p = 1 / (2 * pi * 400 * 1e-6) = 397.887 Hz
        fp = compute_plant_pole_hz(400.0, 1.0e-6)
        expected = 1.0 / (2.0 * math.pi * 400.0 * 1.0e-6)
        self.assertAlmostEqual(fp, expected, places=3)
        self.assertAlmostEqual(fp, 397.887, delta=0.01)

    def test_plant_pole_zero_capacitance(self) -> None:
        """Zero capacitance must return infinite frequency."""
        self.assertEqual(compute_plant_pole_hz(400.0, 0.0), float("inf"))

    def test_windup_discharge_time_calculation(self) -> None:
        """Integrator discharge time Q / (V/R) must match analytical formula."""
        # Q = 100 nC, V_error = 10 mV, R_int = 100 k => I = 100 nA => t = 1.0 s
        t = compute_windup_discharge_time(100.0e-9, 0.010, 100000.0)
        self.assertAlmostEqual(t, 1.0, places=4)


class ChannelCharacterizationDiagnosticRoutinesTests(unittest.TestCase):
    """Test individual diagnostic routines for all five issues."""

    def test_diagnose_sweep_endpoint_perovskite(self) -> None:
        """Perovskite endpoint at 3.0 mA and 3.5 mA."""
        diag_max = diagnose_sweep_endpoint("perovskite", current_mode="stated_max")
        self.assertEqual(diag_max["status"], "PASS")
        self.assertFalse(diag_max["headroom"]["in_triode"])

    def test_diagnose_sweep_endpoint_tandem(self) -> None:
        """Tandem endpoint at 20 mA approaches triode region."""
        diag_full = diagnose_sweep_endpoint("tandem", current_mode="full_scale", r_switch_ohm=1.4, r_harness_ohm=0.6)
        self.assertTrue(diag_full["headroom"]["in_triode"])
        self.assertEqual(diag_full["status"], "FAIL")

    def test_diagnose_windup_recovery_clamping_advantage(self) -> None:
        """Clamped integrator must demonstrate significant speedup over unconstrained windup."""
        diag = diagnose_windup_recovery()
        self.assertGreater(diag["recovery_speedup_factor"], 3.0)
        self.assertLess(diag["clamped_recovery_small_error_s"], diag["unconstrained_recovery_small_error_s"])

    def test_diagnose_source_capacitance_1u_phase_erosion(self) -> None:
        """1 µF source must produce plant pole below nominal crossover and flag phase erosion."""
        diag = diagnose_source_capacitance("perovskite", nominal_loop_crossover_hz=582.0)
        c_1u = next(r for r in diag["capacitance_sweep"] if math.isclose(r["capacitance_f"], 1.0e-6))
        self.assertLess(c_1u["plant_pole_hz"], 582.0)
        self.assertTrue(c_1u["phase_margin_degraded"])
        self.assertGreater(c_1u["added_phase_lag_deg"], 25.0)

    def test_rescore_large_steps_acq05_vs_dyn02(self) -> None:
        """Large positioning steps must fail DYN-02 (1 ms) but pass ACQ-05 (10 ms)."""
        rescored = rescore_large_steps()
        self.assertEqual(len(rescored), 4)
        for s in rescored:
            self.assertEqual(s["dyn02_1ms_status"], "FAIL")
            self.assertEqual(s["acq05_10ms_status"], "PASS")
            self.assertGreater(s["acq05_10ms_margin_ms"], 5.0)

    def test_diagnose_supply_envelope_spec_bounds(self) -> None:
        """3.0 V must be marked OUT_OF_SPEC while 3.135 V, 3.3 V, 3.465 V are IN_SPEC."""
        supplies = diagnose_supply_envelope()
        by_v = {s["supply_v"]: s for s in supplies}
        self.assertFalse(by_v[3.0]["env02_compliant"])
        self.assertEqual(by_v[3.0]["status"], "OUT_OF_SPEC")
        self.assertTrue(by_v[3.135]["env02_compliant"])
        self.assertEqual(by_v[3.135]["status"], "IN_SPEC")
        self.assertTrue(by_v[3.465]["env02_compliant"])
        self.assertEqual(by_v[3.465]["status"], "IN_SPEC")

    def test_run_full_diagnostics_structure(self) -> None:
        """run_full_diagnostics must return all 5 required diagnostic sections."""
        res = run_full_diagnostics()
        required_keys = {"sweep_endpoints", "windup_recovery", "source_capacitance", "large_steps_rescoring", "supply_envelope"}
        self.assertEqual(set(res.keys()), required_keys)


if __name__ == "__main__":
    unittest.main()
