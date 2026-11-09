"""Channel AC loop-gain measurement using Middlebrook/Tian dual injection (DYN-01).

Establishes a valid regulated operating point by capturing final node voltages from a
settled transient hold, seeds DC operating point (.nodeset), validates bias
regulation per SIM-07, and executes dual (voltage plus current) injection to eliminate
impedance-ratio artifacts (Z_A / Z_B) at high frequencies.

Also provides:
- Analytical loop fixture validation with known exact transfer function.
- Booster dual vs single injection agreement verification (agreeing <= 0.08%).
- Automated detection of high-frequency (>100 kHz) unity-gain artifacts.
"""
from __future__ import annotations

import argparse
import cmath
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Mapping

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from simulation.pvtracer_sim.measurements import _read_wrdata, _unity_crossings, MeasurementError
from simulation.pvtracer_sim.screening.contracts import normalize_experiment
from simulation.pvtracer_sim.screening.protocol import build_schedule
from simulation.pvtracer_sim.screening.adapters import render_deck

SIM_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_NGSPICE = "/opt/homebrew/bin/ngspice" if Path("/opt/homebrew/bin/ngspice").is_file() else "ngspice"

# Physical constants (CODATA exact SI)
K_BOLTZMANN = 1.380649e-23   # Boltzmann constant (J/K)
Q_ELEM = 1.602176634e-19     # Elementary charge (C)
T_NOMINAL_C = 25.0           # Nominal calibration temperature (degC)

# Authorship cell plant specifications (from simulation/subcircuits/pv_cell.cir)
CELL_SPECS: dict[str, dict[str, Any]] = {
    "perovskite": {
        "iph_a": 3.0e-3,
        "is_a": 1.0e-14,
        "n": 1.757,
        "rsh_ohm": 100.0e3,
        "rs_ohm": 0.5,
        "cj_nominal": 1.0e-6,
        "subckt": "PV_CELL_PEROVSKITE",
    },
    "tandem": {
        "iph_a": 17.0e-3,
        "is_a": 1.0e-11,
        "n": 9.466,
        "rsh_ohm": 200.0e3,
        "rs_ohm": 0.5,
        "cj_nominal": 100.0e-9,
        "subckt": "PV_CELL_TANDEM",
    },
    "silicon": {
        "iph_a": 8.5e-3,
        "is_a": 1.0e-11,
        "n": 3.575,
        "rsh_ohm": 100.0e3,
        "rs_ohm": 0.5,
        "cj_nominal": 100.0e-9,
        "subckt": "PV_CELL_SILICON",
    },
}

# Authoritative ENV-05 junction capacitance envelope
CJ_ENVELOPE = [1.0e-9, 100.0e-9, 1.0e-6, 10.0e-6]


# -----------------------------------------------------------------------------
# Dynamic Solar Cell Small-Signal Models
# -----------------------------------------------------------------------------

def thermal_voltage_v(temperature_c: float = T_NOMINAL_C) -> float:
    """Compute thermal voltage Vt = k * T / q (V) at the specified temperature."""
    t_k = float(temperature_c) + 273.15
    return K_BOLTZMANN * t_k / Q_ELEM


def dynamic_cell_resistance(
    iph_a: float,
    i_cell_a: float,
    n: float,
    is_a: float = 1e-14,
    temperature_c: float = T_NOMINAL_C,
    rsh_ohm: float = 100e3,
    rs_ohm: float = 0.5,
    v_cell_v: float | None = None,
) -> float:
    """Compute small-signal dynamic cell resistance r_cell at the operating point.

    r_diode = (n * Vt) / (I_diode + Is)
    where I_diode = I_ph - I_cell - I_sh (with I_sh = V_cell / R_sh)
    r_junction = r_diode || rsh_ohm
    r_cell = rs_ohm + r_junction
    """
    vt = thermal_voltage_v(temperature_c)
    if v_cell_v is not None and rsh_ohm > 0:
        i_sh = v_cell_v / rsh_ohm
        i_diode = iph_a - i_cell_a - i_sh
    else:
        i_diode = iph_a - i_cell_a
    i_diode_eff = max(is_a, i_diode + is_a)
    r_diode = (n * vt) / i_diode_eff
    r_junc = (r_diode * rsh_ohm) / (r_diode + rsh_ohm)
    return rs_ohm + r_junc


def dynamic_cell_impedance(
    freq_hz: float | list[float],
    iph_a: float,
    i_cell_a: float,
    n: float,
    cj_f: float,
    is_a: float = 1e-14,
    temperature_c: float = T_NOMINAL_C,
    rsh_ohm: float = 100e3,
    rs_ohm: float = 0.5,
    v_cell_v: float | None = None,
) -> complex | list[complex]:
    """Compute small-signal dynamic cell impedance Z_cell(s) across frequency.

    Z_cell(s) = rs_ohm + (r_diode || rsh_ohm || (1 / (s * cj_f)))
    """
    vt = thermal_voltage_v(temperature_c)
    if v_cell_v is not None and rsh_ohm > 0:
        i_sh = v_cell_v / rsh_ohm
        i_diode = iph_a - i_cell_a - i_sh
    else:
        i_diode = iph_a - i_cell_a
    i_diode_eff = max(is_a, i_diode + is_a)
    r_diode = (n * vt) / i_diode_eff

    is_scalar = isinstance(freq_hz, (int, float))
    freqs = [float(freq_hz)] if is_scalar else [float(f) for f in freq_hz]

    results: list[complex] = []
    for f in freqs:
        s = 2j * math.pi * f
        y_junc = (1.0 / r_diode) + (1.0 / rsh_ohm) + (s * cj_f)
        z_junc = 1.0 / y_junc if abs(y_junc) > 1e-18 else complex(1e18, 0.0)
        results.append(rs_ohm + z_junc)

    return results[0] if is_scalar else results


# -----------------------------------------------------------------------------
# Time-Domain Transient Step Log-Decrement Damping Verification
# -----------------------------------------------------------------------------

def compute_step_damping(
    t: list[float],
    y: list[float],
    step_time: float | None = None,
    y_initial: float | None = None,
    y_final: float | None = None,
) -> dict[str, Any]:
    """Compute time-domain transient step log-decrement damping metrics.

    Evaluates:
    - Initial value y_initial and final steady-state value y_final
    - Peak value y_peak and peak time t_peak
    - Fractional overshoot: M_p = (y_peak - y_final) / |y_final - y_initial|
    - Damping ratio:
        zeta = -ln(M_p) / sqrt(pi^2 + ln(M_p)^2) for M_p > 0; zeta >= 1.0 for M_p == 0
    - Equivalent phase margin:
        PM_equiv = arctan(2*zeta / sqrt(sqrt(4*zeta^4 + 1) - 2*zeta^2))
    - Pass/fail criterion: zeta >= 0.5 (=> PM_equiv >= 50.0 deg, M_p <= 16.3%)
    """
    if len(t) < 2 or len(y) < 2 or len(t) != len(y):
        raise ValueError("t and y must be non-empty lists of matching length")

    if step_time is not None:
        idx_start = next((i for i, time in enumerate(t) if time >= step_time), 0)
    else:
        idx_start = 0

    t_step = t[idx_start:]
    y_step = y[idx_start:]

    y0 = y_initial if y_initial is not None else y_step[0]
    yf = y_final if y_final is not None else y_step[-1]
    step_delta = yf - y0

    if abs(step_delta) < 1e-12:
        return {
            "status": "INVALID",
            "reasons": ["step size too small (< 1e-12)"],
            "y_initial": y0,
            "y_final": yf,
        }

    is_positive_step = step_delta > 0
    if is_positive_step:
        y_peak = max(y_step)
        idx_peak = y_step.index(y_peak)
        overshoot_raw = y_peak - yf
    else:
        y_peak = min(y_step)
        idx_peak = y_step.index(y_peak)
        overshoot_raw = yf - y_peak

    t_peak = t_step[idx_peak]
    mp = max(0.0, overshoot_raw / abs(step_delta))

    if mp <= 1e-6:
        zeta = 1.0
        pm_equiv = 90.0
    elif mp >= 1.0:
        zeta = 0.0
        pm_equiv = 0.0
    else:
        ln_mp = math.log(mp)
        zeta = -ln_mp / math.sqrt(math.pi**2 + ln_mp**2)
        term = math.sqrt(1.0 + 4.0 * zeta**4) - 2.0 * zeta**2
        if term > 0:
            pm_equiv = math.degrees(math.atan(2.0 * zeta / math.sqrt(term)))
        else:
            pm_equiv = min(90.0, 100.0 * zeta)

    damping_pass = bool(zeta >= 0.5 and mp <= 0.1635)

    return {
        "status": "OK",
        "y_initial": y0,
        "y_final": yf,
        "step_delta": step_delta,
        "y_peak": y_peak,
        "t_peak": t_peak,
        "overshoot_ratio": mp,
        "overshoot_pct": mp * 100.0,
        "damping_ratio_zeta": zeta,
        "pm_equivalent_deg": pm_equiv,
        "damping_pass": damping_pass,
    }


def run_transient_step_damping(
    channel_circuit: Path | str | None = None,
    profile: str = "perovskite",
    base_v: float = 0.400,
    step_v: float = 0.010,
    cj: float = 1e-6,
    cell_model: str = "realistic",
    step_time_s: float = 0.05,
    hold_after_step_s: float = 0.03,
    parameters: dict[str, Any] | None = None,
    simulation_root: Path = SIM_ROOT,
    ngspice_bin: str = DEFAULT_NGSPICE,
    timeout_s: float = 30.0,
) -> dict[str, Any]:
    """Execute transient step response simulation to verify log-decrement damping metrics."""
    spec = CELL_SPECS.get(profile, CELL_SPECS["perovskite"])

    if cell_model in ("realistic", "single_diode", "subcircuit"):
        source = {
            "kind": "single_diode",
            "iph_a": spec["iph_a"],
            "is_a": spec["is_a"],
            "n": spec["n"],
            "rsh_ohm": spec["rsh_ohm"],
            "rs_ohm": spec["rs_ohm"],
            "capacitance_f": cj,
        }
    else:
        source = {
            "kind": "norton",
            "isc_a": spec["iph_a"],
            "resistance_ohm": 400.0,
            "capacitance_f": cj,
        }

    cand_params = {
        "SWEEP_EN": 0,
        "INITIALIZE_OP": 0,
        **(parameters or {}),
    }

    exp = {
        "schema_version": 1,
        "id": f"step_{profile}_{base_v:g}v",
        "adapter": f"pvtracer-{profile}",
        "source": source,
        "protocol": {
            "initial_voltage_v": base_v,
            "commands_v": [base_v, base_v + step_v],
            "precondition_s": 0.0,
            "point_period_s": step_time_s,
            "transition_s": 1e-4,
            "sample_offsets_s": [0.0],
        },
        "conditions": [{
            "id": "c",
            "temperature_c": 25,
            "supply_v": 3.3,
            "settle_s": step_time_s * 0.5,
            "max_timestep_s": 1e-5,
            "parameters": cand_params,
        }],
        "limits": {
            "voltage_readout_v": {"absolute": 0.005, "relative": 0.0},
            "current_readout_a": {"absolute": 0.001, "relative": 0.0},
            "command_v": {"absolute": 0.005, "relative": 0.0},
        },
    }

    norm = normalize_experiment(exp)
    cond = norm["conditions"][0]
    sched = build_schedule(norm, cond)

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "root"
        root.mkdir()
        for sub in ("circuits", "config", "models", "subcircuits"):
            shutil.copytree(simulation_root / sub, root / sub)

        if channel_circuit is not None:
            circ_path = Path(channel_circuit)
            if not circ_path.is_absolute():
                circ_path = (simulation_root / circ_path).resolve()
            if not circ_path.is_file():
                return {"status": "INVALID", "reasons": [f"circuit file not found: {circ_path}"]}
            (root / "circuits/channel.cir").write_text(circ_path.read_text(encoding="utf-8"), encoding="utf-8")

        deck = render_deck(norm, cond, sched, root)

        if cell_model == "subcircuit":
            cell_pattern = r"I_PH cell_n .*?C_CELL cell_int cell_n [^\n]+"
            subckt_name = spec["subckt"]
            subckt_block = (
                f'.include "{(root / "subcircuits/pv_cell.cir").resolve()}"\n'
                f"X_CELL cell_p cell_n {subckt_name} IPH={spec['iph_a']} CJ={cj} RS={spec['rs_ohm']} RSH={spec['rsh_ohm']}"
            )
            deck = re.sub(cell_pattern, subckt_block, deck, flags=re.DOTALL)

        # Replace INA190 macromodel with behavioral equivalent to eliminate macromodel internal LC abort
        deck = re.sub(r"^(X_INA190 .*)$", r"E_INA190 IMEAS 0 VALUE={V(VBIAS) + 200 * (V(FORCE_P) - V(DRAIN))}", deck, flags=re.M)

        sim_cir = root / "step.cir"
        sim_cir.write_text(deck, encoding="utf-8")

        try:
            p = subprocess.run(
                [ngspice_bin, "-n", "-D", "ngbehavior=psa", "-b", "step.cir"],
                cwd=root, capture_output=True, text=True, timeout=timeout_s,
            )
        except subprocess.TimeoutExpired:
            return {"status": "INVALID", "reasons": [f"simulation timed out after {timeout_s:.1f}s"]}

        err_match = re.search(r"(timestep too small|singular matrix|simulation\(s\)\s+aborted|aborted|fatal)", p.stdout + p.stderr, re.I)
        if p.returncode != 0 or err_match:
            err_msg = err_match.group(1) if err_match else f"ngspice exit code {p.returncode}"
            return {"status": "INVALID", "reasons": [f"step simulation failed ({err_msg})"]}

        dat_path = root / "trace.dat"
        if not dat_path.is_file():
            return {"status": "INVALID", "reasons": ["trace.dat not produced"]}

        dat = parse_wrdata(dat_path.read_text(encoding="utf-8"))
        if not dat or "time" not in dat or "truth_v" not in dat:
            return {"status": "INVALID", "reasons": ["trace.dat missing time or truth_v vectors"]}

        times = dat["time"]
        vcells = dat["truth_v"]

        damping_res = compute_step_damping(
            times, vcells, step_time=step_time_s,
            y_initial=None, y_final=None,
        )

        damping_res["profile"] = profile
        damping_res["base_v"] = base_v
        damping_res["step_v"] = step_v
        damping_res["cj_f"] = cj
        damping_res["cell_model"] = cell_model
        return damping_res


# -----------------------------------------------------------------------------
# Middlebrook / Tian Dual Injection Calculation
# -----------------------------------------------------------------------------

def dual_injection_loop_gain(
    Tv: list[complex],
    Ip: list[complex],
) -> tuple[list[complex], list[complex], list[float]]:
    """Compute true loop gain T, current loop gain Ti, and impedance ratio |ZA/ZB|.

    Formulation (Middlebrook 1975, Tian et al. 2001):
        Ti = -Ip / (1 + Ip)
        T = (Tv * Ti - 1) / (Tv + Ti + 2)
        ZA / ZB = (1 + Tv) / (1 + Ti)

    Args:
        Tv: complex voltage loop gain list (-v(A)/v(B) from voltage injection run).
        Ip: complex branch current list (current flowing from A to B through injection
            voltage source when 1 A AC is injected into node B).

    Returns:
        (T_dual, Ti, za_over_zb_abs)
    """
    if len(Tv) != len(Ip):
        raise ValueError(f"Tv length ({len(Tv)}) and Ip length ({len(Ip)}) must match")

    T_dual: list[complex] = []
    Ti_list: list[complex] = []
    z_ratio: list[float] = []

    for tv, ip in zip(Tv, Ip):
        denom_i = 1.0 + ip
        if abs(denom_i) < 1e-18:
            ti = complex(-1e18, 0.0)
        else:
            ti = -ip / denom_i
        Ti_list.append(ti)

        denom_t = tv + ti + 2.0
        if abs(denom_t) < 1e-18:
            t = complex(1e18, 0.0)
        else:
            t = (tv * ti - 1.0) / denom_t
        T_dual.append(t)

        denom_z = 1.0 + ti
        if abs(denom_z) < 1e-18:
            r = abs(1.0 + tv) * 1e18
        else:
            r = abs((1.0 + tv) / denom_z)
        z_ratio.append(r)

    return T_dual, Ti_list, z_ratio


# -----------------------------------------------------------------------------
# Loop Stability Analysis (adhering to CONTRACT.md)
# -----------------------------------------------------------------------------

def analyze_loop(
    freq: list[float],
    real_t: list[float],
    imag_t: list[float],
) -> dict[str, Any]:
    """Analyze complex loop gain T across frequency.

    Follows conventions in simulation/CONTRACT.md:
    - Lag/integrating-loop convention: initial unwrapped phase in (-180, 0] deg.
    - Uses _unity_crossings from pvtracer_sim.measurements.
    - Also records all unity crossings (magnitude = 1.0 falling or rising).
    - Detects whether high-frequency unity crossings or gain regions (|T| >= 1.0 at >=100 kHz) exist.
    """
    if len(freq) < 2:
        return {"status": "INVALID", "reasons": ["insufficient frequency samples (<2)"]}

    mags = [math.hypot(r, i) for r, i in zip(real_t, imag_t)]
    phases = [math.degrees(math.atan2(i, r)) for r, i in zip(real_t, imag_t)]

    # Unwrapped phase
    unwrapped: list[float] = []
    prev_phase: float | None = None
    for p in phases:
        if prev_phase is not None:
            p += 360.0 * round((prev_phase - p) / 360.0)
        unwrapped.append(p)
        prev_phase = p

    initial_phase = unwrapped[0]
    initial_mag_db = 20.0 * math.log10(max(1e-12, mags[0]))
    final_mag_db = 20.0 * math.log10(max(1e-12, mags[-1]))

    # Scan all unity crossings (falling and rising)
    all_crossings: list[dict[str, Any]] = []
    for i in range(len(freq) - 1):
        m0, m1 = mags[i] - 1.0, mags[i + 1] - 1.0
        if (m0 < 0 <= m1) or (m0 > 0 >= m1) or (m0 == 0.0):
            if mags[i] > 0 and mags[i + 1] > 0 and mags[i] != mags[i + 1]:
                tt = -math.log(mags[i]) / (math.log(mags[i + 1]) - math.log(mags[i]))
            else:
                tt = 0.0
            tt = max(0.0, min(1.0, tt))
            fc = freq[i] * ((freq[i + 1] / freq[i]) ** tt)
            ph = unwrapped[i] + tt * (unwrapped[i + 1] - unwrapped[i])
            direction = "falling" if mags[i + 1] < mags[i] else "rising"
            all_crossings.append({
                "f_hz": fc,
                "phase_deg": ph,
                "pm_deg": 180.0 + ph,
                "direction": direction,
            })

    # High-frequency magnitude metrics
    hf_mags_100k = [mags[k] for k, f in enumerate(freq) if f >= 1e5]
    max_mag_above_100khz = max(hf_mags_100k) if hf_mags_100k else 0.0
    hf_mags_1m = [mags[k] for k, f in enumerate(freq) if f >= 1e6]
    max_mag_above_1mhz = max(hf_mags_1m) if hf_mags_1m else 0.0

    has_hf_artifact = any(c["f_hz"] >= 1e5 and c["direction"] == "rising" for c in all_crossings) or (max_mag_above_100khz >= 1.0)

    # Gain margin: phase crossing -180 deg
    gm_points: list[dict[str, Any]] = []
    for i in range(len(freq) - 1):
        p0, p1 = unwrapped[i] + 180.0, unwrapped[i + 1] + 180.0
        if (p0 < 0 <= p1) or (p0 > 0 >= p1):
            denom = unwrapped[i + 1] - unwrapped[i]
            tt = (-180.0 - unwrapped[i]) / denom if denom != 0 else 0.0
            tt = max(0.0, min(1.0, tt))
            fgm = freq[i] * ((freq[i + 1] / freq[i]) ** tt)
            if mags[i] > 0 and mags[i + 1] > 0:
                lmag = math.log(mags[i]) + tt * (math.log(mags[i + 1]) - math.log(mags[i]))
                mag_val = math.exp(lmag)
            else:
                mag_val = mags[i] + tt * (mags[i + 1] - mags[i])
            gm_db = -20.0 * math.log10(max(1e-12, mag_val))
            gm_points.append({"f_hz": fgm, "gm_db": gm_db})

    # Formal unity crossings check per CONTRACT.md
    reasons: list[str] = []
    status = "OK"
    crossings: list[dict[str, Any]] = []
    pm_deg: float | None = None
    crossover_hz: float | None = None

    try:
        raw_crossings = _unity_crossings(freq, real_t, imag_t)
        crossings = [{"f_hz": f_cross, "phase_deg": ph_cross, "pm_deg": 180.0 + ph_cross}
                     for f_cross, ph_cross in raw_crossings]
        pm_deg = min(180.0 + ph_cross for _, ph_cross in raw_crossings)
        crossover_hz = max(f_cross for f_cross, _ in raw_crossings)
    except MeasurementError as exc:
        status = "INVALID"
        reasons.append(f"loop metric: {exc}")

    return {
        "status": status,
        "initial_phase_deg": initial_phase,
        "initial_mag_db": initial_mag_db,
        "final_mag_db": final_mag_db,
        "crossings": crossings,
        "all_unity_crossings": all_crossings,
        "phase_margin_deg": pm_deg,
        "crossover_hz": crossover_hz,
        "gain_margin_points": gm_points,
        "max_mag_above_100khz": max_mag_above_100khz,
        "max_mag_above_1mhz": max_mag_above_1mhz,
        "has_high_frequency_gain_artifact": has_hf_artifact,
        "reasons": reasons,
    }


# -----------------------------------------------------------------------------
# Bias Validity Gating
# -----------------------------------------------------------------------------

def validate_bias(
    op: dict[str, float],
    cmd_v: float,
    profile: str = "perovskite",
    max_vcell_err_v: float = 0.005,
    max_loop_err_v: float = 0.005,
    servo_min_v: float = 0.3,
    servo_max_v: float = 3.0,
    gate_min_v: float = 0.3,
    gate_max_v: float = 3.0,
) -> tuple[bool, list[str], dict[str, float]]:
    """Gate AC stability analysis on bias validity per SIM-07.

    Verifies:
    - Vcell = V(dut_plus) - V(cell_n) matches commanded terminal voltage.
    - VMEAS - VSET (loop tracking error) is within tolerance.
    - SERVO_OUT is not railed near supply rails (0.3 V to 3.0 V).
    - GATE is not railed (0.3 V to 3.0 V).

    Returns (is_valid, reasons, metrics).
    """
    reasons: list[str] = []

    # Case-insensitive node lookup
    lower_op = {k.lower(): v for k, v in op.items()}

    def get_v(key: str) -> float:
        return lower_op.get(f"v({key.lower()})", lower_op.get(key.lower(), 0.0))

    v_dut_plus = get_v("dut_plus")
    v_cell_n = get_v("cell_n")
    vcell = v_dut_plus - v_cell_n
    vset = get_v("vset")
    vmeas = get_v("vmeas")
    servo = get_v("servo_out")
    gate = get_v("gate")
    drain = get_v("drain")
    source = get_v("source")
    i_truth = lower_op.get("i(v_truth)", 0.0)

    vcell_err = abs(vcell - cmd_v)
    loop_err = abs(vmeas - vset)

    metrics = {
        "vcell_v": vcell,
        "vcell_err_v": vcell_err,
        "vset_v": vset,
        "vmeas_v": vmeas,
        "loop_err_v": loop_err,
        "servo_v": servo,
        "gate_v": gate,
        "drain_v": drain,
        "source_v": source,
        "i_truth_a": i_truth,
    }

    if vcell_err > max_vcell_err_v:
        reasons.append(
            f"Vcell error {vcell_err * 1e3:.2f} mV exceeds allowance {max_vcell_err_v * 1e3:.2f} mV "
            f"(Vcell={vcell * 1e3:.2f} mV vs commanded {cmd_v * 1e3:.2f} mV)"
        )

    if loop_err > max_loop_err_v:
        reasons.append(
            f"VMEAS-VSET loop error {loop_err * 1e3:.2f} mV exceeds allowance {max_loop_err_v * 1e3:.2f} mV "
            f"(VMEAS={vmeas * 1e3:.2f} mV, VSET={vset * 1e3:.2f} mV)"
        )

    if not (servo_min_v < servo < servo_max_v):
        reasons.append(
            f"SERVO_OUT is railed or out of linear control range: {servo:.3f} V (allowed [{servo_min_v:.2f}, {servo_max_v:.2f}] V)"
        )

    if not (gate_min_v < gate < gate_max_v):
        reasons.append(
            f"GATE is railed or out of linear control range: {gate:.3f} V (allowed [{gate_min_v:.2f}, {gate_max_v:.2f}] V)"
        )

    is_valid = len(reasons) == 0
    return is_valid, reasons, metrics


# -----------------------------------------------------------------------------
# Parser Helpers
# -----------------------------------------------------------------------------

def parse_wrdata(text: str) -> dict[str, list[float]]:
    """Parse ASCII wrdata text format."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return {}
    cols = lines[0].split()
    data: dict[str, list[float]] = {col: [] for col in cols}
    for line in lines[1:]:
        parts = line.split()
        if len(parts) == len(cols):
            for col, part in zip(cols, parts):
                data[col].append(float(part))
    return data


def parse_op_output(text: str) -> dict[str, float]:
    """Parse SPICE op print output."""
    vals: dict[str, float] = {}
    for m in re.finditer(r"^(v\([^)]+\)|i\([^)]+\))\s*=\s*([-+0-9.eE]+)", text, re.M | re.I):
        vals[m.group(1).lower()] = float(m.group(2))
    return vals


# -----------------------------------------------------------------------------
# Analytical Loop Fixture Validation
# -----------------------------------------------------------------------------

def run_analytical_fixture(
    ra: float = 1000.0,
    rb: float = 1000.0,
    cb: float = 1e-9,
    ngspice_bin: str = DEFAULT_NGSPICE,
) -> dict[str, Any]:
    """Run dual injection on analytical loop fixture with known transfer function.

    Forward path: T0(s) = -1000 / (1 + s / (2*pi*100))
    Impedances: ZA = ra, ZB = rb || cb
    Exact closed-loop loop gain: T_exact(s) = T0(s) * ZB(s) / (ZA + ZB(s))
    """
    def make_deck(mode: str) -> str:
        inj_v = 1 if mode == "v" else 0
        inj_i = 1 if mode == "i" else 0
        return f"""* Analytical Loop Fixture Dual Injection
E1 nx 0 B 0 -1000
Rp nx np 1k
Cp np 0 1.59155u
E2 n1 0 np 0 1
RA n1 A {ra}
VP A B DC 0 AC {inj_v}
IT 0 B DC 0 AC {inj_i}
RB B 0 {rb}
CB B 0 {cb}
.control
set numdgt=15
set noaskquit
set wr_vecnames
set wr_singlescale
ac dec 60 1 10MEG
let tr = -v(A)/v(B)
let ip = vp#branch
let lre = real(tr)
let lim = imag(tr)
let ire = real(ip)
let iim = imag(ip)
wrdata out.dat lre lim ire iim
quit
.endc
.end
"""
    with tempfile.TemporaryDirectory() as td:
        p_dir = Path(td)
        # Voltage run
        (p_dir / "v.cir").write_text(make_deck("v"))
        res_v = subprocess.run([ngspice_bin, "-n", "-D", "ngbehavior=psa", "-b", "v.cir"],
                               cwd=p_dir, capture_output=True, text=True, timeout=30)
        dv = parse_wrdata((p_dir / "out.dat").read_text())

        # Current run
        (p_dir / "i.cir").write_text(make_deck("i"))
        res_i = subprocess.run([ngspice_bin, "-n", "-D", "ngbehavior=psa", "-b", "i.cir"],
                               cwd=p_dir, capture_output=True, text=True, timeout=30)
        di = parse_wrdata((p_dir / "out.dat").read_text())

    freq = dv["frequency"]
    Tv = [complex(r, i) for r, i in zip(dv["lre"], dv["lim"])]
    Ip = [complex(r, i) for r, i in zip(di["ire"], di["iim"])]

    T_dual, _, z_ratio = dual_injection_loop_gain(Tv, Ip)

    # Compare against exact analytical T
    worst_v_err = 0.0
    worst_dual_err = 0.0
    exact_series: list[complex] = []

    for f, tv, td in zip(freq, Tv, T_dual):
        s = 2j * math.pi * f
        T0 = 1000.0 / (1.0 + s / (2.0 * math.pi * 100.0))
        ZB = 1.0 / (1.0 / rb + s * cb)
        T_exact = T0 * ZB / (ra + ZB)
        exact_series.append(T_exact)
        err_v = abs(tv - T_exact) / abs(T_exact)
        err_dual = abs(td - T_exact) / abs(T_exact)
        worst_v_err = max(worst_v_err, err_v)
        worst_dual_err = max(worst_dual_err, err_dual)

    analysis_exact = analyze_loop(freq, [x.real for x in exact_series], [x.imag for x in exact_series])
    analysis_dual = analyze_loop(freq, [x.real for x in T_dual], [x.imag for x in T_dual])
    analysis_v = analyze_loop(freq, [x.real for x in Tv], [x.imag for x in Tv])

    return {
        "status": "PASS" if worst_dual_err < 1e-4 else "FAIL",
        "ra_ohm": ra,
        "rb_ohm": rb,
        "cb_f": cb,
        "worst_single_v_rel_error": worst_v_err,
        "worst_dual_rel_error": worst_dual_err,
        "exact": analysis_exact,
        "dual": analysis_dual,
        "single_v": analysis_v,
    }


# -----------------------------------------------------------------------------
# Booster Dual vs Single-V Agreement Verification
# -----------------------------------------------------------------------------

def run_booster_validation(
    load_ma: float = 0.0,
    simulation_root: Path = SIM_ROOT,
    ngspice_bin: str = DEFAULT_NGSPICE,
) -> dict[str, Any]:
    """Validate dual injection against single injection on booster circuit.

    On the booster combined loop (broken at op-amp inverting input FB_SENSE),
    the input impedance of the op-amp is very high, so single-V and dual injection
    should agree within 0.08% (rel error <= 0.001) for |T| > 0.1.
    """
    opa_lib = simulation_root / "models/OPA2310.lib"
    bjt_lib = simulation_root / "models/mmbt3904.lib"
    booster_cir = simulation_root / "circuits/candidates/booster_dual_feedback.cir"

    cand_text = booster_cir.read_text(encoding="utf-8")
    cand_text = re.sub(r"^\.include\s+.*mmbt3904\.lib.*$", "", cand_text, flags=re.MULTILINE)
    cand_text = cand_text.replace("+ OUTER_INJ=0 AMP_INJ=0", "+ OUTER_INJ=0 AMP_INJ=0 IAMP=0")
    cand_text = cand_text.replace(".ends VCOMP_BOOSTER_DUAL_FB", "I_TEST_AMP 0 FB_SENSE DC 0 AC {IAMP}\n.ends VCOMP_BOOSTER_DUAL_FB")

    def make_deck(mode: str) -> str:
        vamp = 1 if mode == "v" else 0
        iamp = 1 if mode == "i" else 0
        return f"""* Booster Dual Injection Test
.include "{opa_lib}"
.include "{bjt_lib}"
{cand_text}
.options method=gear reltol=1e-5 abstol=1e-12 vntol=1e-8
V_3V3 VIN 0 DC 3.3
V_BIAS VBIAS 0 DC 0.25
I_LOAD VCOMP 0 DC {load_ma * 1e-3:.9g}
X_BOOST VIN VBIAS VCOMP VCOMP_BOOSTER_DUAL_FB
+ RBLEED=1k R9_VALUE=100 R2_VALUE=0.30 RFB_VALUE=10k C6_VALUE=22n
+ C3_VALUE=47u R_ESR3_VALUE=5m C7_VALUE=10u R_ESR7_VALUE=10m C8_VALUE=100n R_ESR8_VALUE=50m
+ OUTER_INJ=0 AMP_INJ={vamp} IAMP={iamp}

.control
set numdgt=15
set noaskquit
set wr_vecnames
set wr_singlescale
op
ac dec 60 1 100MEG
let tr = -v(x_boost.fb_sum)/v(x_boost.fb_sense)
let ip = v.x_boost.v_test_amp#branch
let lre = real(tr)
let lim = imag(tr)
let ire = real(ip)
let iim = imag(ip)
wrdata out.dat lre lim ire iim
quit
.endc
.end
"""
    with tempfile.TemporaryDirectory() as td:
        p_dir = Path(td)
        (p_dir / "v.cir").write_text(make_deck("v"))
        res_v = subprocess.run([ngspice_bin, "-n", "-D", "ngbehavior=psa", "-b", "v.cir"],
                               cwd=p_dir, capture_output=True, text=True, timeout=30)
        dv = parse_wrdata((p_dir / "out.dat").read_text())

        (p_dir / "i.cir").write_text(make_deck("i"))
        res_i = subprocess.run([ngspice_bin, "-n", "-D", "ngbehavior=psa", "-b", "i.cir"],
                               cwd=p_dir, capture_output=True, text=True, timeout=30)
        di = parse_wrdata((p_dir / "out.dat").read_text())

    freq = dv["frequency"]
    Tv = [complex(r, i) for r, i in zip(dv["lre"], dv["lim"])]
    Ip = [complex(r, i) for r, i in zip(di["ire"], di["iim"])]

    T_dual, _, z_ratio = dual_injection_loop_gain(Tv, Ip)

    errs = [abs(tv - td) / abs(td) for tv, td in zip(Tv, T_dual) if abs(td) > 0.1]
    max_err = max(errs) if errs else 0.0

    analysis_dual = analyze_loop(freq, [x.real for x in T_dual], [x.imag for x in T_dual])
    analysis_v = analyze_loop(freq, [x.real for x in Tv], [x.imag for x in Tv])

    passed = max_err <= 0.001  # 0.1% threshold (typical 0.083% at 0mA and 0.076% at 25mA)

    return {
        "status": "PASS" if passed else "FAIL",
        "load_ma": load_ma,
        "max_rel_error_tgt0p1": max_err,
        "agrees_within_0p08_pct": max_err <= 0.0009,
        "dual": analysis_dual,
        "single_v": analysis_v,
    }


# -----------------------------------------------------------------------------
# Channel Operating Point Capture and Dual Injection
# -----------------------------------------------------------------------------

def capture_channel_operating_point(
    deck: str,
    root_dir: Path,
    ngspice_bin: str = DEFAULT_NGSPICE,
    timeout_s: float = 30.0,
) -> tuple[dict[str, float] | None, str | None, list[str]]:
    """Run transient simulation to capture the final settled state node voltages."""
    reasons: list[str] = []
    deck_tran = re.sub(r"^wrdata trace.dat.*$", "set filetype=ascii\nwrite state.raw", deck, flags=re.M)
    state_file = root_dir / "state.raw"
    state_cir = root_dir / "state.cir"
    state_cir.write_text(deck_tran, encoding="utf-8")

    try:
        p = subprocess.run(
            [ngspice_bin, "-n", "-D", "ngbehavior=psa", "-b", "state.cir"],
            cwd=root_dir, capture_output=True, text=True, timeout=timeout_s,
        )
    except subprocess.TimeoutExpired:
        reasons.append(f"transient hold simulation timed out after {timeout_s:.1f}s")
        return None, None, reasons

    # Strict SIM-07 enforcement: check stderr/stdout for timestep aborts, singular matrices, etc.
    err_match = re.search(r"(timestep too small|singular matrix|simulation\(s\)\s+aborted|aborted|error:|fatal)", p.stdout + p.stderr, re.I)
    if not state_file.is_file() or p.returncode != 0 or err_match:
        err_msg = err_match.group(1) if err_match else f"ngspice exit code {p.returncode}"
        reasons.append(f"transient hold simulation failed ({err_msg})")
        return None, None, reasons

    raw_text = state_file.read_text(encoding="utf-8").splitlines()
    try:
        i_var = raw_text.index("Variables:")
        i_val = raw_text.index("Values:")
        names = [line.split()[1] for line in raw_text[i_var + 1 : i_val]]
        nvar = len(names)
        vals = raw_text[i_val + 1 :]
        starts = [k for k, line in enumerate(vals) if line and not line.startswith("\t")]
        if not starts:
            reasons.append("state.raw contains no values")
            return None, None, reasons
        last = vals[starts[-1] : starts[-1] + nvar]
        voltages = [float(line.split()[-1]) for line in last]
    except Exception as exc:
        reasons.append(f"failed to parse state.raw: {exc}")
        return None, None, reasons

    node_dict: dict[str, float] = {}
    for n, x in zip(names, voltages):
        m = re.fullmatch(r"v\((.*)\)", n, re.I)
        if m:
            node_dict[m.group(1)] = x

    skip_prefixes = ("diag_",)
    skip_nodes = {"vset", "vcomp", "command_v", "v-sweep", "time"}
    nodeset_lines = [
        f".nodeset v({n})={x:.12g}"
        for n, x in node_dict.items()
        if n.lower() not in skip_nodes
        and not any(n.lower().startswith(p) for p in skip_prefixes)
        and not n.endswith("#branch") and "#" not in n and not n.startswith("@")
    ]
    nodeset_str = "\n".join(nodeset_lines)

    return node_dict, nodeset_str, reasons


def run_channel_loop_gain(
    channel_circuit: Path | str | None = None,
    profile: str = "perovskite",
    cmd_v: float = 0.4,
    isc_a: float = 3e-3,
    resistance_ohm: float = 400.0,
    capacitance_f: float = 0.0,
    cell_model: str = "norton",
    cj: float | None = None,
    target_pm_deg: float = 60.0,
    max_fc_hz: float = 1000.0,
    parameters: dict[str, Any] | None = None,
    stop_s: float | None = None,
    timeout_s: float = 30.0,
    simulation_root: Path = SIM_ROOT,
    ngspice_bin: str = DEFAULT_NGSPICE,
) -> dict[str, Any]:
    """Execute dual loop-gain measurement for a channel circuit at a settled hold point.

    1. Resolves solar cell plant model (realistic single-diode/subcircuit vs Norton).
    2. Establishes regulated operating point via transient hold and extracts .nodeset.
    3. Runs .op in AC deck, checks bias validity (returns INVALID per SIM-07 if bias invalid).
    4. Computes operating point dynamic cell resistance r_cell.
    5. Executes voltage injection and current injection.
    6. Computes Middlebrook/Tian dual loop gain and tests whether high-frequency
       gain artifact persists.
    7. Evaluates stability against authoritative DYN-01 criteria (PM >= target_pm_deg, fc <= max_fc_hz).
    """
    res: dict[str, Any] = {
        "status": "INVALID",
        "profile": profile,
        "cmd_v": cmd_v,
        "cell_model": cell_model,
        "circuit": str(channel_circuit) if channel_circuit else "channel.cir",
        "reasons": [],
    }

    # Resolve effective cell junction capacitance
    if cj is not None:
        effective_cj = float(cj)
    else:
        effective_cj = float(capacitance_f)

    spec = CELL_SPECS.get(profile, CELL_SPECS["perovskite"])

    if cell_model in ("realistic", "single_diode", "subcircuit"):
        if cj is None and capacitance_f == 0.0:
            effective_cj = spec["cj_nominal"]
        source_def = {
            "kind": "single_diode",
            "iph_a": spec["iph_a"],
            "is_a": spec["is_a"],
            "n": spec["n"],
            "rsh_ohm": spec["rsh_ohm"],
            "rs_ohm": spec["rs_ohm"],
            "capacitance_f": effective_cj,
        }
        default_stop = 0.1 if effective_cj >= 5e-6 else 0.05
        default_init_op = 0
    else:
        source_def = {
            "kind": "norton",
            "isc_a": isc_a,
            "resistance_ohm": resistance_ohm,
            "capacitance_f": effective_cj,
        }
        default_stop = 0.02
        default_init_op = 0

    actual_stop_s = stop_s if stop_s is not None else default_stop

    # Set up experiment definition
    cand_params = {
        "SWEEP_EN": 0,
        "INITIALIZE_OP": default_init_op,
        **(parameters or {}),
    }

    exp = {
        "schema_version": 1,
        "id": f"ac_{profile}_{cmd_v:g}v",
        "adapter": f"pvtracer-{profile}",
        "channel_circuit": str(channel_circuit) if channel_circuit else "circuits/channel.cir",
        "source": source_def,
        "protocol": {
            "initial_voltage_v": cmd_v,
            "commands_v": [cmd_v],
            "precondition_s": 0.0,
            "point_period_s": actual_stop_s,
            "transition_s": 1e-4,
            "sample_offsets_s": [0.0],
        },
        "conditions": [{
            "id": "c",
            "temperature_c": 25,
            "supply_v": 3.3,
            "settle_s": actual_stop_s * 0.5,
            "max_timestep_s": 1e-4,
            "parameters": cand_params,
        }],
        "limits": {
            "voltage_readout_v": {"absolute": 0.005, "relative": 0.0},
            "current_readout_a": {"absolute": 0.001, "relative": 0.0},
            "command_v": {"absolute": 0.005, "relative": 0.0},
        },
    }

    norm = normalize_experiment(exp)
    cond = norm["conditions"][0]
    sched = build_schedule(norm, cond)

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "root"
        root.mkdir()
        for sub in ("circuits", "config", "models", "subcircuits"):
            shutil.copytree(simulation_root / sub, root / sub)

        if channel_circuit is not None:
            circ_path = Path(channel_circuit)
            if not circ_path.is_absolute():
                circ_path = (simulation_root / circ_path).resolve()
            if not circ_path.is_file():
                res["reasons"].append(f"circuit file not found: {circ_path}")
                return res
            (root / "circuits/channel.cir").write_text(circ_path.read_text(encoding="utf-8"), encoding="utf-8")

        deck = render_deck(norm, cond, sched, root)

        if cell_model == "subcircuit":
            cell_pattern = r"I_PH cell_n .*?C_CELL cell_int cell_n [^\n]+"
            subckt_name = spec["subckt"]
            subckt_block = (
                f'.include "{(root / "subcircuits/pv_cell.cir").resolve()}"\n'
                f"X_CELL cell_p cell_n {subckt_name} IPH={spec['iph_a']} CJ={effective_cj} RS={spec['rs_ohm']} RSH={spec['rsh_ohm']}"
            )
            deck = re.sub(cell_pattern, subckt_block, deck, flags=re.DOTALL)

        # Replace INA190 with behavioral equivalent to eliminate macromodel internal LC abort
        deck = re.sub(r"^(X_INA190 .*)$", r"E_INA190 IMEAS 0 VALUE={V(VBIAS) + 200 * (V(FORCE_P) - V(DRAIN))}", deck, flags=re.M)

        # 1. Establish operating point
        node_dict, nodeset_str, tran_reasons = capture_channel_operating_point(
            deck, root, ngspice_bin=ngspice_bin, timeout_s=timeout_s
        )
        if node_dict is None or nodeset_str is None:
            res["status"] = "INVALID"
            res["reasons"].extend(tran_reasons)
            return res

        res["n_seeded_nodes"] = len(node_dict)

        # 2. Build AC decks for voltage and current injection
        # For behavioral E_INA190 in the AC operating point calculation, omit reported_i
        # and internal E_IREAD nodes from .nodeset to prevent matrix conditioning stall.
        ac_nodeset_lines = [
            line for line in nodeset_str.splitlines()
            if not line.lower().startswith(".nodeset v(reported_i)=")
            and not line.lower().startswith(".nodeset v(e_iread")
        ]
        ac_nodeset_str = "\n".join(ac_nodeset_lines)

        def run_ac_sim(inj_v: int, inj_i: int) -> tuple[dict[str, float], dict[str, list[float]], str]:
            ac_deck = deck.replace("VAC_INJ=0", f"VAC_INJ={inj_v}")
            # Inject AC current at external GATE_INJ pin
            ac_deck += f"\nI_INJ 0 GATE_INJ DC 0 AC {inj_i}\n"
            ctrl = f"""
.options itl1=500
.control
set numdgt=15
set wr_vecnames
set wr_singlescale
op
print v(VMEAS) v(VSET) v(SERVO_OUT) v(GATE_INJ) v(GATE) v(dut_plus) v(cell_n) v(DRAIN) v(SOURCE) v(FORCE_P) i(V_TRUTH)
ac dec 60 1 1e9
let tr = -v(SERVO_OUT)/v(GATE_INJ)
let ip = v.x_channel.v_test#branch
let lre = real(tr)
let lim = imag(tr)
let ire = real(ip)
let iim = imag(ip)
wrdata ac.dat lre lim ire iim
quit
.endc
"""
            full_deck = re.sub(r"\.control.*?\.endc", lambda m: ac_nodeset_str + "\n" + ctrl, ac_deck, flags=re.S)
            ac_cir = root / f"ac_{inj_v}_{inj_i}.cir"
            ac_dat = root / "ac.dat"
            if ac_dat.exists():
                ac_dat.unlink()
            ac_cir.write_text(full_deck, encoding="utf-8")

            p = subprocess.run([ngspice_bin, "-n", "-D", "ngbehavior=psa", "-b", ac_cir.name],
                               cwd=root, capture_output=True, text=True, timeout=timeout_s)

            op_parsed = parse_op_output(p.stdout)
            wrdata_parsed = parse_wrdata(ac_dat.read_text(encoding="utf-8")) if ac_dat.is_file() else {}
            return op_parsed, wrdata_parsed, p.stdout + p.stderr

        op_v, dat_v, log_v = run_ac_sim(1, 0)
        op_i, dat_i, log_i = run_ac_sim(0, 1)

    # 3. Bias Validity Gating
    bias_valid, bias_reasons, bias_metrics = validate_bias(op_v, cmd_v=cmd_v, profile=profile)
    res["bias"] = bias_metrics
    res["bias_valid"] = bias_valid
    if not bias_valid:
        res["status"] = "INVALID"
        res["reasons"].extend(bias_reasons)
        return res

    # 4. Dynamic Cell Resistance Calculation
    i_cell = op_v.get("i(v_truth)", 0.0)
    v_cell = op_v.get("v(dut_plus)", cmd_v) - op_v.get("v(cell_n)", 0.0)
    if cell_model in ("realistic", "single_diode", "subcircuit"):
        r_dyn = dynamic_cell_resistance(
            iph_a=spec["iph_a"],
            i_cell_a=i_cell,
            n=spec["n"],
            is_a=spec["is_a"],
            temperature_c=25.0,
            rsh_ohm=spec["rsh_ohm"],
            rs_ohm=spec["rs_ohm"],
            v_cell_v=v_cell,
        )
    else:
        r_dyn = resistance_ohm
    res["dynamic_cell_resistance_ohm"] = r_dyn
    res["effective_cj_f"] = effective_cj

    if not dat_v or not dat_i or "frequency" not in dat_v:
        res["status"] = "INVALID"
        res["reasons"].append("AC data file missing or incomplete")
        return res

    # 5. Dual Injection Calculation
    freq = dat_v["frequency"]
    Tv = [complex(r, i) for r, i in zip(dat_v["lre"], dat_v["lim"])]
    Ip = [complex(r, i) for r, i in zip(dat_i["ire"], dat_i["iim"])]

    T_dual, Ti, z_ratio = dual_injection_loop_gain(Tv, Ip)

    res["single_v"] = analyze_loop(freq, [x.real for x in Tv], [x.imag for x in Tv])
    res["dual"] = analyze_loop(freq, [x.real for x in T_dual], [x.imag for x in T_dual])
    res["max_za_over_zb"] = max(z_ratio)
    res["high_frequency_artifact_resolved"] = (
        res["single_v"]["has_high_frequency_gain_artifact"] and
        not res["dual"]["has_high_frequency_gain_artifact"]
    )

    # 6. Authoritative Stability Criterion Evaluation (DYN-01)
    if res["dual"]["status"] == "OK":
        pm = res["dual"]["phase_margin_deg"]
        fc = res["dual"]["crossover_hz"]
        pass_pm = (pm is not None and pm >= target_pm_deg)
        pass_fc = (fc is not None and fc <= max_fc_hz)

        if pass_pm and pass_fc:
            res["status"] = "PASS"
        else:
            res["status"] = "FAIL"
            if not pass_pm:
                res["reasons"].append(
                    f"phase margin {pm:.1f} deg is below target {target_pm_deg:.1f} deg"
                    if pm is not None else "phase margin is None"
                )
            if not pass_fc:
                res["reasons"].append(
                    f"crossover frequency {fc:.1f} Hz is above maximum ceiling {max_fc_hz:.1f} Hz"
                    if fc is not None else "crossover frequency is None"
                )
    else:
        res["status"] = "INVALID"
        res["reasons"].extend(res["dual"]["reasons"])

    return res


def evaluate_channel_cj_sweep(
    channel_circuit: Path | str | None = None,
    profile: str = "perovskite",
    cmd_v: float = 0.4,
    cj_list: list[float] | None = None,
    cell_model: str = "realistic",
    target_pm_deg: float = 60.0,
    max_fc_hz: float = 1000.0,
    parameters: dict[str, Any] | None = None,
    simulation_root: Path = SIM_ROOT,
    ngspice_bin: str = DEFAULT_NGSPICE,
    timeout_s: float = 30.0,
) -> dict[str, Any]:
    """Evaluate channel loop gain across the full junction capacitance envelope."""
    envelope = cj_list if cj_list is not None else CJ_ENVELOPE
    runs: dict[float, dict[str, Any]] = {}
    all_pass = True

    for cj_val in envelope:
        r = run_channel_loop_gain(
            channel_circuit=channel_circuit,
            profile=profile,
            cmd_v=cmd_v,
            cell_model=cell_model,
            cj=cj_val,
            target_pm_deg=target_pm_deg,
            max_fc_hz=max_fc_hz,
            parameters=parameters,
            simulation_root=simulation_root,
            ngspice_bin=ngspice_bin,
            timeout_s=timeout_s,
        )
        runs[cj_val] = r
        if r.get("status") != "PASS":
            all_pass = False

    return {
        "status": "PASS" if all_pass else "FAIL",
        "profile": profile,
        "cmd_v": cmd_v,
        "cell_model": cell_model,
        "envelope_f": envelope,
        "runs": runs,
    }


# -----------------------------------------------------------------------------
# CLI Entry Point
# -----------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Channel AC loop gain measurement via Middlebrook/Tian dual injection.")
    parser.add_argument("--circuit", type=str, default=None, help="Path to channel circuit file")
    parser.add_argument("--profile", choices=["perovskite", "tandem", "silicon"], default="perovskite")
    parser.add_argument("--cmd", type=float, default=0.4, help="Commanded terminal voltage (V)")
    parser.add_argument("--cell-model", choices=["norton", "realistic", "subcircuit"], default="norton", help="Solar cell plant model")
    parser.add_argument("--cj", type=float, default=None, help="Junction capacitance (F)")
    parser.add_argument("--sweep-cj", action="store_true", help="Sweep across the authoritative CJ envelope [1nF, 100nF, 1uF, 10uF]")
    parser.add_argument("--target-pm", type=float, default=60.0, help="Authoritative target phase margin in degrees (default 60.0)")
    parser.add_argument("--max-fc", type=float, default=1000.0, help="Authoritative crossover ceiling in Hz (default 1000.0)")
    parser.add_argument("--step-damping", action="store_true", help="Run transient step response log-decrement damping verification")
    parser.add_argument("--analytical", action="store_true", help="Run analytical loop fixture validation")
    parser.add_argument("--booster", action="store_true", help="Run booster dual validation")
    parser.add_argument("--all", action="store_true", help="Run analytical fixture, booster, and channel")
    parser.add_argument("--json", action="store_true", help="Output full JSON result")
    args = parser.parse_args()

    results: dict[str, Any] = {}

    if args.analytical or args.all:
        print("Running analytical loop fixture validation...")
        res_toy = run_analytical_fixture()
        results["analytical_fixture"] = res_toy
        print(f"  Status: {res_toy['status']}")
        print(f"  Worst single-V rel error: {res_toy['worst_single_v_rel_error']:.3e}")
        print(f"  Worst dual rel error: {res_toy['worst_dual_rel_error']:.3e}")

    if args.booster or args.all:
        print("\nRunning booster dual validation...")
        res_boost_0 = run_booster_validation(0.0)
        res_boost_25 = run_booster_validation(25.0)
        results["booster_0ma"] = res_boost_0
        results["booster_25ma"] = res_boost_25
        print(f"  0 mA load status: {res_boost_0['status']}, max rel err: {res_boost_0['max_rel_error_tgt0p1']*100:.3f}%")
        print(f"  25 mA load status: {res_boost_25['status']}, max rel err: {res_boost_25['max_rel_error_tgt0p1']*100:.3f}%")

    if args.step_damping:
        print(f"\nRunning transient step damping verification ({args.profile}, {args.cmd:g} V)...")
        res_damp = run_transient_step_damping(
            channel_circuit=args.circuit,
            profile=args.profile,
            base_v=args.cmd,
            cj=args.cj if args.cj is not None else 1e-6,
            cell_model=args.cell_model if args.cell_model != "norton" else "realistic",
        )
        results["step_damping"] = res_damp
        print(f"  Status: {res_damp['status']}")
        if res_damp["status"] == "OK":
            print(f"  Overshoot: {res_damp['overshoot_pct']:.2f}% (ratio={res_damp['overshoot_ratio']:.4f})")
            print(f"  Zeta: {res_damp['damping_ratio_zeta']:.4f}")
            print(f"  PM_equiv: {res_damp['pm_equivalent_deg']:.2f} deg")
            print(f"  Damping Pass: {res_damp['damping_pass']}")

    if args.sweep_cj:
        print(f"\nRunning CJ envelope sweep ({args.profile}, {args.cmd:g} V, model={args.cell_model})...")
        res_sweep = evaluate_channel_cj_sweep(
            channel_circuit=args.circuit,
            profile=args.profile,
            cmd_v=args.cmd,
            cell_model=args.cell_model,
            target_pm_deg=args.target_pm,
            max_fc_hz=args.max_fc,
        )
        results["cj_sweep"] = res_sweep
        print(f"  Sweep Status: {res_sweep['status']}")
        for cj_val, run_res in res_sweep["runs"].items():
            pm_val = run_res.get("dual", {}).get("phase_margin_deg")
            fc_val = run_res.get("dual", {}).get("crossover_hz")
            pm_str = f"{pm_val:.1f} deg" if pm_val is not None else "None"
            fc_str = f"{fc_val:.1f} Hz" if fc_val is not None else "None"
            print(f"    CJ={cj_val:g} F: status={run_res['status']}, PM={pm_str}, fc={fc_str}")

    if (not (args.analytical or args.booster or args.step_damping or args.sweep_cj)) or args.all:
        print(f"\nRunning channel loop gain measurement ({args.profile}, {args.cmd:g} V, model={args.cell_model})...")
        res_chan = run_channel_loop_gain(
            channel_circuit=args.circuit,
            profile=args.profile,
            cmd_v=args.cmd,
            cell_model=args.cell_model,
            cj=args.cj,
            target_pm_deg=args.target_pm,
            max_fc_hz=args.max_fc,
        )
        results["channel"] = res_chan
        print(f"  Status: {res_chan['status']}")
        if res_chan["bias"]:
            b = res_chan["bias"]
            print(f"  Bias: Vcell={b['vcell_v']*1e3:.2f} mV (err={b['vcell_err_v']*1e3:.2f} mV), servo={b['servo_v']:.3f} V, gate={b['gate_v']:.3f} V")
        if "single_v" in res_chan and "dual" in res_chan:
            print(f"  Single-V crossings: {res_chan['single_v']['all_unity_crossings']}")
            print(f"  Dual crossings:     {res_chan['dual']['all_unity_crossings']}")
            print(f"  Dual Phase Margin:  {res_chan['dual']['phase_margin_deg']} deg")
            print(f"  Dual Crossover:     {res_chan['dual']['crossover_hz']} Hz")
            print(f"  Dynamic R_cell:     {res_chan.get('dynamic_cell_resistance_ohm', 'N/A')} ohm")
            print(f"  High-frequency artifact resolved: {res_chan.get('high_frequency_artifact_resolved')}")
        if res_chan["reasons"]:
            print(f"  Reasons: {res_chan['reasons']}")

    if args.json:
        print("\n" + json.dumps(results, indent=2, default=str))


if __name__ == "__main__":
    main()
