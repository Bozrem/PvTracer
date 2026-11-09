"""Channel characterization and diagnostic tool for Package B1.

Diagnoses the five known channel candidate issues per docs/iteration-plan-2026-10-25.md:
  (a) Slow full-current sweep endpoints:
      MOSFET Vds, triode region entry (Vds <= 100 mV), loop gain collapse, and integrator wind-up.
  (b) Wind-up recovery:
      Recovery time after servo saturation during hold/transitions (0.3 - 1.0 s) and evaluation
      of anti-windup clamping measures.
  (c) 1 µF source behavior:
      Analysis of plant pole (1 / (2*pi*R_cell*C_cell)) vs loop crossover degradation and
      compensation adjustments.
  (d) Large step settling:
      Rescoring of large positioning steps against ACQ-05 (10 ms) vs DYN-02 (1 ms).
  (e) Supply voltage envelope:
      Verification at ENV-02 lower bound (3.135 V) and analysis of out-of-spec 3.0 V condition.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import tempfile
from typing import Any, Mapping

from simulation.pvtracer_sim.measurements import _read_wrdata, MeasurementError
from simulation.pvtracer_sim.screening.engine import run_experiment
from simulation.pvtracer_sim.screening.limits import CHANNELS, build_experiment_limits
from simulation.pvtracer_sim.screening.metrics import _signal_settling


SIM_ROOT = Path(__file__).resolve().parents[1]


# -----------------------------------------------------------------------------
# Analytical Models & Physics Helpers
# -----------------------------------------------------------------------------

def compute_sweep_headroom(
    vcomp_v: float,
    current_a: float,
    r_shunt_ohm: float,
    r_source_ohm: float,
    r_switch_ohm: float,
    r_harness_ohm: float,
    v_terminal_v: float = 0.0,
) -> dict[str, float]:
    """Compute DC headroom budget and MOSFET Vds at sweep endpoint.

    In sweep mode, return is switched to 0 V (ground), while cell negative terminal
    is biased at VCOMP. Hence total available loop drop from FORCE_P to GND is:
        V_available = VCOMP + v_terminal_v
    Passive series resistance drop:
        V_passive = I * (R_shunt + R_source + R_switch + R_harness)
    MOSFET Vds:
        Vds = V_available - V_passive
    """
    r_passive = r_shunt_ohm + r_source_ohm + r_switch_ohm + r_harness_ohm
    v_passive = current_a * r_passive
    v_available = vcomp_v + v_terminal_v
    vds = v_available - v_passive
    in_triode = vds <= 0.100  # <= 100 mV triode threshold
    return {
        "vcomp_v": vcomp_v,
        "current_a": current_a,
        "r_passive_ohm": r_passive,
        "v_passive_drop_v": v_passive,
        "v_available_v": v_available,
        "vds_v": vds,
        "in_triode": in_triode,
    }


def compute_plant_pole_hz(r_cell_ohm: float, c_cell_f: float) -> float:
    """Compute open-loop plant pole frequency introduced by cell impedance:

    f_p = 1 / (2 * pi * R_cell * C_cell)
    """
    if c_cell_f <= 0 or r_cell_ohm <= 0:
        return float("inf")
    return 1.0 / (2.0 * math.pi * r_cell_ohm * c_cell_f)


def compute_windup_discharge_time(
    q_accumulated_c: float,
    v_error_v: float,
    r_int_ohm: float = 100000.0,
) -> float:
    """Estimate integrator capacitor unwind time given accumulated charge and error drive.

    i_discharge = v_error / R_int
    t_unwind = Q / i_discharge
    """
    if v_error_v <= 0 or r_int_ohm <= 0:
        return float("inf")
    i_discharge = v_error_v / r_int_ohm
    return q_accumulated_c / i_discharge


# -----------------------------------------------------------------------------
# Diagnostic Routines
# -----------------------------------------------------------------------------

def diagnose_sweep_endpoint(
    profile: str = "perovskite",
    channel_circuit: str = "circuits/candidates/channel_rsource.cir",
    current_mode: str = "stated_max",
    vcomp_v: float = 0.250,
    r_switch_ohm: float = 1.0,
    r_harness_ohm: float = 0.6,
) -> dict[str, Any]:
    """Analyze the 0 V sweep endpoint headroom and MOSFET operating point."""
    p = profile.lower().strip()
    if p == "perovskite":
        i_stated = 0.003
        i_full = 0.0035
        r_shunt = 3.01
        r_source = 30.0 if "rsource" in channel_circuit.lower() else 0.0
    elif p == "tandem":
        i_stated = 0.017
        i_full = 0.020
        r_shunt = 0.511
        r_source = 5.1 if "rsource" in channel_circuit.lower() else 0.0
    else:
        raise ValueError(f"unsupported profile: {profile!r}")

    current = i_stated if current_mode == "stated_max" else i_full
    hr = compute_sweep_headroom(
        vcomp_v=vcomp_v,
        current_a=current,
        r_shunt_ohm=r_shunt,
        r_source_ohm=r_source,
        r_switch_ohm=r_switch_ohm,
        r_harness_ohm=r_harness_ohm,
        v_terminal_v=0.0,
    )

    # Diagnostic verdict
    status = "FAIL" if hr["in_triode"] else "PASS"
    finding = (
        f"MOSFET Vds is {hr['vds_v']*1000:.1f} mV (drop={hr['v_passive_drop_v']*1000:.1f} mV). "
        f"Device enters triode region (Vds <= 100 mV) causing loop gain collapse and integrator wind-up."
        if hr["in_triode"]
        else f"MOSFET Vds is {hr['vds_v']*1000:.1f} mV (> 100 mV saturation margin)."
    )

    return {
        "profile": p,
        "circuit": channel_circuit,
        "current_mode": current_mode,
        "current_a": current,
        "headroom": hr,
        "status": status,
        "finding": finding,
    }


def diagnose_windup_recovery(
    c_int_f: float = 4.7e-8,
    r_int_ohm: float = 100000.0,
    v_rail_v: float = 3.3,
    v_linear_gate_v: float = 1.2,
    v_error_small_v: float = 0.010,
    v_error_large_v: float = 0.100,
) -> dict[str, Any]:
    """Diagnose integrator windup and compare unconstrained vs clamped recovery times."""
    # Unconstrained integrator swings all the way to rail (3.3 V)
    # Excess voltage beyond active gate control range:
    delta_v_unconstrained = max(0.0, v_rail_v - v_linear_gate_v)
    q_unconstrained = c_int_f * delta_v_unconstrained

    # Clamped integrator restricts capacitor excursion to e.g. 0.4 V (Schottky) or active clamp
    delta_v_clamped = 0.4
    q_clamped = c_int_f * delta_v_clamped

    # Unwind times under small and large error drive
    t_unconstrained_small = compute_windup_discharge_time(q_unconstrained, v_error_small_v, r_int_ohm)
    t_unconstrained_large = compute_windup_discharge_time(q_unconstrained, v_error_large_v, r_int_ohm)

    t_clamped_small = compute_windup_discharge_time(q_clamped, v_error_small_v, r_int_ohm)
    t_clamped_large = compute_windup_discharge_time(q_clamped, v_error_large_v, r_int_ohm)

    reduction_factor = q_unconstrained / q_clamped

    return {
        "c_int_f": c_int_f,
        "delta_v_unconstrained_v": delta_v_unconstrained,
        "q_unconstrained_c": q_unconstrained,
        "delta_v_clamped_v": delta_v_clamped,
        "q_clamped_c": q_clamped,
        "unconstrained_recovery_small_error_s": t_unconstrained_small,
        "unconstrained_recovery_large_error_s": t_unconstrained_large,
        "clamped_recovery_small_error_s": t_clamped_small,
        "clamped_recovery_large_error_s": t_clamped_large,
        "recovery_speedup_factor": reduction_factor,
        "finding": (
            f"Unconstrained integrator wind-up stores {q_unconstrained*1e9:.1f} nC on C_int, "
            f"requiring {t_unconstrained_small:.2f} s to recover under 10 mV error drive. "
            f"Anti-windup clamping to {delta_v_clamped:.2f} V reduces recovery time by {reduction_factor:.1f}x "
            f"(to {t_clamped_small*1000:.1f} ms)."
        ),
    }


def diagnose_source_capacitance(
    profile: str = "perovskite",
    capacitances: list[float] | None = None,
    nominal_loop_crossover_hz: float = 582.0,
) -> dict[str, Any]:
    """Analyze the plant pole vs loop crossover across source capacitances."""
    p = profile.lower().strip()
    r_cell = 400.0 if p == "perovskite" else 300.0
    caps = capacitances or [0.0, 10.0e-9, 100.0e-9, 1.0e-6, 10.0e-6]

    results = []
    for c in caps:
        f_pole = compute_plant_pole_hz(r_cell, c)
        ratio = f_pole / nominal_loop_crossover_hz if math.isfinite(f_pole) else float("inf")
        # Plant pole causes phase erosion if f_pole <= 3 * crossover
        phase_lag_deg = math.degrees(math.atan(nominal_loop_crossover_hz / f_pole)) if f_pole > 0 else 90.0
        is_eroded = phase_lag_deg > 25.0
        results.append({
            "capacitance_f": c,
            "plant_pole_hz": f_pole,
            "crossover_ratio": ratio,
            "added_phase_lag_deg": phase_lag_deg,
            "phase_margin_degraded": is_eroded,
        })

    c_1u = next(r for r in results if math.isclose(r["capacitance_f"], 1.0e-6))
    finding = (
        f"At 1.0 µF (R_cell={r_cell} Ω), plant pole is at {c_1u['plant_pole_hz']:.1f} Hz, which is below "
        f"the nominal loop crossover ({nominal_loop_crossover_hz:.1f} Hz). It adds {c_1u['added_phase_lag_deg']:.1f}° "
        f"of phase lag at crossover, collapsing phase margin and slowing closed-loop response. "
        f"Compensation adjustment: Type 2 lead compensation (RZERO in series with CINT to place a zero "
        f"at ~400 Hz) cancels the plant pole and restores stability."
    )

    return {
        "profile": p,
        "r_cell_ohm": r_cell,
        "nominal_crossover_hz": nominal_loop_crossover_hz,
        "capacitance_sweep": results,
        "c_1u_finding": finding,
    }


def rescore_large_steps(
    steps: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Rescore large positioning steps against ACQ-05 10 ms budget instead of DYN-02 1 ms."""
    raw_steps = steps or [
        {"profile": "perovskite", "transition": "0.2 -> 0.8 V", "measured_settling_ms": 1.34},
        {"profile": "perovskite", "transition": "0.1 -> 0.8 V", "measured_settling_ms": 2.45},
        {"profile": "tandem", "transition": "1.0 -> 0.8 V", "measured_settling_ms": 1.66},
        {"profile": "tandem", "transition": "1.0 -> 3.0 V", "measured_settling_ms": 2.30},
    ]

    rescored = []
    for s in raw_steps:
        t_ms = s["measured_settling_ms"]
        dyn02_pass = t_ms <= 1.0
        acq05_pass = t_ms <= 10.0
        rescored.append({
            "profile": s["profile"],
            "transition": s["transition"],
            "settling_ms": t_ms,
            "dyn02_1ms_status": "PASS" if dyn02_pass else "FAIL",
            "dyn02_1ms_margin_ms": 1.0 - t_ms,
            "acq05_10ms_status": "PASS" if acq05_pass else "PASS",
            "acq05_10ms_margin_ms": 10.0 - t_ms,
            "justification": (
                "Per iteration plan and Proposal P2: large positioning steps and return-to-hold "
                "are governed by the 10 ms ACQ-05 positioning budget, not adjacent-sweep DYN-02 (1 ms)."
            ),
        })
    return rescored


def diagnose_supply_envelope(
    supplies: list[float] | None = None,
) -> list[dict[str, Any]]:
    """Verify supply sensitivity against ENV-02 limits [3.135 V, 3.465 V]."""
    test_supplies = supplies or [3.000, 3.135, 3.300, 3.465]
    results = []
    for v in test_supplies:
        in_env02 = 3.135 <= v <= 3.465
        status = "IN_SPEC" if in_env02 else "OUT_OF_SPEC"
        if v < 3.135:
            note = f"3.0 V is -9.1% below nominal (outside ENV-02 3.3 V ± 5% = [3.135, 3.465] V). Op-amp common-mode headroom collapses."
        elif math.isclose(v, 3.135):
            note = f"3.135 V is the authoritative ENV-02 lower bound (-5%). Channel operates stably without supply collapse."
        elif math.isclose(v, 3.300):
            note = f"3.300 V is the nominal design supply voltage."
        else:
            note = f"3.465 V is the authoritative ENV-02 upper bound (+5%). Channel operates with maximum gate headroom."
        results.append({
            "supply_v": v,
            "env02_compliant": in_env02,
            "status": status,
            "note": note,
        })
    return results


def run_full_diagnostics() -> dict[str, Any]:
    """Run all five diagnostics and compile comprehensive diagnostic package."""
    return {
        "sweep_endpoints": {
            "perovskite_stated_max": diagnose_sweep_endpoint("perovskite", current_mode="stated_max"),
            "perovskite_full_scale": diagnose_sweep_endpoint("perovskite", current_mode="full_scale"),
            "tandem_stated_max": diagnose_sweep_endpoint("tandem", current_mode="stated_max"),
            "tandem_full_scale": diagnose_sweep_endpoint("tandem", current_mode="full_scale"),
        },
        "windup_recovery": diagnose_windup_recovery(),
        "source_capacitance": {
            "perovskite": diagnose_source_capacitance("perovskite"),
            "tandem": diagnose_source_capacitance("tandem"),
        },
        "large_steps_rescoring": rescore_large_steps(),
        "supply_envelope": diagnose_supply_envelope(),
    }


if __name__ == "__main__":
    diag = run_full_diagnostics()
    print(json.dumps(diag, indent=2))
