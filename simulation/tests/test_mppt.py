"""Comprehensive unit test suite for MPPT algorithms, behavioral cell models,
orbital illumination profiles, and simulation engine adhering to SIM-07.

Test Categories:
1. Analytical fixtures (SingleDiodeCell KCL, Voc, Isc, analytic MPP, dynamic conductance).
2. Orbital illumination profiles (steady, tumbling modes, eclipse penumbra ramps, shading).
3. MPPT algorithms (Classic P&O, Adaptive dual-rate P&O, Incremental Conductance).
4. Closed-loop dynamic simulation and metrics (eta_MPPT, T99%, T95%, steady-state ripple).
5. Malformed inputs and boundary robustness (negative values, NaNs, unphysical constraints).
6. Deliberate failure detection per SIM-07 (inverted algorithm, railed voltage, excessive ripple).
"""
from __future__ import annotations

import math
from pathlib import Path
import unittest

from simulation.pvtracer_sim.mppt import (
    AdaptivePandOMPPT,
    ClassicPandOMPPT,
    CompositeIllumination,
    EclipseIllumination,
    IlluminationProfile,
    IncrementalConductanceMPPT,
    MPPTAlgorithm,
    MPPTSensitivitySweeper,
    MPPTSimulator,
    PartialShadingIllumination,
    SimulationResults,
    SingleDiodeCell,
    SteadyIllumination,
    TumblingIllumination,
    derive_is_a,
    thermal_voltage_v,
)


class TestSingleDiodeCell(unittest.TestCase):
    """Test behavioral single-diode (1D2R) solar cell physics and analytic solvers."""

    def setUp(self) -> None:
        self.perov = SingleDiodeCell.perovskite()
        self.tandem = SingleDiodeCell.tandem()

    def test_thermal_voltage(self) -> None:
        """Verify thermal voltage Vt = k*T/q at 25 C matches physical constant ~25.69 mV."""
        vt = thermal_voltage_v(25.0)
        self.assertAlmostEqual(vt, 0.02569257, places=6)
        with self.assertRaises(ValueError):
            thermal_voltage_v(-300.0)
        with self.assertRaises(ValueError):
            thermal_voltage_v(float("nan"))

    def test_derive_is_a(self) -> None:
        """Verify diode saturation current derivation."""
        is_a = derive_is_a(3.0e-3, 1.10, 100_000.0, n=1.757, temperature_c=25.0)
        self.assertGreater(is_a, 0.0)
        self.assertLess(is_a, 1e-10)

        # Unphysical parameters: Iph <= Voc / Rsh
        with self.assertRaises(ValueError):
            derive_is_a(1.0e-6, 1.10, 1000.0)

    def test_perovskite_endpoints_and_mpp(self) -> None:
        """Verify Perovskite cell nominal endpoints and analytic MPP."""
        voc = self.perov.voc_at(1.0)
        isc = self.perov.isc_at(1.0)
        mpp = self.perov.mpp_at(1.0)

        self.assertAlmostEqual(voc, 1.10, places=2)
        self.assertAlmostEqual(isc, 3.0e-3, places=5)
        self.assertGreater(mpp["vmpp_v"], 0.85)
        self.assertLess(mpp["vmpp_v"], voc)
        self.assertGreater(mpp["impp_a"], 2.5e-3)
        self.assertLess(mpp["impp_a"], isc)
        self.assertGreater(mpp["pmpp_w"], 2.0e-3)
        self.assertGreater(mpp["fill_factor"], 0.75)
        self.assertLess(mpp["fill_factor"], 0.90)

    def test_tandem_endpoints_and_mpp(self) -> None:
        """Verify Tandem multi-junction cell endpoints and analytic MPP."""
        voc = self.tandem.voc_at(1.0)
        isc = self.tandem.isc_at(1.0)
        mpp = self.tandem.mpp_at(1.0)

        self.assertAlmostEqual(voc, 4.80, places=2)
        self.assertAlmostEqual(isc, 17.0e-3, places=5)
        self.assertGreater(mpp["vmpp_v"], 3.80)
        self.assertLess(mpp["vmpp_v"], voc)
        self.assertGreater(mpp["impp_a"], 14.0e-3)
        self.assertLess(mpp["impp_a"], isc)
        self.assertGreater(mpp["pmpp_w"], 50.0e-3)
        self.assertGreater(mpp["fill_factor"], 0.75)
        self.assertLess(mpp["fill_factor"], 0.90)

    def test_kcl_residual_across_iv_curve(self) -> None:
        """Analytical fixture: check KCL residual at internal node across the entire IV curve."""
        voc = self.perov.voc_at(1.0)
        voltages = [voc * i / 20.0 for i in range(21)]
        for v in voltages:
            i = self.perov.current_at(v, 1.0)
            vd = v + i * self.perov.rs_ohm
            i_diode = self.perov.is_a * (math.exp(vd / (self.perov.n * self.perov.vt)) - 1.0)
            i_shunt = vd / self.perov.rsh_ohm
            kcl_residual = abs(self.perov.iph_1sun_a - i_diode - i_shunt - i)
            self.assertLess(kcl_residual, 1e-10, f"KCL violated at V={v} V: residual={kcl_residual:g}")

    def test_mpp_dp_dv_condition(self) -> None:
        """Analytical fixture: verify dP/dV = I + V*(dI/dV) == 0 at analytic Vmpp."""
        mpp = self.perov.mpp_at(1.0)
        vmpp = mpp["vmpp_v"]
        impp = self.perov.current_at(vmpp, 1.0)
        di_dv = self.perov.di_dv_at(vmpp, 1.0, impp)
        dp_dv = impp + vmpp * di_dv
        self.assertAlmostEqual(dp_dv, 0.0, places=5, msg="dP/dV must vanish at analytic MPP")

    def test_irradiance_scaling(self) -> None:
        """Verify linear photocurrent scaling and logarithmic Voc shift with irradiance."""
        g_levels = [1.0, 0.5, 0.1]
        for g in g_levels:
            isc = self.perov.isc_at(g)
            self.assertAlmostEqual(isc, g * 3.0e-3, places=5)

        voc_1sun = self.perov.voc_at(1.0)
        voc_half = self.perov.voc_at(0.5)
        delta_voc_expected = self.perov.n * self.perov.vt * math.log(0.5)
        self.assertAlmostEqual(voc_half - voc_1sun, delta_voc_expected, places=2)

    def test_dark_condition(self) -> None:
        """Verify behavior in total darkness (irradiance = 0)."""
        voc_dark = self.perov.voc_at(0.0)
        isc_dark = self.perov.isc_at(0.0)
        mpp_dark = self.perov.mpp_at(0.0)
        self.assertEqual(voc_dark, 0.0)
        self.assertEqual(isc_dark, 0.0)
        self.assertEqual(mpp_dark["pmpp_w"], 0.0)

    def test_malformed_cell_parameters(self) -> None:
        """Check robust rejection of malformed cell parameters."""
        with self.assertRaises(ValueError):
            SingleDiodeCell("test", iph_1sun_a=-1.0, is_a=1e-12, n=1.5)
        with self.assertRaises(ValueError):
            SingleDiodeCell("test", iph_1sun_a=1e-3, is_a=-1e-12, n=1.5)
        with self.assertRaises(ValueError):
            SingleDiodeCell("test", iph_1sun_a=1e-3, is_a=1e-12, n=0.0)
        with self.assertRaises(ValueError):
            SingleDiodeCell("test", iph_1sun_a=1e-3, is_a=1e-12, n=1.5, rs_ohm=-1.0)
        with self.assertRaises(ValueError):
            SingleDiodeCell("test", iph_1sun_a=1e-3, is_a=1e-12, n=1.5, rsh_ohm=0.0)


class TestIlluminationProfiles(unittest.TestCase):
    """Test dynamic orbital solar illumination profiles."""

    def test_steady_profile(self) -> None:
        """Verify constant irradiance profile."""
        prof = SteadyIllumination(1.0)
        for t in [0.0, 5.0, 100.0]:
            self.assertEqual(prof.irradiance(t), 1.0)
        with self.assertRaises(ValueError):
            SteadyIllumination(-0.5)

    def test_tumbling_profile_modes(self) -> None:
        """Verify half-cosine, rectified-cosine, and sinusoidal tumbling modes."""
        freq = 0.1  # period = 10 s
        p_half = TumblingIllumination(frequency_hz=freq, mode="half_cosine")
        p_rect = TumblingIllumination(frequency_hz=freq, mode="rectified_cosine")
        p_sin = TumblingIllumination(frequency_hz=freq, mode="sinusoidal")

        # At t=0: angle = 0, cos(0) = 1.0
        self.assertAlmostEqual(p_half.irradiance(0.0), 1.0)
        self.assertAlmostEqual(p_rect.irradiance(0.0), 1.0)
        self.assertAlmostEqual(p_sin.irradiance(0.0), 1.0)

        # At t=2.5s (quarter period): angle = pi/2, cos = 0.0
        self.assertAlmostEqual(p_half.irradiance(2.5), 0.0)
        self.assertAlmostEqual(p_rect.irradiance(2.5), 0.0)
        self.assertAlmostEqual(p_sin.irradiance(2.5), 0.5)

        # At t=5.0s (half period): angle = pi, cos = -1.0
        self.assertAlmostEqual(p_half.irradiance(5.0), 0.0)   # clamped to 0
        self.assertAlmostEqual(p_rect.irradiance(5.0), 1.0)   # absolute value = 1.0
        self.assertAlmostEqual(p_sin.irradiance(5.0), 0.0)   # 0.5*(1-1) = 0.0

        with self.assertRaises(ValueError):
            TumblingIllumination(frequency_hz=-1.0)
        with self.assertRaises(ValueError):
            TumblingIllumination(mode="unknown_mode")

    def test_eclipse_penumbra_ramps(self) -> None:
        """Verify eclipse entry penumbra ramp, umbra darkness, and sunrise ramp."""
        prof = EclipseIllumination(t_sun=5.0, t_ramp_down=2.0, t_dark=4.0, t_ramp_up=2.0)

        # Before sunset
        self.assertEqual(prof.irradiance(2.0), 1.0)
        # Midpoint of sunset penumbra ramp (t = 5 + 1 = 6s)
        self.assertAlmostEqual(prof.irradiance(6.0), 0.5)
        # Deep umbra darkness (t = 8s)
        self.assertEqual(prof.irradiance(8.0), 0.0)
        # Midpoint of sunrise penumbra ramp (t = 11 + 1 = 12s)
        self.assertAlmostEqual(prof.irradiance(12.0), 0.5)
        # After sunrise
        self.assertEqual(prof.irradiance(15.0), 1.0)

        with self.assertRaises(ValueError):
            EclipseIllumination(t_ramp_down=-1.0)

    def test_partial_shading_profile(self) -> None:
        """Verify piecewise constant albedo / shading steps."""
        schedule = [(0.0, 1.0), (5.0, 0.8), (10.0, 0.5)]
        prof = PartialShadingIllumination(schedule)

        self.assertEqual(prof.irradiance(2.0), 1.0)
        self.assertEqual(prof.irradiance(7.0), 0.8)
        self.assertEqual(prof.irradiance(12.0), 0.5)

        with self.assertRaises(ValueError):
            PartialShadingIllumination([])

    def test_composite_profile(self) -> None:
        """Verify composite illumination scaling."""
        p1 = SteadyIllumination(0.8)
        comp = CompositeIllumination(p1, scale=0.5)
        self.assertAlmostEqual(comp.irradiance(1.0), 0.4)


class TestMPPTAlgorithms(unittest.TestCase):
    """Test individual MPPT tracking algorithms."""

    def test_classic_pando_fixed_step(self) -> None:
        """Verify classical P&O fixed-step update logic."""
        algo = ClassicPandOMPPT(step_size_v=0.010, initial_v=0.8, vmin_v=0.0, vmax_v=1.5)
        v0 = algo.update(0.80, 0.003, 0.0)
        self.assertAlmostEqual(v0, 0.810, places=5)

        # Power increased -> should continue stepping in same direction (+10 mV)
        v1 = algo.update(0.810, 0.003, 0.1)
        self.assertAlmostEqual(v1, 0.820, places=5)

        # Power decreased -> should reverse direction (-10 mV)
        v2 = algo.update(0.820, 0.002, 0.2)
        self.assertAlmostEqual(v2, 0.810, places=5)

    def test_classic_pando_clamping(self) -> None:
        """Verify voltage clamping within [vmin, vmax]."""
        algo = ClassicPandOMPPT(step_size_v=0.1, initial_v=0.05, vmin_v=0.0, vmax_v=0.1)
        algo.reset(0.0)
        v = algo.update(0.0, 0.0, 0.0)
        self.assertGreaterEqual(v, 0.0)
        self.assertLessEqual(v, 0.1)

    def test_adaptive_pando_dual_rate(self) -> None:
        """Verify Proposal P3 adaptive dual-rate switching triggered by current change threshold."""
        algo = AdaptivePandOMPPT(
            base_step_v=0.010,
            baseline_interval_s=1.0,
            fast_interval_s=0.1,
            current_change_threshold=0.05,
            fast_mode_dwell_steps=2,
            initial_v=0.8,
        )

        # Initial steady state -> baseline interval (1.0 s)
        algo.update(0.80, 0.0030, 0.0)
        self.assertEqual(algo.current_interval_s(), 1.0)
        self.assertFalse(algo.in_fast_mode)

        # Current changes by 10% (exceeding 5% threshold) -> triggers fast mode (0.1 s)
        algo.update(0.81, 0.0027, 1.0)
        self.assertTrue(algo.in_fast_mode)
        self.assertEqual(algo.current_interval_s(), 0.1)

        # After dwell steps without changes, reverts to baseline mode
        algo.update(0.82, 0.0027, 1.1)
        algo.update(0.83, 0.0027, 1.2)
        self.assertFalse(algo.in_fast_mode)
        self.assertEqual(algo.current_interval_s(), 1.0)

    def test_incremental_conductance_deadband(self) -> None:
        """Verify Incremental Conductance maintains setpoint when within deadband at MPP."""
        algo = IncrementalConductanceMPPT(
            step_size_v=0.010,
            conductance_deadband=0.05,
            initial_v=1.0,
        )
        # First update perturbs by step_size_v (+10 mV) to 1.01 V
        v0 = algo.update(1.0, 0.010, 0.0)
        self.assertAlmostEqual(v0, 1.01, places=3)
        # Second update has dI/dV = -0.010 / 1.0 = -0.010, inst_g = -0.0099 / 1.01 = -0.0098 -> diff within deadband
        # Setpoint should be maintained at 1.01 V
        v_next = algo.update(1.01, 0.0099, 0.1)
        self.assertAlmostEqual(v_next, 1.01, places=3)

    def test_malformed_algorithm_inputs(self) -> None:
        """Verify robust rejection of malformed algorithm parameters."""
        with self.assertRaises(ValueError):
            ClassicPandOMPPT(step_size_v=-0.01)
        with self.assertRaises(ValueError):
            ClassicPandOMPPT(vmin_v=2.0, vmax_v=1.0)
        with self.assertRaises(ValueError):
            AdaptivePandOMPPT(min_step_v=0.05, max_step_v=0.01)
        with self.assertRaises(ValueError):
            AdaptivePandOMPPT(baseline_interval_s=-1.0)
        with self.assertRaises(ValueError):
            IncrementalConductanceMPPT(step_size_v=0.0)


class TestMPPTSimulationAndMetrics(unittest.TestCase):
    """Test closed-loop dynamic simulation and quantitative tracking metrics."""

    def setUp(self) -> None:
        self.perov = SingleDiodeCell.perovskite()

    def test_steady_light_high_efficiency(self) -> None:
        """Verify closed-loop tracking achieves >= 99.8% efficiency on steady 1-Sun light."""
        prof = SteadyIllumination(1.0)
        algo = ClassicPandOMPPT(step_size_v=0.005, update_interval_s=0.1, vmax_v=1.2)
        sim = MPPTSimulator(cell=self.perov, profile=prof, algorithm=algo, t_span_s=(0.0, 5.0), dt_s=0.002)
        res = sim.run()

        self.assertGreaterEqual(res.tracking_efficiency_pct, 99.8)
        self.assertEqual(res.time_within_99pct_pct, 100.0)
        self.assertLess(res.steady_state_oscillation_pct, 0.05)
        self.assertGreater(res.energy_extracted_j, 0.0)

    def test_adaptive_dual_rate_simulation(self) -> None:
        """Verify Adaptive dual-rate P&O runs stably across partial shading steps."""
        schedule = [(0.0, 1.0), (2.0, 0.8), (4.0, 0.5)]
        prof = PartialShadingIllumination(schedule)
        algo = AdaptivePandOMPPT(
            base_step_v=0.010,
            baseline_interval_s=1.0,
            fast_interval_s=0.1,
            current_change_threshold=0.05,
            vmax_v=1.2,
        )
        sim = MPPTSimulator(cell=self.perov, profile=prof, algorithm=algo, t_span_s=(0.0, 6.0), dt_s=0.005)
        res = sim.run()

        self.assertGreaterEqual(res.tracking_efficiency_pct, 98.0)
        self.assertGreater(res.fast_mode_time_pct, 0.0)

    def test_channel_settling_finite_tau(self) -> None:
        """Verify finite channel hold settling dynamics (tau = 150 us per DYN-02)."""
        prof = SteadyIllumination(1.0)
        algo = ClassicPandOMPPT(step_size_v=0.020, update_interval_s=0.1, vmax_v=1.2)
        sim = MPPTSimulator(cell=self.perov, profile=prof, algorithm=algo, t_span_s=(0.0, 2.0), dt_s=0.001, settling_tau_s=0.00015)
        res = sim.run()

        self.assertGreater(res.tracking_efficiency_pct, 99.0)
        self.assertAlmostEqual(res.settling_overhead_ratio, 0.001 / 0.1, places=3)

    def test_malformed_simulator_inputs(self) -> None:
        """Verify rejection of malformed simulation configuration."""
        prof = SteadyIllumination(1.0)
        algo = ClassicPandOMPPT()
        with self.assertRaises(ValueError):
            MPPTSimulator(self.perov, prof, algo, t_span_s=(5.0, 2.0))
        with self.assertRaises(ValueError):
            MPPTSimulator(self.perov, prof, algo, dt_s=-0.001)


class TestDeliberateFailureDetection(unittest.TestCase):
    """SIM-07 requirement: verify detection of deliberate algorithm or modeling failures."""

    def setUp(self) -> None:
        self.perov = SingleDiodeCell.perovskite()

    def test_inverted_direction_algorithm_catches_divergence(self) -> None:
        """Deliberate failure: an algorithm that perturbs in the wrong direction collapses tracking efficiency."""
        class InvertedPandOMPPT(MPPTAlgorithm):
            def __init__(self) -> None:
                self.v_cmd = 0.5
            def reset(self, initial_voltage_v: float | None = None) -> None:
                self.v_cmd = 0.5
            def update(self, v_meas: float, i_meas: float, t_s: float) -> float:
                # Deliberately drive voltage away from Vmpp (~0.96V) toward 0.05V
                self.v_cmd = max(0.05, self.v_cmd - 0.05)
                return self.v_cmd
            def get_state(self) -> dict:
                return {}

        sim = MPPTSimulator(
            cell=self.perov,
            profile=SteadyIllumination(1.0),
            algorithm=InvertedPandOMPPT(),
            t_span_s=(0.0, 3.0),
        )
        res = sim.run()
        # Inverted algorithm must FAIL tracking criteria (efficiency < 50%)
        self.assertLess(res.tracking_efficiency_pct, 50.0)
        self.assertLess(res.time_within_95pct_pct, 10.0)

    def test_railed_voltage_algorithm_catches_zero_power(self) -> None:
        """Deliberate failure: an algorithm stuck at rail voltage (V=0) extracts zero power."""
        class StalledRailMPPT(MPPTAlgorithm):
            def reset(self, initial_voltage_v: float | None = None) -> None:
                pass
            def update(self, v_meas: float, i_meas: float, t_s: float) -> float:
                return 0.0
            def get_state(self) -> dict:
                return {}

        sim = MPPTSimulator(
            cell=self.perov,
            profile=SteadyIllumination(1.0),
            algorithm=StalledRailMPPT(),
            t_span_s=(0.0, 3.0),
        )
        res = sim.run()
        # Stalled at 0V extracts negligible energy (only initial settling transient) and fails tracking criteria
        self.assertLess(res.energy_extracted_j, 1.0e-3)
        self.assertLess(res.tracking_efficiency_pct, 5.0)
        self.assertLess(res.time_within_95pct_pct, 5.0)

    def test_excessive_step_size_catches_severe_ripple(self) -> None:
        """Deliberate failure: unphysically large step size (300 mV) creates huge ripple caught by metric."""
        algo = ClassicPandOMPPT(step_size_v=0.300, update_interval_s=0.05, vmax_v=1.2)
        sim = MPPTSimulator(
            cell=self.perov,
            profile=SteadyIllumination(1.0),
            algorithm=algo,
            t_span_s=(0.0, 5.0),
        )
        res = sim.run()
        # Severe ripple must exceed 20%
        self.assertGreater(res.steady_state_oscillation_pct, 20.0)
        self.assertLess(res.tracking_efficiency_pct, 85.0)


if __name__ == "__main__":
    unittest.main()
