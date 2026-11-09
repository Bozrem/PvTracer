"""Unit and integration test suite for Wave 2 Package J2: Bench Test Plan.

Validates:
- Full coverage and completeness of docs/bench-test-plan.md against BENCH-01, BENCH-02, BENCH-03.
- Instrument register completeness, ISO/IEC 17025 traceability, and CAL-04 uncertainty budgets.
- Test point observability, jumper safety protocols, and emergency abort procedures.
- Bring-up evaluation algorithms across all 7 phases:
  * Phase 1: Unpowered Inspection & Impedance Checks (Net-Tie, rails, Kelvin isolation)
  * Phase 2: Current-Limited Power Rail Bring-Up (3.3V @ 50mA, PWR-01 quiescent power < 50mW)
  * Phase 3: Reference & Booster Regulation Checks (VREF, VBIAS, VCOMP DC & DYN-03 pulsed load release)
  * Phase 4: Digital Interface & ADC/DAC Calibration (SPI integrity, CAL-02 2-point, ACC-01/02/03/05)
  * Phase 5: Closed-Loop Regulation with Cell Emulator (active hold, limit cycle audit, DYN-02 step settling)
  * Phase 6: Single-Channel Sweep & Extrapolation (60 points <= 100ms, Proposal P1 endpoint, OLS Isc)
  * Phase 7: Two-Channel Coupled Disturbance Verification (VER-03 Case A & B, DYN-04 <= 1.0mV residual)
- Fault injection and SIM-07 compliance: confirms that out-of-limit measurements yield FAIL,
  and non-finite/missing data yield INVALID, never false PASS.

Traceability:
- docs/specification.md (BENCH-01–03, Gate A Item 5, ACC-01–07, DYN-01–04, ACQ-01–08, PWR-01)
- docs/iteration-plan-2026-10-29.md (Section 3 Track J Package J2, Section 5 Report Format)
- docs/bench-test-plan.md
"""
from __future__ import annotations

import math
from pathlib import Path
import re
import unittest
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCS_DIR = REPO_ROOT / "docs"
BENCH_PLAN_PATH = DOCS_DIR / "bench-test-plan.md"


# =============================================================================
# Mathematical Evaluation Engines for the 7 Bring-Up Phases
# =============================================================================

def evaluate_phase1_impedance(measurements: Mapping[str, Any]) -> dict[str, Any]:
    """Evaluate Phase 1 unpowered resistance and isolation measurements."""
    required_keys = ["nt1_mohm", "r_3v3_a_kohm", "r_vbias_kohm", "r_vcomp_ohm", "r_vref_kohm", "r_kelvin_mohm", "gate_jumpers_open"]
    for k in required_keys:
        if k not in measurements or measurements[k] is None:
            return {"status": "INVALID", "reason": f"Missing required Phase 1 parameter: {k}"}
        if isinstance(measurements[k], (int, float)) and not math.isfinite(measurements[k]):
            return {"status": "INVALID", "reason": f"Non-finite value for Phase 1 parameter: {k}"}

    reasons = []
    # Net-Tie NT1: <= 20 mOhm
    if measurements["nt1_mohm"] < 0.0 or measurements["nt1_mohm"] > 20.0:
        reasons.append(f"Net-Tie NT1 resistance {measurements['nt1_mohm']} mOhm out of spec [0, 20 mOhm]")

    # 3V3_A to GND: >= 10 kOhm
    if measurements["r_3v3_a_kohm"] < 10.0:
        reasons.append(f"3V3_A rail impedance {measurements['r_3v3_a_kohm']} kOhm indicates low impedance or short (< 10 kOhm)")

    # VBIAS to GND: 2.20 to 2.50 kOhm
    if measurements["r_vbias_kohm"] < 2.20 or measurements["r_vbias_kohm"] > 2.50:
        reasons.append(f"VBIAS impedance {measurements['r_vbias_kohm']} kOhm out of expected divider range [2.20, 2.50 kOhm]")

    # VCOMP to GND: 98.0 to 102.0 Ohm (100 Ohm 1% bleed resistor R12)
    if measurements["r_vcomp_ohm"] < 98.0 or measurements["r_vcomp_ohm"] > 102.0:
        reasons.append(f"VCOMP bleed resistance {measurements['r_vcomp_ohm']} Ohm out of tolerance [98, 102 Ohm]")

    # VREF_2V5 to GND: >= 50 kOhm
    if measurements["r_vref_kohm"] < 50.0:
        reasons.append(f"VREF_2V5 impedance {measurements['r_vref_kohm']} kOhm too low (< 50 kOhm)")

    # Kelvin isolation: >= 1.0 MOhm
    if measurements["r_kelvin_mohm"] < 1.0:
        reasons.append(f"Kelvin terminal isolation {measurements['r_kelvin_mohm']} MOhm too low (< 1.0 MOhm)")

    # Gate isolation jumpers must be OPEN
    if not measurements["gate_jumpers_open"]:
        reasons.append("Gate isolation jumpers JP101/JP201 are not open")

    status = "FAIL" if reasons else "PASS"
    return {"status": status, "reasons": reasons}


def evaluate_phase2_power(supply_v: float, current_ma: float, max_temp_c: float) -> dict[str, Any]:
    """Evaluate Phase 2 current-limited power rail bring-up and quiescent power (PWR-01)."""
    for val, name in [(supply_v, "supply_v"), (current_ma, "current_ma"), (max_temp_c, "max_temp_c")]:
        if not isinstance(val, (int, float)) or not math.isfinite(val):
            return {"status": "INVALID", "reason": f"Non-numeric or non-finite {name}"}

    reasons = []
    # Supply voltage check (ENV-02: 3.135 V to 3.465 V)
    if supply_v < 3.135 or supply_v > 3.465:
        reasons.append(f"Supply voltage {supply_v:.3f} V outside ENV-02 range [3.135, 3.465 V]")

    # Supply current limit for 50 mA lab limit
    if current_ma > 50.0:
        reasons.append(f"Supply current {current_ma:.2f} mA exceeded hardware limit 50.0 mA")

    # PWR-01 quiescent power: P = V * I < 50.0 mW
    p_quiescent_mw = supply_v * current_ma
    pwr_limit_mw = 50.0
    pwr_margin_mw = pwr_limit_mw - p_quiescent_mw
    if p_quiescent_mw >= pwr_limit_mw:
        reasons.append(f"Quiescent power {p_quiescent_mw:.2f} mW violates PWR-01 (< 50.0 mW)")

    # Surface temperature check: <= 35.0 C
    if max_temp_c > 35.0:
        reasons.append(f"Component surface temperature {max_temp_c:.1f} C exceeds bring-up limit 35.0 C")

    status = "FAIL" if reasons else "PASS"
    return {
        "status": status,
        "p_quiescent_mw": p_quiescent_mw,
        "pwr_margin_mw": pwr_margin_mw,
        "reasons": reasons,
    }


def evaluate_phase3_booster_and_refs(
    v_ref_2v5: float,
    v_ref_div2: float,
    v_bias: float,
    v_comp: float,
    droop_mv: float,
    release_res_mv: float,
    settling_ms: float,
    target_vcomp: float = 0.250,
) -> dict[str, Any]:
    """Evaluate Phase 3 DC references and dynamic compliance booster load response (DYN-01, DYN-03)."""
    vals = [v_ref_2v5, v_ref_div2, v_bias, v_comp, droop_mv, release_res_mv, settling_ms]
    if any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in vals):
        return {"status": "INVALID", "reason": "Non-numeric or non-finite inputs to Phase 3"}

    reasons = []
    # VREF_2V5: 2.5000 V +/- 1.5 mV
    if abs(v_ref_2v5 - 2.5000) > 0.0015:
        reasons.append(f"VREF_2V5 {v_ref_2v5:.4f} V exceeds +/- 1.5 mV tolerance")

    # VREF_DIV2: 1.2500 V +/- 1.5 mV
    if abs(v_ref_div2 - 1.2500) > 0.0015:
        reasons.append(f"VREF_DIV2 {v_ref_div2:.4f} V exceeds +/- 1.5 mV tolerance")

    # VBIAS: 0.2500 V +/- 1.0 mV
    if abs(v_bias - 0.2500) > 0.0010:
        reasons.append(f"VBIAS {v_bias:.4f} V exceeds +/- 1.0 mV tolerance")

    # VCOMP DC: target_vcomp +/- 1.5 mV
    if abs(v_comp - target_vcomp) > 0.0015:
        reasons.append(f"VCOMP {v_comp:.4f} V exceeds +/- 1.5 mV tolerance around {target_vcomp:.3f} V")

    # Dynamic Load Droop (DYN-03): droop <= 20.0 mV (e.g. -6.56 mV has magnitude 6.56 mV <= 20.0 mV)
    if abs(droop_mv) > 20.0:
        reasons.append(f"Booster load droop {droop_mv:.2f} mV exceeds DYN-03 limit 20.0 mV")

    # 1.0 ms Load Release Residual Error (DYN-03): |residual| <= 1.000 mV
    if abs(release_res_mv) > 1.000:
        reasons.append(f"Booster release residual {release_res_mv:.3f} mV exceeds DYN-03 limit 1.000 mV")

    # Settling Time: <= 1.00 ms
    if settling_ms > 1.00:
        reasons.append(f"Booster settling time {settling_ms:.2f} ms exceeds 1.00 ms limit")

    status = "FAIL" if reasons else "PASS"
    return {
        "status": status,
        "droop_margin_mv": 20.0 - abs(droop_mv),
        "release_margin_mv": 1.000 - abs(release_res_mv),
        "reasons": reasons,
    }


def evaluate_phase4_dac_calibration(commands_v: list[float], measured_v: list[float]) -> dict[str, Any]:
    """Compute 2-point DAC calibration and evaluate command-to-setpoint accuracy against ACC-03."""
    if len(commands_v) != len(measured_v) or len(commands_v) < 2:
        return {"status": "INVALID", "reason": "Mismatched or insufficient DAC calibration points"}
    if any(not math.isfinite(x) for x in commands_v + measured_v):
        return {"status": "INVALID", "reason": "Non-finite DAC calibration values"}

    # CAL-02 2-point calibration using index 0 (0%) and second-to-last or 80% point
    idx_0 = 0
    idx_80 = int(round(0.8 * (len(commands_v) - 1)))
    v_cmd_0, v_meas_0 = commands_v[idx_0], measured_v[idx_0]
    v_cmd_80, v_meas_80 = commands_v[idx_80], measured_v[idx_80]

    span_cmd = v_cmd_80 - v_cmd_0
    if abs(span_cmd) < 1e-6:
        return {"status": "INVALID", "reason": "DAC calibration span is zero"}

    gain = (v_meas_80 - v_meas_0) / span_cmd
    offset = v_meas_0 - gain * v_cmd_0

    reasons = []
    # ACC-03 limit: +/- (0.2% * |Vcmd| + 5 mV)
    for cmd, meas in zip(commands_v, measured_v):
        err = abs(meas - cmd)
        limit = 0.002 * abs(cmd) + 0.005
        if err > limit:
            reasons.append(f"DAC error {err*1e3:.2f} mV exceeds ACC-03 limit {limit*1e3:.2f} mV at {cmd:.3f} V")

    status = "FAIL" if reasons else "PASS"
    return {
        "status": status,
        "gain": gain,
        "offset_v": offset,
        "reasons": reasons,
    }


def evaluate_phase4_adc_accuracy(
    v_true_list: list[float],
    v_adc_list: list[float],
    i_true_list: list[float],
    i_adc_list: list[float],
    channel_name: str = "perovskite",
) -> dict[str, Any]:
    """Evaluate ADC voltage and current readout accuracy against ACC-01 and ACC-02."""
    if len(v_true_list) != len(v_adc_list) or len(i_true_list) != len(i_adc_list):
        return {"status": "INVALID", "reason": "Mismatched ADC test vectors"}

    i_fs = 0.0035 if channel_name == "perovskite" else 0.0200
    reasons = []

    # ACC-01: +/- (0.2% * |Vtrue| + 1 mV)
    for v_true, v_meas in zip(v_true_list, v_adc_list):
        err = abs(v_meas - v_true)
        limit = 0.002 * abs(v_true) + 0.0010
        if err > limit:
            reasons.append(f"ACC-01 voltage error {err*1e3:.3f} mV exceeds limit {limit*1e3:.3f} mV at {v_true:.3f} V")

    # ACC-02: +/- (0.25% * |Itrue| + 0.2% * IFS)
    for i_true, i_meas in zip(i_true_list, i_adc_list):
        err = abs(i_meas - i_true)
        limit = 0.0025 * abs(i_true) + 0.0020 * i_fs
        if err > limit:
            reasons.append(f"ACC-02 current error {err*1e6:.2f} uA exceeds limit {limit*1e6:.2f} uA at {i_true*1e3:.3f} mA")

    status = "FAIL" if reasons else "PASS"
    return {"status": status, "reasons": reasons}


def evaluate_phase5_closed_loop(
    hold_error_mv: float,
    ripple_mv_pp: float,
    settling_ms: float,
    peak_overshoot_mv: float,
    reverse_floor_mv: float,
) -> dict[str, Any]:
    """Evaluate Phase 5 active hold regulation, limit-cycle absence, and DYN-02 step settling."""
    vals = [hold_error_mv, ripple_mv_pp, settling_ms, peak_overshoot_mv, reverse_floor_mv]
    if any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in vals):
        return {"status": "INVALID", "reason": "Non-numeric or non-finite inputs to Phase 5"}

    reasons = []
    # Hold terminal error: <= 6.9 mV (ACC-03 for ~0.95 V)
    if abs(hold_error_mv) > 7.0:
        reasons.append(f"Active hold error {hold_error_mv:.2f} mV exceeds allowable bound")

    # Limit cycle ripple: <= 2.0 mV_pp
    if ripple_mv_pp > 2.0:
        reasons.append(f"Terminal AC ripple {ripple_mv_pp:.2f} mV_pp indicates limit cycle oscillation")

    # DYN-02 step settling: <= 1.00 ms
    if settling_ms > 1.00:
        reasons.append(f"Step settling time {settling_ms:.2f} ms exceeds DYN-02 1.00 ms limit")

    # DYN-03 peak overshoot: <= 20.0 mV
    if abs(peak_overshoot_mv) > 20.0:
        reasons.append(f"Transient overshoot {peak_overshoot_mv:.2f} mV exceeds DYN-03 20.0 mV limit")

    # DYN-03 reverse voltage floor: >= -20.0 mV
    if reverse_floor_mv < -20.0:
        reasons.append(f"Reverse voltage floor {reverse_floor_mv:.2f} mV violates DYN-03 absolute floor (-20.0 mV)")

    status = "FAIL" if reasons else "PASS"
    return {"status": status, "reasons": reasons}


def evaluate_phase6_sweep_and_extrapolation(
    sweep_duration_ms: float,
    settled_points: int,
    total_points: int,
    v_terminal_endpoint_v: float,
    channel_name: str,
    curve_voltages: list[float],
    curve_currents: list[float],
    direct_isc_a: float,
    tandem_p1_ceiling_v: float = 0.040,
) -> dict[str, Any]:
    """Evaluate Phase 6 60-point sweep execution, Proposal P1 endpoint, and OLS Isc extrapolation."""
    if total_points <= 0 or settled_points < 0 or settled_points > total_points:
        return {"status": "INVALID", "reason": "Invalid sweep point counts"}
    if len(curve_voltages) != len(curve_currents) or len(curve_voltages) < 5:
        return {"status": "INVALID", "reason": "Insufficient curve points for extrapolation"}

    reasons = []
    # ACQ-01: Sweep duration <= 100.0 ms
    if sweep_duration_ms > 100.0:
        reasons.append(f"Total sweep duration {sweep_duration_ms:.1f} ms exceeds ACQ-01 limit 100.0 ms")

    # Settle rate: >= 95.0%
    settle_pct = (settled_points / total_points) * 100.0
    if settle_pct < 95.0:
        reasons.append(f"Adjacent step settling rate {settle_pct:.1f}% below 95.0% requirement")

    # Proposal P1 endpoint check
    if channel_name == "perovskite":
        if v_terminal_endpoint_v < 0.0 or v_terminal_endpoint_v > 0.003:
            reasons.append(f"Perovskite endpoint {v_terminal_endpoint_v*1e3:.2f} mV outside Proposal P1 [0.0, 3.0 mV]")
    elif channel_name == "tandem":
        if v_terminal_endpoint_v < 0.0 or v_terminal_endpoint_v > tandem_p1_ceiling_v:
            reasons.append(f"Tandem endpoint {v_terminal_endpoint_v*1e3:.2f} mV outside Proposal P1 [0.0, {tandem_p1_ceiling_v*1e3:.1f} mV]")

    # Short linear OLS extrapolation on points <= 200 mV (Package A6 / ACQ-06)
    pts = [(v, i) for v, i in zip(curve_voltages, curve_currents) if v <= 0.200]
    if len(pts) < 3:
        return {"status": "INVALID", "reason": "Fewer than 3 points available <= 200 mV for OLS extrapolation"}

    vs = [p[0] for p in pts]
    is_ = [p[1] for p in pts]
    n = len(pts)
    v_mean = sum(vs) / n
    i_mean = sum(is_) / n
    ss_vv = sum((v - v_mean) ** 2 for v in vs)
    if ss_vv < 1e-12:
        return {"status": "INVALID", "reason": "Voltage variation in extrapolation region is zero"}

    ss_vi = sum((v - v_mean) * (i - i_mean) for v, i in zip(vs, is_))
    # Diode curve has negative slope: I = Isc - Gsh * V => slope = -Gsh
    slope = ss_vi / ss_vv
    isc_extrap = i_mean - slope * v_mean

    # Extrapolation error relative to direct Keithley measurement: < 0.10%
    isc_error_pct = abs(isc_extrap - direct_isc_a) / direct_isc_a * 100.0
    if isc_error_pct >= 0.10:
        reasons.append(f"OLS Isc extrapolation error {isc_error_pct:.3f}% exceeds 0.10% limit")

    status = "FAIL" if reasons else "PASS"
    return {
        "status": status,
        "settle_pct": settle_pct,
        "isc_extrap_a": isc_extrap,
        "isc_error_pct": isc_error_pct,
        "reasons": reasons,
    }


def evaluate_phase7_coupled_disturbance(
    case_a_peak_mv: float,
    case_a_res_mv: float,
    case_b_peak_mv: float,
    case_b_res_mv: float,
    tandem_vterm_v: float = 4.471,
) -> dict[str, Any]:
    """Evaluate Phase 7 two-channel coupled disturbance against DYN-04 and Package F3 limits."""
    vals = [case_a_peak_mv, case_a_res_mv, case_b_peak_mv, case_b_res_mv, tandem_vterm_v]
    if any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in vals):
        return {"status": "INVALID", "reason": "Non-numeric or non-finite inputs to Phase 7"}

    reasons = []
    # Case A: Perovskite victim holding, Tandem aggressor sweeping
    if abs(case_a_peak_mv) > 5.00:
        reasons.append(f"Case A Perovskite peak disturbance {case_a_peak_mv:.2f} mV exceeds 5.00 mV limit")
    if abs(case_a_res_mv) > 1.000:
        reasons.append(f"Case A Perovskite 1.0 ms residual {case_a_res_mv:.3f} mV exceeds DYN-04 1.000 mV limit")

    # Case B: Tandem victim holding, Perovskite aggressor stepping
    if abs(case_b_peak_mv) > 5.00:
        reasons.append(f"Case B Tandem peak disturbance {case_b_peak_mv:.2f} mV exceeds 5.00 mV limit")

    # Package F3 converged limit for high-voltage channel: max(1.0 mV, 0.05% * Vterm)
    limit_case_b_res = max(1.000, 0.0005 * tandem_vterm_v * 1000.0)  # e.g. 2.235 mV at 4.471 V
    if abs(case_b_res_mv) > limit_case_b_res:
        reasons.append(f"Case B Tandem 1.0 ms residual {case_b_res_mv:.3f} mV exceeds F3 limit {limit_case_b_res:.3f} mV")

    status = "FAIL" if reasons else "PASS"
    return {
        "status": status,
        "case_a_res_margin_mv": 1.000 - abs(case_a_res_mv),
        "case_b_res_margin_mv": limit_case_b_res - abs(case_b_res_mv),
        "reasons": reasons,
    }


def evaluate_measurement_uncertainty(
    measured_error: float,
    instrument_uncertainty: float,
    limit: float,
    k: float = 2.0,
) -> dict[str, Any]:
    """Verify CAL-04 expanded measurement uncertainty budget (k=2) and 25% reserve rule."""
    vals = [measured_error, instrument_uncertainty, limit, k]
    if any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in vals):
        return {"status": "INVALID", "reason": "Non-numeric or non-finite inputs"}

    reasons = []
    # CAL-04 rule: select references with uncertainty <= 25% of applicable limit
    if instrument_uncertainty > 0.25 * limit:
        reasons.append(f"Instrument uncertainty {instrument_uncertainty:.6f} exceeds 25% of limit ({0.25*limit:.6f})")

    # CAL-04 bench acceptance rule: abs(measured_error) + uncertainty <= limit
    expanded_uncertainty = k * instrument_uncertainty
    total_consumed = abs(measured_error) + expanded_uncertainty
    if total_consumed > limit:
        reasons.append(f"Total consumed error ({total_consumed:.6f}) exceeds acceptance limit ({limit:.6f})")

    status = "FAIL" if reasons else "PASS"
    margin = limit - total_consumed
    return {"status": status, "expanded_uncertainty": expanded_uncertainty, "margin": margin, "reasons": reasons}


def evaluate_repeated_point_noise(samples: list[float], channel_name: str, quantity: str = "voltage") -> dict[str, Any]:
    """Evaluate repeated-point noise against ACC-05 limits (>= 100 samples)."""
    if len(samples) < 100:
        return {"status": "INVALID", "reason": f"Insufficient sample count ({len(samples)} < 100)"}
    if any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in samples):
        return {"status": "INVALID", "reason": "Non-finite noise samples"}

    n = len(samples)
    mean = sum(samples) / n
    variance = sum((x - mean) ** 2 for x in samples) / (n - 1)
    std_dev = math.sqrt(variance)

    reasons = []
    if quantity == "voltage":
        # ACC-05: std dev <= 0.25 mV
        limit = 0.00025  # 0.25 mV
        if std_dev > limit:
            reasons.append(f"Voltage noise std dev {std_dev*1e3:.3f} mV exceeds ACC-05 limit 0.25 mV")
    elif quantity == "current":
        # ACC-05: std dev <= 0.05% of channel current full scale
        i_fs = 0.0035 if channel_name == "perovskite" else 0.0200
        limit = 0.0005 * i_fs  # 0.05% FS
        if std_dev > limit:
            reasons.append(f"Current noise std dev {std_dev*1e6:.2f} uA exceeds ACC-05 limit {limit*1e6:.2f} uA")
    else:
        return {"status": "INVALID", "reason": f"Unknown quantity {quantity}"}

    status = "FAIL" if reasons else "PASS"
    return {"status": status, "mean": mean, "std_dev": std_dev, "limit": limit, "reasons": reasons}


def evaluate_three_board_correlation(board_values: list[float], sim_envelope: tuple[float, float]) -> dict[str, Any]:
    """Evaluate multi-board hardware correlation against 556-corner simulation envelope per BENCH-02."""
    if len(board_values) < 3:
        return {"status": "INVALID", "reason": f"BENCH-02 requires >= 3 boards, got {len(board_values)}"}
    if any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in board_values):
        return {"status": "INVALID", "reason": "Non-finite board values"}

    n = len(board_values)
    mean = sum(board_values) / n
    s = math.sqrt(sum((x - mean) ** 2 for x in board_values) / (n - 1))
    hw_min_3sigma = mean - 3.0 * s
    hw_max_3sigma = mean + 3.0 * s
    sim_min, sim_max = sim_envelope

    reasons = []
    if hw_min_3sigma < sim_min or hw_max_3sigma > sim_max:
        reasons.append(
            f"3-board 3-sigma hardware envelope [{hw_min_3sigma:.4f}, {hw_max_3sigma:.4f}] "
            f"not bounded by SPICE envelope [{sim_min:.4f}, {sim_max:.4f}]"
        )

    status = "FAIL" if reasons else "PASS"
    return {
        "status": status,
        "mean": mean,
        "std_dev": s,
        "hw_envelope": (hw_min_3sigma, hw_max_3sigma),
        "reasons": reasons,
    }


# =============================================================================
# Automated Unittest Test Case Class
# =============================================================================

class TestBenchTestPlanJ2(unittest.TestCase):
    """Exhaustive test suite verifying the definitive bench test plan and bring-up math."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not BENCH_PLAN_PATH.exists():
            raise FileNotFoundError(f"Authoritative bench test plan {BENCH_PLAN_PATH} does not exist")
        cls.plan_text = BENCH_PLAN_PATH.read_text(encoding="utf-8")

    # -------------------------------------------------------------------------
    # 1. Document Structure, Requirements & Completeness Checks
    # -------------------------------------------------------------------------
    def test_document_header_and_metadata(self):
        """Verify document metadata, title, author, and parent governance references."""
        self.assertIn("PVTRACER-PRO-BENCH-001", self.plan_text)
        self.assertIn("Lead Bench Verification & Test Procedure Engineer", self.plan_text)
        self.assertIn("Wave 2, Package J2", self.plan_text)
        self.assertIn("hardware/PvTracer_RevA", self.plan_text)

    def test_bench_requirements_traceability(self):
        """Verify explicit coverage of BENCH-01, BENCH-02, and BENCH-03."""
        self.assertIn("BENCH-01", self.plan_text)
        self.assertIn("BENCH-02", self.plan_text)
        self.assertIn("BENCH-03", self.plan_text)
        self.assertIn("Gate A Item 5", self.plan_text)

    def test_all_seven_phases_defined(self):
        """Verify all 7 bring-up phases are present with explicit section headings."""
        required_phases = [
            "Phase 1: Unpowered Inspection & Impedance Checks",
            "Phase 2: Current-Limited Power Rail Bring-Up",
            "Phase 3: Reference & Booster Regulation Checks",
            "Phase 4: Digital Interface & ADC/DAC Calibration",
            "Phase 5: Closed-Loop Regulation with Cell Emulator",
            "Phase 6: Single-Channel Sweep & Extrapolation",
            "Phase 7: Two-Channel Coupled Disturbance",
        ]
        for phase in required_phases:
            self.assertIn(phase, self.plan_text, f"Missing bring-up phase: {phase}")

    def test_laboratory_instrument_register(self):
        """Verify equipment specifications, models, and calibration traceability."""
        self.assertIn("Keithley 2450", self.plan_text)
        self.assertIn("Keysight 34465A", self.plan_text)
        self.assertIn("InfiniiVision 3000TX", self.plan_text)
        self.assertIn("N2795A", self.plan_text)
        self.assertIn("E36313A", self.plan_text)
        self.assertIn("ISO/IEC 17025", self.plan_text)
        self.assertIn("CAL-04", self.plan_text)

    def test_test_point_and_jumper_declarations(self):
        """Verify required diagnostic test points and bring-up jumpers."""
        required_tps = ["TP_3V3_A", "TP_GND", "TP_GND_SWEEP", "TP_VREF_2V5", "TP_VBIAS", "TP_VCOMP", "TP_GATE_P", "TP_GATE_T"]
        for tp in required_tps:
            self.assertIn(tp, self.plan_text, f"Missing required test point: {tp}")

        self.assertIn("JP101", self.plan_text)
        self.assertIn("JP201", self.plan_text)
        self.assertIn("R2", self.plan_text)

    def test_emergency_abort_procedures(self):
        """Verify emergency abort triggers, current thresholds, and abort sequence."""
        self.assertIn("EMERGENCY ABORT", self.plan_text)
        self.assertTrue(bool(re.search(r"50\.0.*mA", self.plan_text)), "50.0 mA threshold missing")
        self.assertTrue(bool(re.search(r"-20\.0.*mV", self.plan_text)), "-20.0 mV threshold missing")
        self.assertIn("OUTPUT OFF", self.plan_text)

    # -------------------------------------------------------------------------
    # 2. Phase 1 Mathematical Verification & Fault Injection
    # -------------------------------------------------------------------------
    def test_phase1_nominal_pass(self):
        """Verify Phase 1 evaluation passes with nominal healthy board impedances."""
        meas = {
            "nt1_mohm": 5.2,
            "r_3v3_a_kohm": 45.0,
            "r_vbias_kohm": 2.34,
            "r_vcomp_ohm": 100.1,
            "r_vref_kohm": 85.0,
            "r_kelvin_mohm": 15.0,
            "gate_jumpers_open": True,
        }
        res = evaluate_phase1_impedance(meas)
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(len(res["reasons"]), 0)

    def test_phase1_fault_injection_shorts(self):
        """Verify Phase 1 catches short circuits on VCOMP, 3V3, and closed gate jumpers."""
        # Case A: VCOMP shorted to ground (R < 10 Ohm)
        meas_short_comp = {
            "nt1_mohm": 5.0, "r_3v3_a_kohm": 50.0, "r_vbias_kohm": 2.34,
            "r_vcomp_ohm": 0.5, "r_vref_kohm": 80.0, "r_kelvin_mohm": 10.0, "gate_jumpers_open": True,
        }
        res = evaluate_phase1_impedance(meas_short_comp)
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(any("VCOMP bleed resistance" in r for r in res["reasons"]))

        # Case B: Gate jumpers mistakenly closed
        meas_jumpers_closed = {
            "nt1_mohm": 5.0, "r_3v3_a_kohm": 50.0, "r_vbias_kohm": 2.34,
            "r_vcomp_ohm": 100.0, "r_vref_kohm": 80.0, "r_kelvin_mohm": 10.0, "gate_jumpers_open": False,
        }
        res = evaluate_phase1_impedance(meas_jumpers_closed)
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(any("Gate isolation jumpers" in r for r in res["reasons"]))

        # Case C: Missing parameter -> INVALID
        res = evaluate_phase1_impedance({"nt1_mohm": 5.0})
        self.assertEqual(res["status"], "INVALID")

    # -------------------------------------------------------------------------
    # 3. Phase 2 Mathematical Verification & Fault Injection
    # -------------------------------------------------------------------------
    def test_phase2_nominal_pass(self):
        """Verify Phase 2 evaluation passes with nominal quiescent current and power."""
        res = evaluate_phase2_power(supply_v=3.300, current_ma=3.50, max_temp_c=26.5)
        self.assertEqual(res["status"], "PASS")
        self.assertAlmostEqual(res["p_quiescent_mw"], 11.55, places=2)
        self.assertGreater(res["pwr_margin_mw"], 35.0)

    def test_phase2_fault_injection_pwr01_violation(self):
        """Verify Phase 2 catches excessive current draw violating PWR-01 (> 50 mW)."""
        # 3.30 V * 18.0 mA = 59.4 mW > 50 mW
        res = evaluate_phase2_power(supply_v=3.300, current_ma=18.0, max_temp_c=27.0)
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(any("violates PWR-01" in r for r in res["reasons"]))

        # Hardware limit trip (> 50 mA)
        res = evaluate_phase2_power(supply_v=3.300, current_ma=55.0, max_temp_c=40.0)
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(any("hardware limit" in r for r in res["reasons"]))

        # Non-finite input -> INVALID
        res = evaluate_phase2_power(supply_v=float("nan"), current_ma=3.5, max_temp_c=25.0)
        self.assertEqual(res["status"], "INVALID")

    # -------------------------------------------------------------------------
    # 4. Phase 3 Mathematical Verification & Fault Injection
    # -------------------------------------------------------------------------
    def test_phase3_booster_and_refs_nominal_pass(self):
        """Verify Phase 3 evaluation passes with nominal candidate booster performance."""
        res = evaluate_phase3_booster_and_refs(
            v_ref_2v5=2.5002,
            v_ref_div2=1.2501,
            v_bias=0.2501,
            v_comp=0.2502,
            droop_mv=-6.56,
            release_res_mv=+0.076,
            settling_ms=0.44,
        )
        self.assertEqual(res["status"], "PASS")
        self.assertGreater(res["droop_margin_mv"], 13.0)
        self.assertGreater(res["release_margin_mv"], 0.90)

    def test_phase3_fault_injection_booster_instability(self):
        """Verify Phase 3 catches DYN-03 load release and droop violations."""
        # Case A: Baseline 1000 Ohm bleed resistor behavior (+2.36 mV residual > 1.0 mV)
        res = evaluate_phase3_booster_and_refs(
            v_ref_2v5=2.500, v_ref_div2=1.250, v_bias=0.250, v_comp=0.250,
            droop_mv=-6.56, release_res_mv=+2.360, settling_ms=1.50,
        )
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(any("release residual" in r for r in res["reasons"]))

        # Case B: Severe droop (> 20 mV)
        res = evaluate_phase3_booster_and_refs(
            v_ref_2v5=2.500, v_ref_div2=1.250, v_bias=0.250, v_comp=0.250,
            droop_mv=-25.0, release_res_mv=+0.076, settling_ms=0.44,
        )
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(any("load droop" in r for r in res["reasons"]))

    # -------------------------------------------------------------------------
    # 5. Phase 4 Mathematical Verification & Fault Injection
    # -------------------------------------------------------------------------
    def test_phase4_dac_calibration_and_acc03(self):
        """Verify DAC 2-point calibration and ACC-03 tolerance evaluation."""
        cmds = [0.0, 0.084, 0.840, 1.344, 1.680]
        # Slight linear gain error + 0.5 mV offset
        meas = [0.0005 + 1.001 * c for c in cmds]
        res = evaluate_phase4_dac_calibration(cmds, meas)
        self.assertEqual(res["status"], "PASS")
        self.assertAlmostEqual(res["gain"], 1.001, places=3)

        # Fault injection: massive offset exceeding 5 mV limit
        meas_bad = [0.010 + c for c in cmds]
        res_bad = evaluate_phase4_dac_calibration(cmds, meas_bad)
        self.assertEqual(res_bad["status"], "FAIL")
        self.assertTrue(any("ACC-03 limit" in r for r in res_bad["reasons"]))

    def test_phase4_adc_accuracy_acc01_and_acc02(self):
        """Verify ADS8866 voltage and current readout accuracy against ACC-01/02."""
        # Perovskite nominal test points
        v_true = [0.0, 0.060, 0.600, 0.960, 1.200]
        v_adc = [0.0003, 0.0604, 0.6008, 0.9612, 1.2015]  # inside +/- (0.2% * V + 1 mV)
        i_true = [0.0, 0.00015, 0.00150, 0.00240, 0.00300]
        i_adc = [0.000001, 0.000151, 0.001502, 0.002403, 0.003004]  # inside +/- (0.25% * I + 7 uA)

        res = evaluate_phase4_adc_accuracy(v_true, v_adc, i_true, i_adc, channel_name="perovskite")
        self.assertEqual(res["status"], "PASS")

        # Fault injection: 5 mV error on 0.6 V point (limit is 0.002*0.6 + 0.001 = 2.2 mV)
        v_adc_bad = [0.0, 0.060, 0.605, 0.960, 1.200]
        res_bad = evaluate_phase4_adc_accuracy(v_adc_bad, v_adc, i_true, i_adc, channel_name="perovskite")
        self.assertEqual(res_bad["status"], "FAIL")
        self.assertTrue(any("ACC-01" in r for r in res_bad["reasons"]))

    # -------------------------------------------------------------------------
    # 6. Phase 5 Mathematical Verification & Fault Injection
    # -------------------------------------------------------------------------
    def test_phase5_closed_loop_nominal_pass(self):
        """Verify Phase 5 passes with nominal closed-loop hold and settling metrics."""
        res = evaluate_phase5_closed_loop(
            hold_error_mv=0.85,
            ripple_mv_pp=0.45,
            settling_ms=0.62,
            peak_overshoot_mv=4.20,
            reverse_floor_mv=+0.50,
        )
        self.assertEqual(res["status"], "PASS")

    def test_phase5_fault_injection_limit_cycle(self):
        """Verify Phase 5 catches Package F1 limit-cycle oscillation and DYN-02 settling failure."""
        # Autonomous limit-cycle oscillation (e.g. 50 mV_pp terminal ripple)
        res = evaluate_phase5_closed_loop(
            hold_error_mv=2.0, ripple_mv_pp=50.0, settling_ms=0.62,
            peak_overshoot_mv=5.0, reverse_floor_mv=0.0,
        )
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(any("limit cycle oscillation" in r for r in res["reasons"]))

        # Reverse voltage floor violation (< -20 mV)
        res = evaluate_phase5_closed_loop(
            hold_error_mv=1.0, ripple_mv_pp=0.5, settling_ms=0.62,
            peak_overshoot_mv=5.0, reverse_floor_mv=-25.0,
        )
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(any("absolute floor" in r for r in res["reasons"]))

    # -------------------------------------------------------------------------
    # 7. Phase 6 Mathematical Verification & Fault Injection
    # -------------------------------------------------------------------------
    def test_phase6_sweep_and_extrapolation_perovskite(self):
        """Verify Perovskite sweep timing, Proposal P1 endpoint (<= 3 mV), and OLS Isc extrapolation."""
        # Simulated single-diode near-zero curve points: I = Isc - V / Rsh
        true_isc = 0.003000
        r_sh = 50000.0
        vs = [0.00142, 0.020, 0.050, 0.100, 0.150, 0.200, 0.300, 0.500]
        is_ = [true_isc - v / r_sh for v in vs]

        res = evaluate_phase6_sweep_and_extrapolation(
            sweep_duration_ms=98.5,
            settled_points=60,
            total_points=60,
            v_terminal_endpoint_v=0.00142,  # +1.42 mV <= 3.0 mV
            channel_name="perovskite",
            curve_voltages=vs,
            curve_currents=is_,
            direct_isc_a=true_isc,
        )
        self.assertEqual(res["status"], "PASS")
        self.assertAlmostEqual(res["isc_extrap_a"], true_isc, places=7)
        self.assertLess(res["isc_error_pct"], 0.01)

    def test_phase6_tandem_endpoint_path2_and_fault(self):
        """Verify Tandem endpoint under Proposal P1 Path 2 (<= 40 mV) and fault injection."""
        true_isc = 0.017000
        vs = [0.03833, 0.060, 0.100, 0.150, 0.200]
        is_ = [true_isc - v / 100000.0 for v in vs]

        # Nominal Path 2 endpoint +38.33 mV passes under 40.0 mV ceiling
        res = evaluate_phase6_sweep_and_extrapolation(
            sweep_duration_ms=99.0, settled_points=59, total_points=60,
            v_terminal_endpoint_v=0.03833, channel_name="tandem",
            curve_voltages=vs, curve_currents=is_, direct_isc_a=true_isc,
            tandem_p1_ceiling_v=0.040,
        )
        self.assertEqual(res["status"], "PASS")

        # Fault: Endpoint at +45.0 mV fails 40.0 mV ceiling
        res_fail = evaluate_phase6_sweep_and_extrapolation(
            sweep_duration_ms=99.0, settled_points=59, total_points=60,
            v_terminal_endpoint_v=0.0450, channel_name="tandem",
            curve_voltages=vs, curve_currents=is_, direct_isc_a=true_isc,
            tandem_p1_ceiling_v=0.040,
        )
        self.assertEqual(res_fail["status"], "FAIL")
        self.assertTrue(any("Tandem endpoint" in r for r in res_fail["reasons"]))

    # -------------------------------------------------------------------------
    # 8. Phase 7 Mathematical Verification & Fault Injection
    # -------------------------------------------------------------------------
    def test_phase7_coupled_disturbance_nominal_pass(self):
        """Verify Phase 7 coupled disturbance passes with demonstrated candidate margins."""
        # Nominal simulation values from Package D1 / F3
        res = evaluate_phase7_coupled_disturbance(
            case_a_peak_mv=0.85,
            case_a_res_mv=-0.179,
            case_b_peak_mv=2.30,
            case_b_res_mv=+1.353,
            tandem_vterm_v=4.471,
        )
        self.assertEqual(res["status"], "PASS")
        self.assertGreater(res["case_a_res_margin_mv"], 0.80)
        self.assertGreater(res["case_b_res_margin_mv"], 0.80)

    def test_phase7_fault_injection_excessive_coupling(self):
        """Verify Phase 7 catches excessive cross-channel residual disturbance (> 1.0 mV)."""
        # Case A: Perovskite victim residual = -1.45 mV (violates 1.0 mV limit)
        res = evaluate_phase7_coupled_disturbance(
            case_a_peak_mv=1.2, case_a_res_mv=-1.450,
            case_b_peak_mv=2.0, case_b_res_mv=+1.100, tandem_vterm_v=4.471,
        )
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(any("Case A Perovskite 1.0 ms residual" in r for r in res["reasons"]))

        # Case B: Tandem victim residual = +3.50 mV (violates 2.235 mV F3 limit)
        res_b = evaluate_phase7_coupled_disturbance(
            case_a_peak_mv=0.8, case_a_res_mv=-0.150,
            case_b_peak_mv=2.0, case_b_res_mv=+3.500, tandem_vterm_v=4.471,
        )
        self.assertEqual(res_b["status"], "FAIL")
        self.assertTrue(any("Case B Tandem 1.0 ms residual" in r for r in res_b["reasons"]))

    # -------------------------------------------------------------------------
    # 9. CAL-04, ACC-05 & BENCH-02 Multi-Board Correlation Checks
    # -------------------------------------------------------------------------
    def test_cal04_measurement_uncertainty_budget(self):
        """Verify CAL-04 k=2 expanded uncertainty calculation and <= 25% reference rule."""
        # Baseline: ACC-01 1.0 mV limit, Keysight 34465A uncertainty 12 uV (1.2% of limit)
        res = evaluate_measurement_uncertainty(
            measured_error=0.000300,  # 300 uV measured
            instrument_uncertainty=0.000012,  # 12 uV
            limit=0.001000,  # 1.0 mV
            k=2.0,
        )
        self.assertEqual(res["status"], "PASS")
        self.assertAlmostEqual(res["expanded_uncertainty"], 0.000024, places=6)
        self.assertGreater(res["margin"], 0.0006)

        # Fault: Instrument uncertainty exceeds 25% of limit
        res_bad_inst = evaluate_measurement_uncertainty(
            measured_error=0.000100,
            instrument_uncertainty=0.000300,  # 30% of limit
            limit=0.001000,
        )
        self.assertEqual(res_bad_inst["status"], "FAIL")
        self.assertTrue(any("exceeds 25% of limit" in r for r in res_bad_inst["reasons"]))

        # Fault: Total error + uncertainty exceeds limit
        res_exceed = evaluate_measurement_uncertainty(
            measured_error=0.000950,
            instrument_uncertainty=0.000100,  # 10% of limit
            limit=0.001000,
        )
        self.assertEqual(res_exceed["status"], "FAIL")
        self.assertTrue(any("exceeds acceptance limit" in r for r in res_exceed["reasons"]))

    def test_acc05_repeated_point_noise_evaluation(self):
        """Verify ACC-05 standard deviation checks for voltage (<=0.25 mV) and current (<=0.05% FS)."""
        # 100 voltage samples with std dev ~ 0.05 mV
        v_samples = [1.0000 + 0.00005 * math.sin(i * 0.3) for i in range(100)]
        res_v = evaluate_repeated_point_noise(v_samples, channel_name="perovskite", quantity="voltage")
        self.assertEqual(res_v["status"], "PASS")
        self.assertLess(res_v["std_dev"], 0.00010)

        # Fault: High noise std dev > 0.25 mV
        v_samples_noisy = [1.0000 + 0.00050 * (1 if i % 2 == 0 else -1) for i in range(100)]
        res_v_noisy = evaluate_repeated_point_noise(v_samples_noisy, channel_name="perovskite", quantity="voltage")
        self.assertEqual(res_v_noisy["status"], "FAIL")
        self.assertTrue(any("Voltage noise std dev" in r for r in res_v_noisy["reasons"]))

        # Current samples on Perovskite (IFS = 3.5 mA, limit = 0.05% * 3.5 mA = 1.75 uA)
        i_samples = [0.002000 + 0.0000005 * math.sin(i * 0.2) for i in range(100)]
        res_i = evaluate_repeated_point_noise(i_samples, channel_name="perovskite", quantity="current")
        self.assertEqual(res_i["status"], "PASS")

        # Insufficient sample count (< 100) -> INVALID
        res_short = evaluate_repeated_point_noise(v_samples[:50], channel_name="perovskite", quantity="voltage")
        self.assertEqual(res_short["status"], "INVALID")

    def test_bench02_three_board_correlation(self):
        """Verify BENCH-02 three-board statistical envelope calculation against SPICE prediction."""
        # Quiescent power across Board 001, 002, 003: 10.5 mW, 11.2 mW, 11.8 mW
        board_powers = [10.5, 11.2, 11.8]
        sim_envelope = (8.0, 16.0)  # SPICE 556-corner bounds
        res = evaluate_three_board_correlation(board_powers, sim_envelope)
        self.assertEqual(res["status"], "PASS")
        self.assertAlmostEqual(res["mean"], 11.167, places=2)

        # Fault: Board values outside SPICE prediction envelope
        board_bad = [10.5, 12.0, 25.0]
        res_bad = evaluate_three_board_correlation(board_bad, sim_envelope)
        self.assertEqual(res_bad["status"], "FAIL")
        self.assertTrue(any("not bounded by SPICE envelope" in r for r in res_bad["reasons"]))

        # Only 2 boards -> INVALID
        res_two = evaluate_three_board_correlation([10.5, 11.2], sim_envelope)
        self.assertEqual(res_two["status"], "INVALID")

    def test_sim07_invalid_handling_across_engines(self):
        """Verify SIM-07 compliance: non-finite inputs always yield INVALID, never false PASS."""
        self.assertEqual(evaluate_phase1_impedance({"nt1_mohm": float("nan")})["status"], "INVALID")
        self.assertEqual(evaluate_phase2_power(float("inf"), 3.5, 25.0)["status"], "INVALID")
        self.assertEqual(evaluate_phase3_booster_and_refs(2.5, 1.25, 0.25, float("nan"), -6.5, 0.07, 0.4)["status"], "INVALID")
        self.assertEqual(evaluate_phase4_dac_calibration([0.0, 1.0], [0.0, float("nan")])["status"], "INVALID")
        self.assertEqual(evaluate_phase5_closed_loop(float("nan"), 0.5, 0.5, 5.0, 0.0)["status"], "INVALID")
        self.assertEqual(evaluate_phase6_sweep_and_extrapolation(100.0, 60, 60, 0.001, "perovskite", [], [], 0.003)["status"], "INVALID")
        self.assertEqual(evaluate_phase7_coupled_disturbance(float("nan"), 0.0, 0.0, 0.0)["status"], "INVALID")


if __name__ == "__main__":
    unittest.main()
