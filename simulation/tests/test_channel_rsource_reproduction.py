"""Unit and reproduction tests for the source-degenerated channel candidate (Package B0).

Rule 3 & 5 Compliance:
- Verifies explicit header documentation of all differences from channel.cir.
- Verifies exact reproduction of archived perovskite transient metrics from committed source
  (final ms peak-to-peak <= 0.003 mV, command settling time <= 1.0 ms, reproducing ~0.984 ms).
- Analytical fixtures for peak-to-peak and settling calculations.
- Malformed-input and deliberately failing case checks (SIM-07).
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import tempfile
import unittest

from simulation.pvtracer_sim.measurements import _read_wrdata, MeasurementError
from simulation.pvtracer_sim.screening.engine import run_experiment
from simulation.pvtracer_sim.screening.metrics import _signal_settling


SIMULATION_ROOT = Path(__file__).resolve().parents[1]
CANDIDATE_CIRCUIT = SIMULATION_ROOT / "circuits/candidates/channel_rsource.cir"
ARCHIVED_RUN_DIR = (
    SIMULATION_ROOT
    / "runs/stab_rs30_cint_47n-575mwxhw/runs/20261024T032340Z-stab_rs30_cint_47n-pqb554qe"
)
ARCHIVED_TRACE = (
    ARCHIVED_RUN_DIR
    / "conditions/cond_rs30_cint_47n/simulation/screening_trace-kydr7yhe/trace.dat"
)


def compute_final_ms_pk_pk(times: list[float], truth_v: list[float]) -> float:
    """Compute peak-to-peak terminal voltage in the final 1.0 ms of simulation."""
    if not times or not truth_v or len(times) != len(truth_v):
        raise ValueError("times and truth_v must be non-empty lists of equal length")
    t_end = times[-1]
    t_start = t_end - 0.001
    tail = [v for t, v in zip(times, truth_v) if t >= t_start]
    if len(tail) < 2:
        raise ValueError("fewer than 2 points in the final millisecond window")
    return max(tail) - min(tail)


def compute_command_settling(
    times: list[float],
    truth_v: list[float],
    target_v: float = 0.35,
    band_v: float = 0.0005,
    step_start_s: float = 0.013,
    step_end_s: float = 0.016,
    limit_s: float = 0.001,
) -> tuple[float, bool]:
    """Compute command-based settling time for step into [target - band, target + band]."""
    val, passed, _, _ = _signal_settling(
        times, truth_v, target_v, band_v, step_start_s, step_end_s, limit_s, "step_command"
    )
    return val, passed


class ChannelRsourceHeaderDocumentationTests(unittest.TestCase):
    """Test that simulation/circuits/candidates/channel_rsource.cir documents all differences."""

    def setUp(self) -> None:
        self.assertTrue(CANDIDATE_CIRCUIT.is_file(), f"Missing candidate file: {CANDIDATE_CIRCUIT}")
        self.content = CANDIDATE_CIRCUIT.read_text(encoding="utf-8")

    def test_header_documents_difference_a_rsource_insertion(self) -> None:
        """Header must document insertion of R_SOURCE between MOSFET source and return switch."""
        self.assertIn("R_SOURCE", self.content)
        self.assertIn("SOURCE_INT", self.content)
        lower = self.content.lower()
        self.assertTrue(
            "between mosfet source" in lower or "insertion of r_source" in lower,
            "Header must explicitly document R_SOURCE insertion between MOSFET source and return",
        )

    def test_header_documents_difference_b_cplus_addition(self) -> None:
        """Header must document addition of C_PLUS from non-inverting input to VBIAS."""
        self.assertIn("C_PLUS", self.content)
        self.assertIn("CV_PLUS", self.content)
        self.assertIn("VBIAS", self.content)
        lower = self.content.lower()
        self.assertTrue(
            "addition of c_plus" in lower or "between non-inverting" in lower,
            "Header must explicitly document C_PLUS addition between non-inverting input and VBIAS",
        )

    def test_header_documents_difference_c_orderable_values_and_profiles(self) -> None:
        """Header must document orderable values for perovskite (30 ohm) and tandem (5.1 ohm vs archived 5 ohm)."""
        lower = self.content.lower()
        self.assertIn("30", self.content)
        self.assertIn("5.1", self.content)
        self.assertTrue("perovskite" in lower, "Header must document perovskite profile")
        self.assertTrue("tandem" in lower, "Header must document tandem profile")
        self.assertTrue(
            "5.0" in lower or "5 ohm" in lower or "5.0 ohm" in lower,
            "Header must note difference from archived 5 ohm tandem value",
        )

    def test_candidate_params_declaration(self) -> None:
        """CANDIDATE_PARAMS declaration must list candidate parameters."""
        self.assertIn("CANDIDATE_PARAMS:", self.content)
        self.assertIn("R_SOURCE", self.content)
        self.assertIn("C_PLUS", self.content)


class ChannelRsourceAnalyticalFixtureTests(unittest.TestCase):
    """Analytical fixtures and boundary condition tests for metric calculations."""

    def test_analytical_ideal_step_settles_immediately(self) -> None:
        """An instantly settling step must report 0.0 s settling and PASS."""
        times = [0.013 + i * 1e-5 for i in range(301)]
        v = [0.350] * len(times)
        val, passed = compute_command_settling(times, v, target_v=0.35, band_v=0.0005)
        self.assertEqual(val, 0.0)
        self.assertTrue(passed)

    def test_analytical_slow_exponential_settling(self) -> None:
        """A simple exponential response with known tau must settle at predicted analytical time."""
        tau = 0.0002  # 200 µs tau
        times = [0.013 + i * 1e-6 for i in range(3001)]
        # v(t) = 0.35 + 0.05 * exp(-(t - 0.013) / tau)
        # band is 0.0005 V. Entry into band when 0.05 * exp(-t_settle / tau) = 0.0005
        # exp(-t_settle / tau) = 0.01 => t_settle = -tau * ln(0.01) = 4.60517 * tau ~ 0.921 ms
        v = [0.35 + 0.05 * math.exp(-(t - 0.013) / tau) for t in times]
        val, passed = compute_command_settling(times, v, target_v=0.35, band_v=0.0005, limit_s=0.001)
        expected = -tau * math.log(0.0005 / 0.05)
        self.assertAlmostEqual(val, expected, places=4)
        self.assertTrue(passed)

    def test_deliberate_failure_oscillating_waveform_fails_metrics(self) -> None:
        """SIM-07 deliberate failure: an oscillating waveform must fail pk-pk and settling."""
        times = [0.013 + i * 1e-5 for i in range(301)]
        # 100 mV peak-to-peak oscillation around 0.35 V
        v = [0.35 + 0.05 * math.sin(2 * math.pi * 10000 * t) for t in times]
        pk_pk = compute_final_ms_pk_pk(times, v)
        self.assertGreater(pk_pk * 1000, 0.003, "Oscillation must fail pk-pk threshold (<= 0.003 mV)")
        val, passed = compute_command_settling(times, v, target_v=0.35, band_v=0.0005, limit_s=0.001)
        self.assertFalse(passed, "Oscillating trace must fail settling")

    def test_malformed_inputs_raise_errors(self) -> None:
        """Malformed or mismatched input series must raise ValueError."""
        with self.assertRaises(ValueError):
            compute_final_ms_pk_pk([], [])
        with self.assertRaises(ValueError):
            compute_final_ms_pk_pk([0.0, 0.001], [1.0])


class ChannelRsourceArchivedReproductionTests(unittest.TestCase):
    """Verify that archived perovskite transient numbers reproduce within bounds."""

    def setUp(self) -> None:
        self.assertTrue(ARCHIVED_TRACE.is_file(), f"Archived trace file not found: {ARCHIVED_TRACE}")
        data, scale = _read_wrdata(ARCHIVED_TRACE)
        self.assertEqual(scale, "time")
        self.times = data["time"]
        self.truth_v = data["truth_v"]

    def test_archived_perovskite_final_ms_peak_to_peak(self) -> None:
        """Terminal peak-to-peak in final millisecond must reproduce archived ~0.0022 mV (<= 0.003 mV)."""
        pk_pk_v = compute_final_ms_pk_pk(self.times, self.truth_v)
        pk_pk_mv = pk_pk_v * 1000.0
        self.assertLessEqual(pk_pk_mv, 0.003, f"pk-pk {pk_pk_mv:.6f} mV exceeds 0.003 mV limit")
        self.assertAlmostEqual(pk_pk_mv, 0.002169, places=4, msg="Failed to reproduce archived ~0.0022 mV")

    def test_archived_perovskite_command_settling_time(self) -> None:
        """Command-based settling time must reproduce archived ~0.984 ms (<= 1.0 ms)."""
        settling_time_s, passed = compute_command_settling(
            self.times, self.truth_v, target_v=0.35, band_v=0.0005, step_start_s=0.013, step_end_s=0.016
        )
        settling_time_ms = settling_time_s * 1000.0
        self.assertTrue(passed, f"Settling time {settling_time_ms:.4f} ms did not pass 1.0 ms limit")
        self.assertLessEqual(settling_time_s, 0.001, f"Settling {settling_time_ms:.4f} ms exceeds 1.0 ms")
        self.assertAlmostEqual(settling_time_ms, 0.9844, places=2, msg="Failed to reproduce archived ~0.984 ms")


class ChannelRsourceCommittedLiveSimulationTests(unittest.TestCase):
    """Verify that the committed candidate file reproduces the numbers in a live simulation."""

    def test_live_simulation_perovskite_reproduction(self) -> None:
        """Run transient simulation from committed channel_rsource.cir and verify metrics."""
        exp_path = ARCHIVED_RUN_DIR / "experiment.json"
        self.assertTrue(exp_path.is_file(), f"Missing archived experiment file: {exp_path}")
        exp = json.loads(exp_path.read_text(encoding="utf-8"))
        exp["channel_circuit"] = "circuits/candidates/channel_rsource.cir"
        exp["conditions"][0]["parameters"]["R_SOURCE"] = 30.0
        exp["conditions"][0]["parameters"]["C_PLUS"] = 4.7e-08

        with tempfile.TemporaryDirectory() as td:
            res = run_experiment(exp, output_root=Path(td), simulation_root=SIMULATION_ROOT)
            self.assertIn(res["status"], ("PASS", "FAIL"), "Simulation must complete without INVALID")
            cond = res["conditions"][0]
            self.assertEqual(cond.get("simulation_result", {}).get("status"), "PASS")

            trace_file = Path(res["run_dir"]) / cond["trace_file"]
            self.assertTrue(trace_file.is_file(), f"Missing trace file: {trace_file}")
            data, _ = _read_wrdata(trace_file)

            pk_pk_v = compute_final_ms_pk_pk(data["time"], data["truth_v"])
            pk_pk_mv = pk_pk_v * 1000.0
            self.assertLessEqual(pk_pk_mv, 0.003, f"Live pk-pk {pk_pk_mv:.6f} mV exceeds 0.003 mV limit")
            self.assertAlmostEqual(pk_pk_mv, 0.0022, delta=0.0005, msg="Failed to reproduce ~0.0022 mV")

            settling_s, passed = compute_command_settling(
                data["time"], data["truth_v"], target_v=0.35, band_v=0.0005, step_start_s=0.013, step_end_s=0.016
            )
            settling_ms = settling_s * 1000.0
            self.assertTrue(passed, f"Live settling {settling_ms:.4f} ms exceeds 1.0 ms")
            self.assertAlmostEqual(settling_ms, 0.984, delta=0.03, msg="Failed to reproduce ~0.984 ms")


if __name__ == "__main__":
    unittest.main()
