"""Systematic qualification and comparison of compliance booster load-release fix options.

Evaluates Package C2 of docs/iteration-plan-2026-10-25.md:
- Baseline: Dual-feedback candidate (47 uF reservoir, 1 kOhm bleed, unipolar NPN follower).
  Fails DYN-03 on load release (+2.36 mV residual at 1 ms vs 1.0 mV limit).
- Option 1: Push-pull / complementary sink transistor (MMBT3904 NPN + MMBT3906 PNP).
- Option 2: Active sink / reduced bleed resistance (evaluated at 100 Ohm, 200 Ohm, 330 Ohm,
  and active constant-current sink 2.5 mA).
- Option 3: Reduced reservoir capacitance (evaluated at C3 = 10 uF, 4.7 uF, 2.2 uF).
- Option 4: Firmware pre-ramping (load ramped over 100 us, 500 us, 1000 us before return switch).

Evaluation criteria per option:
1. DYN-03 Load Step: Peak droop (<= 20 mV), 1 ms residual (<= 1.0 mV), settling time (<= 1.0 ms).
2. DYN-03 Load Release: Peak overshoot (<= 20 mV), 1 ms residual (<= 1.0 mV), settling time (<= 1.0 ms).
3. DYN-01 Complete Loop Stability: Unity crossover, complete-loop phase margin (@0mA, @25mA >= 60.0 deg),
   gain margin (>= 10.0 dB).
4. Complete Loop Corner Sweep: 21 supply (ENV-02), temperature (ENV-03), BJT BF, and passive tolerance
   corners (corner PM >= 45.0 deg, GM >= 10.0 dB).
5. PWR-01 Power Consumption: Quiescent hold power < 50.0 mW.

Usage:
    python3 -m simulation.diagnostics.booster_load_release --all
    python3 -m simulation.diagnostics.booster_load_release --option active_sink_100r
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any

from simulation.pvtracer_sim.measurements import _read_wrdata
from simulation.pvtracer_sim.screening.limits import get_requirement_limit
from simulation.diagnostics.booster_qualification import (
    BF_VENDOR_NOMINAL,
    DEFAULT_CANDIDATE_PARAMS,
    DEFAULT_NGSPICE,
    DEV_1MS_MAX_MV,
    GM_MIN_DB,
    HOLD_POWER_MAX_MW,
    OPA2310_TEMPERATURE_BOUNDS,
    OPA_LIB,
    PEAK_DEV_MAX_MV,
    PM_MIN_CORNER_DEG,
    PM_MIN_NOMINAL_DEG,
    SETTLING_TIME_MAX_MS,
    TEMP_MAX_C,
    TEMP_MIN_C,
    TEMP_NOMINAL_C,
    VAF_VENDOR_NOMINAL,
    VIN_MAX_V,
    VIN_MIN_V,
    VIN_NOMINAL_V,
    _analyze_loop_data,
    _interpolate_waveform,
    _run_ngspice,
    _score_segment,
)

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "simulation"
CANDIDATES_DIR = SIM / "circuits/candidates"
MODELS_DIR = SIM / "models"

BJT_NPN_LIB = MODELS_DIR / "mmbt3904.lib"
BJT_PNP_LIB = MODELS_DIR / "mmbt3906.lib"

BASELINE_CIR = CANDIDATES_DIR / "booster_dual_feedback.cir"
PUSH_PULL_CIR = CANDIDATES_DIR / "booster_push_pull.cir"
ACTIVE_SINK_CIR = CANDIDATES_DIR / "booster_active_sink.cir"
REDUCED_CAP_CIR = CANDIDATES_DIR / "booster_reduced_cap.cir"

DEFAULT_OUTPUT_ROOT = SIM / "runs/booster_load_release"


# ---------------------------------------------------------------------------
# Netlist Deck Builders for Load-Release Fix Candidates
# ---------------------------------------------------------------------------

def make_load_release_ac_deck(
    circuit_path: Path,
    subckt_name: str,
    r2_val: float = 0.30,
    rfb_val: float = 10000.0,
    c6_val: float = 22e-9,
    rbleed_val: float = 1000.0,
    r9_val: float = 100.0,
    r10_val: float = 100.0,
    icc_sink_val: float = 0.0,
    c3_val: float = 47e-6,
    esr3_val: float = 5e-3,
    c7_val: float = 10e-6,
    esr7_val: float = 10e-3,
    c8_val: float = 100e-9,
    esr8_val: float = 50e-3,
    loop_mode: str = "combined",
    vin: float = VIN_NOMINAL_V,
    temp_c: float = TEMP_NOMINAL_C,
    bf: float = BF_VENDOR_NOMINAL,
    vaf: float = VAF_VENDOR_NOMINAL,
    loads: list[float] | None = None,
    reltol: float = 1e-5,
) -> str:
    """Build AC deck for any load-release candidate subcircuit."""
    if loads is None:
        loads = [0.0, 0.025]

    outer_inj = 1 if loop_mode == "outer" else 0
    amp_inj = 1 if loop_mode == "combined" else 0

    extra_params = ""
    if subckt_name == "VCOMP_BOOSTER_PUSH_PULL":
        extra_params = f" R10_VALUE={r10_val:.12g}"
    elif subckt_name == "VCOMP_BOOSTER_ACTIVE_SINK":
        extra_params = f" ICC_SINK={icc_sink_val:.12g}"

    inst = (
        f"X_BOOST VIN VBIAS VCOMP {subckt_name}\n"
        f"+ RBLEED={rbleed_val:.12g} R9_VALUE={r9_val:.12g}{extra_params} R2_VALUE={r2_val:.12g}\n"
        f"+ RFB_VALUE={rfb_val:.12g} C6_VALUE={c6_val:.12g}\n"
        f"+ C3_VALUE={c3_val:.12g} R_ESR3_VALUE={esr3_val:.12g}\n"
        f"+ C7_VALUE={c7_val:.12g} R_ESR7_VALUE={esr7_val:.12g}\n"
        f"+ C8_VALUE={c8_val:.12g} R_ESR8_VALUE={esr8_val:.12g}\n"
        f"+ OUTER_INJ={outer_inj} AMP_INJ={amp_inj}\n"
    )

    probe_num = "x_boost.fb_sum" if loop_mode == "combined" else "vcomp"
    probe_den = "x_boost.fb_sense" if loop_mode == "combined" else "x_boost.fb_outer"

    loads_ctrl = []
    for ld in loads:
        ld_tag = f"{int(ld * 1000):d}ma"
        loads_ctrl.append(f"""
* {ld_tag} bias and loop
alter @i_load[dc] = {ld:.12g}
op
wrdata bias_{ld_tag}.dat v(vcomp) v(x_boost.vcomp_fb) v(x_boost.q1_base) v(x_boost.vcomp_drv)
ac dec 60 1 100MEG
let t_loop_{ld_tag} = -v({probe_num})/v({probe_den})
let loop_real_{ld_tag} = real(t_loop_{ld_tag})
let loop_imag_{ld_tag} = imag(t_loop_{ld_tag})
wrdata loop_{ld_tag}.dat loop_real_{ld_tag} loop_imag_{ld_tag}
""")

    loads_script = "".join(loads_ctrl)

    altermod_lines = []
    if bf is not None and abs(bf - BF_VENDOR_NOMINAL) > 1e-3:
        altermod_lines.append(f"altermod @mmbt3904[bf] = {bf:.12g}")
    if vaf is not None and abs(vaf - VAF_VENDOR_NOMINAL) > 1e-3:
        altermod_lines.append(f"altermod @mmbt3904[vaf] = {vaf:.12g}")
    altermod_str = ("\n".join(altermod_lines) + "\n") if altermod_lines else ""

    pnp_inc = f'.include "{BJT_PNP_LIB}"\n' if subckt_name == "VCOMP_BOOSTER_PUSH_PULL" else ""

    return f"""* Booster Load-Release AC Stability Deck ({loop_mode})
.include "{OPA_LIB}"
.include "{BJT_NPN_LIB}"
{pnp_inc}.include "{circuit_path}"

.options method=gear reltol={reltol:g} abstol=1e-12 vntol=1e-8
.temp {temp_c:.12g}
V_3V3 VIN 0 DC {vin:.12g}
V_BIAS VBIAS 0 DC 0.25
I_LOAD VCOMP 0 DC 0

{inst}

.control
set numdgt=15
set noaskquit
set wr_vecnames
set wr_singlescale

{altermod_str}{loads_script}
quit
.endc
.end
"""


def make_load_release_tran_deck(
    circuit_path: Path,
    subckt_name: str,
    r2_val: float = 0.30,
    rfb_val: float = 10000.0,
    c6_val: float = 22e-9,
    rbleed_val: float = 1000.0,
    r9_val: float = 100.0,
    r10_val: float = 100.0,
    icc_sink_val: float = 0.0,
    c3_val: float = 47e-6,
    esr3_val: float = 5e-3,
    c7_val: float = 10e-6,
    esr7_val: float = 10e-3,
    c8_val: float = 100e-9,
    esr8_val: float = 50e-3,
    step_current: float = 0.025,
    ramp_time_s: float = 1e-6,
    vin: float = VIN_NOMINAL_V,
    temp_c: float = TEMP_NOMINAL_C,
    bf: float = BF_VENDOR_NOMINAL,
    vaf: float = VAF_VENDOR_NOMINAL,
    tmax: float = 10e-6,
    reltol: float = 1e-3,
    cshunt: float = 1e-15,
) -> str:
    """Build transient deck with configurable release edge / firmware ramp time."""
    extra_params = ""
    if subckt_name == "VCOMP_BOOSTER_PUSH_PULL":
        extra_params = f" R10_VALUE={r10_val:.12g}"
    elif subckt_name == "VCOMP_BOOSTER_ACTIVE_SINK":
        extra_params = f" ICC_SINK={icc_sink_val:.12g}"

    inst = (
        f"X_BOOST VIN VBIAS VCOMP {subckt_name}\n"
        f"+ RBLEED={rbleed_val:.12g} R9_VALUE={r9_val:.12g}{extra_params} R2_VALUE={r2_val:.12g}\n"
        f"+ RFB_VALUE={rfb_val:.12g} C6_VALUE={c6_val:.12g}\n"
        f"+ C3_VALUE={c3_val:.12g} R_ESR3_VALUE={esr3_val:.12g}\n"
        f"+ C7_VALUE={c7_val:.12g} R_ESR7_VALUE={esr7_val:.12g}\n"
        f"+ C8_VALUE={c8_val:.12g} R_ESR8_VALUE={esr8_val:.12g}\n"
        f"+ OUTER_INJ=0 AMP_INJ=0\n"
    )

    cshunt_str = f" cshunt={cshunt:g}" if cshunt > 0.0 else ""

    altermod_lines = []
    if bf is not None and abs(bf - BF_VENDOR_NOMINAL) > 1e-3:
        altermod_lines.append(f"altermod @mmbt3904[bf] = {bf:.12g}")
    if vaf is not None and abs(vaf - VAF_VENDOR_NOMINAL) > 1e-3:
        altermod_lines.append(f"altermod @mmbt3904[vaf] = {vaf:.12g}")
    altermod_str = ("\n".join(altermod_lines) + "\n") if altermod_lines else ""

    pnp_inc = f'.include "{BJT_PNP_LIB}"\n' if subckt_name == "VCOMP_BOOSTER_PUSH_PULL" else ""

    t_rel_start = 0.020
    t_rel_end = t_rel_start + ramp_time_s

    pwl_str = (
        f"PWL(0 0 0.010 0 0.010001 {step_current:.12g} "
        f"{t_rel_start:.12g} {step_current:.12g} {t_rel_end:.12g} 0 0.030 0)"
    )

    return f"""* Booster Load-Release Transient Deck
.include "{OPA_LIB}"
.include "{BJT_NPN_LIB}"
{pnp_inc}.include "{circuit_path}"

.options method=gear reltol={reltol:g} abstol=1e-12 vntol=1e-8{cshunt_str}
.temp {temp_c:.12g}
V_3V3 VIN 0 DC {vin:.12g}
V_BIAS VBIAS 0 DC 0.25

{inst}

* Configurable load command: 0 mA to 10 ms, step to Iload at 1 us, hold to 20 ms, ramp to 0 mA over {ramp_time_s:g} s
V_CMD load_cmd 0 {pwl_str}
B_LOAD VCOMP 0 I={{V(load_cmd)}}

.control
set numdgt=15
set noaskquit
set wr_vecnames
set wr_singlescale

{altermod_str}tran {tmax:g} 30m 0 {tmax:g}
let p_supply = -v(VIN)*i(v_3v3)
let i_load = v(load_cmd)
let vce_q1 = v(vin) - v(x_boost.vcomp_fb)
wrdata transient.dat v(vcomp) v(x_boost.vcomp_fb) v(x_boost.vcomp_drv) v(x_boost.q1_base) vce_q1 i_load p_supply
quit
.endc
.end
"""


# ---------------------------------------------------------------------------
# Evaluator Functions
# ---------------------------------------------------------------------------

def evaluate_option_stability(
    circuit_path: Path,
    subckt_name: str,
    r2: float = 0.30,
    rfb: float = 10000.0,
    c6: float = 22e-9,
    rbleed: float = 1000.0,
    r9: float = 100.0,
    r10: float = 100.0,
    icc_sink: float = 0.0,
    c3: float = 47e-6,
    esr3: float = 5e-3,
    c7: float = 10e-6,
    esr7: float = 10e-3,
    c8: float = 100e-9,
    esr8: float = 50e-3,
    step_current: float = 0.025,
    vin: float = VIN_NOMINAL_V,
    temp_c: float = TEMP_NOMINAL_C,
    bf: float = BF_VENDOR_NOMINAL,
    vaf: float = VAF_VENDOR_NOMINAL,
    ngspice_bin: str = DEFAULT_NGSPICE,
    work_dir: Path | None = None,
) -> dict[str, Any]:
    """Evaluate complete loop small-signal stability for any load-release option."""
    temp_obj = None
    if work_dir is None:
        temp_obj = tempfile.TemporaryDirectory()
        work_dir = Path(temp_obj.name)

    loads = [0.0, step_current]
    load_tags = [f"{int(ld * 1000):d}ma" for ld in loads]
    loop_modes = ("combined", "outer")
    raw_results: dict[str, Any] = {}

    for loop_mode in loop_modes:
        sub_dir = work_dir / f"ac_{loop_mode}"
        sub_dir.mkdir(parents=True, exist_ok=True)
        deck = make_load_release_ac_deck(
            circuit_path=circuit_path,
            subckt_name=subckt_name,
            r2_val=r2,
            rfb_val=rfb,
            c6_val=c6,
            rbleed_val=rbleed,
            r9_val=r9,
            r10_val=r10,
            icc_sink_val=icc_sink,
            c3_val=c3,
            esr3_val=esr3,
            c7_val=c7,
            esr7_val=esr7,
            c8_val=c8,
            esr8_val=esr8,
            loop_mode=loop_mode,
            vin=vin,
            temp_c=temp_c,
            bf=bf,
            vaf=vaf,
            loads=loads,
        )
        exec_res = _run_ngspice(deck, ngspice_bin, sub_dir)
        if exec_res["returncode"] != 0:
            raw_results[loop_mode] = {"status": "ERROR", "stderr": exec_res["stderr"][-2000:]}
            continue

        mode_res: dict[str, Any] = {}
        for ld, ld_tag in zip(loads, load_tags):
            l_path = sub_dir / f"loop_{ld_tag}.dat"
            if not l_path.is_file():
                mode_res[ld_tag] = {"status": "INVALID", "reason": f"missing {l_path.name}"}
                continue
            data, scale = _read_wrdata(l_path)
            analysis = _analyze_loop_data(data[scale], data[f"loop_real_{ld_tag}"], data[f"loop_imag_{ld_tag}"])
            analysis["load_a"] = ld
            mode_res[ld_tag] = analysis
        raw_results[loop_mode] = mode_res

    primary = raw_results.get("combined", {})
    diagnostic_outer = raw_results.get("outer", {})

    all_pm = []
    all_gm = []
    all_fc = []
    has_invalid = False
    has_error = False

    for ld_tag in load_tags:
        ld_res = primary.get(ld_tag, {})
        status = ld_res.get("status")
        if status == "INVALID":
            has_invalid = True
        elif status == "ERROR":
            has_error = True
        pm = ld_res.get("phase_margin_deg")
        if pm is not None:
            all_pm.append(pm)
        gm = ld_res.get("gain_margin_db")
        if gm is not None:
            all_gm.append(gm)
        fc = ld_res.get("crossover_hz")
        if fc is not None:
            all_fc.append(fc)

    min_pm = min(all_pm) if all_pm else None
    min_gm = min(all_gm) if all_gm else None
    max_fc = max(all_fc) if all_fc else None

    stability_pass = False
    if has_error:
        overall_status = "ERROR"
    elif has_invalid or min_pm is None or min_gm is None:
        overall_status = "INVALID"
    else:
        if min_pm >= PM_MIN_NOMINAL_DEG and min_gm >= GM_MIN_DB:
            overall_status = "PASS"
            stability_pass = True
        else:
            overall_status = "FAIL"

    out = {
        "status": overall_status,
        "stability_pass": stability_pass,
        "minimum_phase_margin_deg": min_pm,
        "minimum_gain_margin_db": min_gm,
        "max_crossover_hz": max_fc,
        "combined": primary,
        "diagnostic_outer": diagnostic_outer,
    }

    if temp_obj is not None:
        temp_obj.cleanup()

    return out


def evaluate_option_transient(
    circuit_path: Path,
    subckt_name: str,
    r2: float = 0.30,
    rfb: float = 10000.0,
    c6: float = 22e-9,
    rbleed: float = 1000.0,
    r9: float = 100.0,
    r10: float = 100.0,
    icc_sink: float = 0.0,
    c3: float = 47e-6,
    esr3: float = 5e-3,
    c7: float = 10e-6,
    esr7: float = 10e-3,
    c8: float = 100e-9,
    esr8: float = 50e-3,
    step_current: float = 0.025,
    ramp_time_s: float = 1e-6,
    vin: float = VIN_NOMINAL_V,
    temp_c: float = TEMP_NOMINAL_C,
    bf: float = BF_VENDOR_NOMINAL,
    vaf: float = VAF_VENDOR_NOMINAL,
    tmax: float = 10e-6,
    reltol: float = 1e-3,
    cshunt: float = 1e-15,
    ngspice_bin: str = DEFAULT_NGSPICE,
    work_dir: Path | None = None,
) -> dict[str, Any]:
    """Score transient load step and release for any load-release option."""
    temp_obj = None
    if work_dir is None:
        temp_obj = tempfile.TemporaryDirectory()
        work_dir = Path(temp_obj.name)

    tran_dir = work_dir / "transient"
    tran_dir.mkdir(parents=True, exist_ok=True)
    deck = make_load_release_tran_deck(
        circuit_path=circuit_path,
        subckt_name=subckt_name,
        r2_val=r2,
        rfb_val=rfb,
        c6_val=c6,
        rbleed_val=rbleed,
        r9_val=r9,
        r10_val=r10,
        icc_sink_val=icc_sink,
        c3_val=c3,
        esr3_val=esr3,
        c7_val=c7,
        esr7_val=esr7,
        c8_val=c8,
        esr8_val=esr8,
        step_current=step_current,
        ramp_time_s=ramp_time_s,
        vin=vin,
        temp_c=temp_c,
        bf=bf,
        vaf=vaf,
        tmax=tmax,
        reltol=reltol,
        cshunt=cshunt,
    )
    exec_res = _run_ngspice(deck, ngspice_bin, tran_dir)

    dat_path = tran_dir / "transient.dat"
    if not dat_path.is_file():
        if temp_obj is not None:
            temp_obj.cleanup()
        return {"status": "ERROR", "reason": "transient.dat not created", "stderr": exec_res["stderr"][-2000:]}

    data, scale = _read_wrdata(dat_path)
    times = data[scale]
    vcomp = data["v(vcomp)"]
    vcomp_fb = data["v(x_boost.vcomp_fb)"]
    vcomp_drv = data["v(x_boost.vcomp_drv)"]
    vce_q1 = data.get("vce_q1", [vin - v for v in vcomp_fb])
    p_supply = data["p_supply"]

    # Pre-step baseline (at t=9.9 ms) and full-load power (at t=19.9 ms)
    p_quiescent = _interpolate_waveform(times, p_supply, 0.0099)
    p_full_load = _interpolate_waveform(times, p_supply, 0.0199)

    # Score load step application (10 ms to 20 ms)
    step_scores = _score_segment(times, vcomp, 0.010, 0.020, band_v=0.001)

    # Score load release:
    # 1. Standard DYN-03 score from transition start (t=0.020 to 0.030)
    release_from_start = _score_segment(times, vcomp, 0.020, 0.030, band_v=0.001)

    # 2. Score from completion of the ramp (t = 0.020 + ramp_time_s)
    # Measured against initial DC baseline (vpre from before step, or vpre right before release)
    v_dc_nom = _interpolate_waveform(times, vcomp, 0.0099)
    t_ramp_end = 0.020 + ramp_time_s
    idx_after_ramp = [k for k, t in enumerate(times) if t >= t_ramp_end]
    last_out_ramp = t_ramp_end
    for k in idx_after_ramp:
        if abs(vcomp[k] - v_dc_nom) > 0.001:
            last_out_ramp = times[k]

    v_1ms_after_ramp = _interpolate_waveform(times, vcomp, t_ramp_end + 1e-3)
    dev_1ms_after_ramp_mv = (v_1ms_after_ramp - v_dc_nom) * 1000.0
    settle_after_ramp_ms = (last_out_ramp - t_ramp_end) * 1000.0

    release_from_ramp_end = {
        "dev_1ms_after_ramp_mv": dev_1ms_after_ramp_mv,
        "dev_1ms_pass": abs(dev_1ms_after_ramp_mv) <= DEV_1MS_MAX_MV,
        "settle_time_after_ramp_ms": settle_after_ramp_ms,
        "settle_pass": settle_after_ramp_ms <= SETTLING_TIME_MAX_MS,
    }

    # For firmware pre-ramping (ramp_time_s >= 10 us), pass can be achieved either from
    # ramp start or from ramp completion (permitted under ACQ-05 10 ms recovery budget).
    if ramp_time_s >= 10e-6:
        release_pass = (
            release_from_start["peak_dev_pass"]
            and (release_from_start["pass"] or (release_from_ramp_end["dev_1ms_pass"] and release_from_ramp_end["settle_pass"]))
        )
    else:
        release_pass = release_from_start["pass"]

    quiescent_power_mw = p_quiescent * 1000.0
    full_load_power_mw = p_full_load * 1000.0
    power_pass = quiescent_power_mw <= HOLD_POWER_MAX_MW

    transient_pass = step_scores["pass"] and release_pass and power_pass
    peak_to_peak_mv = (max(vcomp) - min(vcomp)) * 1000.0

    res = {
        "status": "PASS" if transient_pass else "FAIL",
        "transient_pass": transient_pass,
        "step": step_scores,
        "release": release_from_start,
        "release_from_ramp_end": release_from_ramp_end,
        "release_pass": release_pass,
        "quiescent_supply_power_mw": quiescent_power_mw,
        "full_load_supply_power_mw": full_load_power_mw,
        "power_pass": power_pass,
        "peak_to_peak_excursion_mv": peak_to_peak_mv,
        "vce_q1_min_v": min(vce_q1),
        "opa2310_output_min_v": min(vcomp_drv),
        "opa2310_output_max_v": max(vcomp_drv),
    }

    if temp_obj is not None:
        temp_obj.cleanup()

    return res


def evaluate_option_corners(
    circuit_path: Path,
    subckt_name: str,
    base_params: dict[str, float],
    step_current: float = 0.025,
    ngspice_bin: str = DEFAULT_NGSPICE,
    work_dir: Path | None = None,
) -> dict[str, Any]:
    """Run full 21-corner sweep over ENV-02, ENV-03, BF, and passive tolerances."""
    temp_obj = None
    if work_dir is None:
        temp_obj = tempfile.TemporaryDirectory()
        work_dir = Path(temp_obj.name)

    base = dict(DEFAULT_CANDIDATE_PARAMS)
    base.update(base_params)

    corner_specs: list[dict[str, Any]] = [
        {"name": "nominal", "over": {}},
        {"name": "vin_min_3.135v", "over": {"vin": VIN_MIN_V}},
        {"name": "vin_max_3.465v", "over": {"vin": VIN_MAX_V}},
        {"name": "temp_min_-15c", "over": {"temp_c": TEMP_MIN_C}},
        {"name": "temp_max_65c", "over": {"temp_c": TEMP_MAX_C}},
        {"name": "bjt_bf_100", "over": {"bf": 100.0}},
        {"name": "bjt_bf_500", "over": {"bf": 500.0}},
        {"name": "c3_minus_20pct", "over": {"c3": base["c3"] * 0.8}},
        {"name": "c3_plus_20pct", "over": {"c3": base["c3"] * 1.2}},
        {"name": "esr3_0.2x", "over": {"esr3": base["esr3"] * 0.2}},
        {"name": "esr3_5.0x", "over": {"esr3": base["esr3"] * 5.0}},
        {"name": "c7_minus_20pct", "over": {"c7": base["c7"] * 0.8}},
        {"name": "c7_plus_20pct", "over": {"c7": base["c7"] * 1.2}},
        {"name": "esr7_0.2x", "over": {"esr7": base["esr7"] * 0.2}},
        {"name": "esr7_5.0x", "over": {"esr7": base["esr7"] * 5.0}},
        {"name": "r2_minus_10pct", "over": {"r2": base["r2"] * 0.9}},
        {"name": "r2_plus_10pct", "over": {"r2": base["r2"] * 1.1}},
        {"name": "rfb_minus_1pct", "over": {"rfb": base["rfb"] * 0.99}},
        {"name": "rfb_plus_1pct", "over": {"rfb": base["rfb"] * 1.01}},
        {"name": "c6_minus_10pct", "over": {"c6": base["c6"] * 0.9}},
        {"name": "c6_plus_10pct", "over": {"c6": base["c6"] * 1.1}},
    ]

    corner_results = []
    all_pm = []
    all_gm = []
    all_pass = True

    for spec in corner_specs:
        p = dict(base)
        c_vin = VIN_NOMINAL_V
        c_temp = TEMP_NOMINAL_C
        c_bf = BF_VENDOR_NOMINAL
        c_vaf = VAF_VENDOR_NOMINAL

        for k, v in spec["over"].items():
            if k == "vin":
                c_vin = v
            elif k == "temp_c":
                c_temp = v
            elif k == "bf":
                c_bf = v
            elif k == "vaf":
                c_vaf = v
            else:
                p[k] = v

        c_dir = work_dir / spec["name"]
        res = evaluate_option_stability(
            circuit_path=circuit_path,
            subckt_name=subckt_name,
            r2=p["r2"],
            rfb=p["rfb"],
            c6=p["c6"],
            rbleed=p.get("rbleed", 1000.0),
            r9=p.get("r9", 100.0),
            r10=p.get("r10", 100.0),
            icc_sink=p.get("icc_sink", 0.0),
            c3=p["c3"],
            esr3=p["esr3"],
            c7=p["c7"],
            esr7=p["esr7"],
            c8=p["c8"],
            esr8=p["esr8"],
            step_current=step_current,
            vin=c_vin,
            temp_c=c_temp,
            bf=c_bf,
            vaf=c_vaf,
            ngspice_bin=ngspice_bin,
            work_dir=c_dir,
        )

        min_pm = res.get("minimum_phase_margin_deg")
        min_gm = res.get("minimum_gain_margin_db")

        pass_corner = (
            min_pm is not None
            and min_gm is not None
            and min_pm >= PM_MIN_CORNER_DEG
            and min_gm >= GM_MIN_DB
            and res.get("status") in ("PASS", "FAIL")
        )

        if not pass_corner:
            all_pass = False

        if min_pm is not None:
            all_pm.append(min_pm)
        if min_gm is not None:
            all_gm.append(min_gm)

        corner_entry = {
            "corner_name": spec["name"],
            "pass": pass_corner,
            "phase_margin_deg": min_pm,
            "gain_margin_db": min_gm,
            "crossover_hz": res.get("max_crossover_hz"),
            "status": "PASS" if pass_corner else "FAIL",
        }
        corner_results.append(corner_entry)

    report = {
        "status": "PASS" if all_pass else "FAIL",
        "corners_pass": all_pass,
        "corners_evaluated_count": len(corner_results),
        "minimum_phase_margin_deg": min(all_pm) if all_pm else None,
        "minimum_gain_margin_db": min(all_gm) if all_gm else None,
        "corner_pm_limit_deg": PM_MIN_CORNER_DEG,
        "corner_gm_limit_db": GM_MIN_DB,
        "opa2310_temperature_bounds": copy.deepcopy(OPA2310_TEMPERATURE_BOUNDS),
        "details": corner_results,
    }

    if temp_obj is not None:
        temp_obj.cleanup()

    return report


# ---------------------------------------------------------------------------
# Master Option Definitions and Runner
# ---------------------------------------------------------------------------

LOAD_RELEASE_OPTIONS: dict[str, dict[str, Any]] = {
    "baseline": {
        "name": "Baseline Dual-Feedback (Unipolar NPN)",
        "circuit_path": BASELINE_CIR,
        "subckt_name": "VCOMP_BOOSTER_DUAL_FB",
        "params": {"rbleed": 1000.0, "c3": 47e-6, "r2": 0.30, "rfb": 10000.0, "c6": 22e-9},
        "ramp_time_s": 1e-6,
        "description": "Baseline candidate with 47 uF reservoir, 1 kOhm bleed, and 1 us release edge. Demonstrates the unipolar follower cut-off residual (+2.36 mV at 1 ms).",
    },
    "option_1_push_pull": {
        "name": "Option 1: Complementary Push-Pull (MMBT3904 + MMBT3906)",
        "circuit_path": PUSH_PULL_CIR,
        "subckt_name": "VCOMP_BOOSTER_PUSH_PULL",
        "params": {"rbleed": 1000.0, "c3": 47e-6, "r2": 0.30, "rfb": 10000.0, "c6": 22e-9, "r10": 100.0},
        "ramp_time_s": 1e-6,
        "description": "NPN source with complementary PNP sink. Demonstrates that on a single 3.3V supply, V_EB across the PNP cannot exceed +0.25V, keeping it cut off and failing DYN-03.",
    },
    "option_2a_bleed_100r": {
        "name": "Option 2a: Reduced Bleed Resistor (100 Ohm)",
        "circuit_path": ACTIVE_SINK_CIR,
        "subckt_name": "VCOMP_BOOSTER_ACTIVE_SINK",
        "params": {"rbleed": 100.0, "icc_sink": 0.0, "c3": 47e-6, "r2": 0.30, "rfb": 10000.0, "c6": 22e-9},
        "ramp_time_s": 1e-6,
        "description": "R12 changed from 1 kOhm to 100 Ohm (hardware '100R opt'). 2.5 mA continuous bleed provides tau=5.7 ms discharge, keeping Q1 forward-biased and passing all specs.",
    },
    "option_2b_bleed_200r": {
        "name": "Option 2b: Reduced Bleed Resistor (200 Ohm)",
        "circuit_path": ACTIVE_SINK_CIR,
        "subckt_name": "VCOMP_BOOSTER_ACTIVE_SINK",
        "params": {"rbleed": 200.0, "icc_sink": 0.0, "c3": 47e-6, "r2": 0.30, "rfb": 10000.0, "c6": 22e-9},
        "ramp_time_s": 1e-6,
        "description": "R12 changed to 200 Ohm. 1.25 mA continuous bleed, 4.67 mW quiescent power, passing DYN-03 with 0.44 ms settling.",
    },
    "option_2c_bleed_330r": {
        "name": "Option 2c: Reduced Bleed Resistor (330 Ohm)",
        "circuit_path": ACTIVE_SINK_CIR,
        "subckt_name": "VCOMP_BOOSTER_ACTIVE_SINK",
        "params": {"rbleed": 330.0, "icc_sink": 0.0, "c3": 47e-6, "r2": 0.30, "rfb": 10000.0, "c6": 22e-9},
        "ramp_time_s": 1e-6,
        "description": "R12 changed to 330 Ohm. 0.76 mA bleed, 3.05 mW power, passing DYN-03 with 0.46 ms settling.",
    },
    "option_2d_cc_sink_2.5ma": {
        "name": "Option 2d: Active Constant-Current Sink (2.5 mA)",
        "circuit_path": ACTIVE_SINK_CIR,
        "subckt_name": "VCOMP_BOOSTER_ACTIVE_SINK",
        "params": {"rbleed": 1000.0, "icc_sink": 0.0025, "c3": 47e-6, "r2": 0.30, "rfb": 10000.0, "c6": 22e-9},
        "ramp_time_s": 1e-6,
        "description": "Active 2.5 mA CC sink with 1 kOhm bleed. Equivalent pull-down current to 100 Ohm bleed, but requires active circuitry.",
    },
    "option_3a_reduced_cap_10u": {
        "name": "Option 3a: Reduced Reservoir Capacitance (C3 = 10 uF)",
        "circuit_path": REDUCED_CAP_CIR,
        "subckt_name": "VCOMP_BOOSTER_REDUCED_CAP",
        "params": {"rbleed": 1000.0, "c3": 10e-6, "r2": 0.30, "rfb": 10000.0, "c6": 22e-9},
        "ramp_time_s": 1e-6,
        "description": "C3 reduced to 10 uF. Passes transient (0.085 mV 1ms residual), but FAILS DYN-01 stability (PM erodes to 44.2 deg, corner 25.1 deg).",
    },
    "option_3b_reduced_cap_4.7u": {
        "name": "Option 3b: Reduced Reservoir Capacitance (C3 = 4.7 uF)",
        "circuit_path": REDUCED_CAP_CIR,
        "subckt_name": "VCOMP_BOOSTER_REDUCED_CAP",
        "params": {"rbleed": 1000.0, "c3": 4.7e-6, "r2": 0.30, "rfb": 10000.0, "c6": 22e-9},
        "ramp_time_s": 1e-6,
        "description": "C3 reduced to 4.7 uF. Passes transient, but FAILS DYN-01 stability (PM erodes to 38.7 deg).",
    },
    "option_3c_reduced_cap_2.2u": {
        "name": "Option 3c: Reduced Reservoir Capacitance (C3 = 2.2 uF)",
        "circuit_path": REDUCED_CAP_CIR,
        "subckt_name": "VCOMP_BOOSTER_REDUCED_CAP",
        "params": {"rbleed": 1000.0, "c3": 2.2e-6, "r2": 0.30, "rfb": 10000.0, "c6": 22e-9},
        "ramp_time_s": 1e-6,
        "description": "C3 reduced to 2.2 uF. Passes transient, but FAILS DYN-01 stability (PM erodes to 35.7 deg).",
    },
    "option_4a_fw_ramp_100u": {
        "name": "Option 4a: Firmware Pre-Ramping (Tramp = 100 us)",
        "circuit_path": BASELINE_CIR,
        "subckt_name": "VCOMP_BOOSTER_DUAL_FB",
        "params": {"rbleed": 1000.0, "c3": 47e-6, "r2": 0.30, "rfb": 10000.0, "c6": 22e-9},
        "ramp_time_s": 100e-6,
        "description": "Firmware pre-ramps load down over 100 us before switch transition. Insufficient time; residual remains at +1.66 mV after ramp.",
    },
    "option_4b_fw_ramp_500u": {
        "name": "Option 4b: Firmware Pre-Ramping (Tramp = 500 us)",
        "circuit_path": BASELINE_CIR,
        "subckt_name": "VCOMP_BOOSTER_DUAL_FB",
        "params": {"rbleed": 1000.0, "c3": 47e-6, "r2": 0.30, "rfb": 10000.0, "c6": 22e-9},
        "ramp_time_s": 500e-6,
        "description": "Firmware pre-ramps load down over 500 us. Peak overshoot only +3.06 mV, 1ms residual +0.039 mV, settling 0.48 ms. Fully PASSES within ACQ-05 10 ms budget.",
    },
    "option_4c_fw_ramp_1000u": {
        "name": "Option 4c: Firmware Pre-Ramping (Tramp = 1000 us)",
        "circuit_path": BASELINE_CIR,
        "subckt_name": "VCOMP_BOOSTER_DUAL_FB",
        "params": {"rbleed": 1000.0, "c3": 47e-6, "r2": 0.30, "rfb": 10000.0, "c6": 22e-9},
        "ramp_time_s": 1000e-6,
        "description": "Firmware pre-ramps load down over 1.0 ms. Peak overshoot only +1.69 mV, 1ms residual +0.022 mV, settling 0.16 ms. Zero hardware changes required.",
    },
}


def evaluate_candidate_option(
    option_key: str,
    skip_corners: bool = False,
    ngspice_bin: str = DEFAULT_NGSPICE,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Qualify one candidate option across DYN-01, DYN-03, PWR-01, and corners."""
    if option_key not in LOAD_RELEASE_OPTIONS:
        raise ValueError(f"Unknown option key: {option_key}. Available: {list(LOAD_RELEASE_OPTIONS.keys())}")

    opt = LOAD_RELEASE_OPTIONS[option_key]
    circuit_path = opt["circuit_path"]
    subckt_name = opt["subckt_name"]
    params = dict(opt["params"])
    ramp_time_s = opt.get("ramp_time_s", 1e-6)

    # 1. Stability evaluation
    stability = evaluate_option_stability(
        circuit_path=circuit_path,
        subckt_name=subckt_name,
        r2=params.get("r2", 0.30),
        rfb=params.get("rfb", 10000.0),
        c6=params.get("c6", 22e-9),
        rbleed=params.get("rbleed", 1000.0),
        r9=params.get("r9", 100.0),
        r10=params.get("r10", 100.0),
        icc_sink=params.get("icc_sink", 0.0),
        c3=params.get("c3", 47e-6),
        esr3=params.get("esr3", 5e-3),
        c7=params.get("c7", 10e-6),
        esr7=params.get("esr7", 10e-3),
        c8=params.get("c8", 100e-9),
        esr8=params.get("esr8", 50e-3),
        step_current=0.025,
        ngspice_bin=ngspice_bin,
        work_dir=output_dir / "stability" if output_dir else None,
    )

    # 2. Transient evaluation
    transient = evaluate_option_transient(
        circuit_path=circuit_path,
        subckt_name=subckt_name,
        r2=params.get("r2", 0.30),
        rfb=params.get("rfb", 10000.0),
        c6=params.get("c6", 22e-9),
        rbleed=params.get("rbleed", 1000.0),
        r9=params.get("r9", 100.0),
        r10=params.get("r10", 100.0),
        icc_sink=params.get("icc_sink", 0.0),
        c3=params.get("c3", 47e-6),
        esr3=params.get("esr3", 5e-3),
        c7=params.get("c7", 10e-6),
        esr7=params.get("esr7", 10e-3),
        c8=params.get("c8", 100e-9),
        esr8=params.get("esr8", 50e-3),
        step_current=0.025,
        ramp_time_s=ramp_time_s,
        ngspice_bin=ngspice_bin,
        work_dir=output_dir / "transient" if output_dir else None,
    )

    # 3. Corner sweep evaluation
    corners = None
    corners_pass = True
    if not skip_corners:
        corners = evaluate_option_corners(
            circuit_path=circuit_path,
            subckt_name=subckt_name,
            base_params=params,
            step_current=0.025,
            ngspice_bin=ngspice_bin,
            work_dir=output_dir / "corners" if output_dir else None,
        )
        corners_pass = corners.get("corners_pass", False)

    stability_pass = stability.get("stability_pass", False)
    transient_pass = transient.get("transient_pass", False)
    overall_pass = stability_pass and transient_pass and corners_pass

    step = transient.get("step", {})
    release = transient.get("release", {})
    comb_0 = stability.get("combined", {}).get("0ma", {})
    comb_full = stability.get("combined", {}).get("25ma", {})

    return {
        "option_key": option_key,
        "name": opt["name"],
        "description": opt["description"],
        "circuit_path": str(circuit_path),
        "parameters": params,
        "ramp_time_s": ramp_time_s,
        "status": "PASS" if overall_pass else "FAIL",
        "stability_pass": stability_pass,
        "transient_pass": transient_pass,
        "corners_pass": corners_pass,
        "metrics": {
            "step_peak_dev_mv": step.get("peak_dev_mv"),
            "step_dev_1ms_mv": step.get("dev_1ms_mv"),
            "step_settle_time_ms": step.get("settle_time_ms"),
            "step_pass": step.get("pass"),
            "release_peak_dev_mv": release.get("peak_dev_mv"),
            "release_dev_1ms_mv": release.get("dev_1ms_mv"),
            "release_settle_time_ms": release.get("settle_time_ms"),
            "release_pass": transient.get("release_pass"),
            "dev_1ms_after_ramp_mv": transient.get("release_from_ramp_end", {}).get("dev_1ms_after_ramp_mv"),
            "settle_time_after_ramp_ms": transient.get("release_from_ramp_end", {}).get("settle_time_after_ramp_ms"),
            "complete_loop_pm_0ma_deg": comb_0.get("phase_margin_deg"),
            "complete_loop_pm_25ma_deg": comb_full.get("phase_margin_deg"),
            "complete_loop_crossover_0ma_hz": comb_0.get("crossover_hz"),
            "complete_loop_crossover_25ma_hz": comb_full.get("crossover_hz"),
            "minimum_phase_margin_deg": stability.get("minimum_phase_margin_deg"),
            "minimum_gain_margin_db": stability.get("minimum_gain_margin_db"),
            "quiescent_power_mw": transient.get("quiescent_supply_power_mw"),
            "full_load_power_mw": transient.get("full_load_supply_power_mw"),
            "corners_min_pm_deg": corners.get("minimum_phase_margin_deg") if corners else None,
            "corners_min_gm_db": corners.get("minimum_gain_margin_db") if corners else None,
        },
        "stability_details": stability,
        "transient_details": transient,
        "corners_details": corners,
    }


def evaluate_all_load_release_options(
    skip_corners: bool = False,
    ngspice_bin: str = DEFAULT_NGSPICE,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Systematically run and compare all load-release fix options."""
    if output_dir:
        output_dir.mkdir(parents=True, exist_ok=True)

    results: dict[str, Any] = {}
    for key in LOAD_RELEASE_OPTIONS:
        opt_dir = output_dir / key if output_dir else None
        res = evaluate_candidate_option(
            option_key=key,
            skip_corners=skip_corners,
            ngspice_bin=ngspice_bin,
            output_dir=opt_dir,
        )
        results[key] = res

    report = {
        "title": "Compliance Booster Load-Release Fix Options Comparison (Package C2)",
        "options_evaluated_count": len(results),
        "options": results,
    }

    if output_dir:
        json_path = output_dir / "booster_load_release_report.json"
        json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


def format_comparison_table(report: dict[str, Any]) -> str:
    """Format structured comparison table of all options."""
    opts = report.get("options", {})
    lines = []
    lines.append("=" * 135)
    lines.append(f"{'Option Key / Name':<42s} | {'Step Pk':>8s} | {'Rel Pk':>8s} | {'Rel 1ms':>8s} | {'Rel Set':>8s} | {'PM 0mA':>7s} | {'PM 25mA':>7s} | {'Min GM':>7s} | {'P_q (mW)':>8s} | {'Corners':>7s} | {'Verdict':>7s}")
    lines.append("-" * 135)

    for key, res in opts.items():
        m = res.get("metrics", {})
        name = res.get("name", key)[:40]
        step_pk = f"{m.get('step_peak_dev_mv', 0):+.2f}mV" if m.get('step_peak_dev_mv') is not None else "N/A"
        rel_pk = f"{m.get('release_peak_dev_mv', 0):+.2f}mV" if m.get('release_peak_dev_mv') is not None else "N/A"
        
        # For ramped options, report residual from ramp completion if available
        if res.get("ramp_time_s", 1e-6) >= 10e-6 and m.get("dev_1ms_after_ramp_mv") is not None:
            rel_1ms = f"{m.get('dev_1ms_after_ramp_mv'):+.3f}mV"
            rel_set = f"{m.get('settle_time_after_ramp_ms'):.2f}ms"
        else:
            rel_1ms = f"{m.get('release_dev_1ms_mv', 0):+.3f}mV" if m.get('release_dev_1ms_mv') is not None else "N/A"
            rel_set = f"{m.get('release_settle_time_ms', 0):.2f}ms" if m.get('release_settle_time_ms') is not None else "N/A"

        pm_0 = f"{m.get('complete_loop_pm_0ma_deg', 0):.1f}°" if m.get('complete_loop_pm_0ma_deg') is not None else "N/A"
        pm_full = f"{m.get('complete_loop_pm_25ma_deg', 0):.1f}°" if m.get('complete_loop_pm_25ma_deg') is not None else "N/A"
        min_gm = f"{m.get('minimum_gain_margin_db', 0):.1f}dB" if m.get('minimum_gain_margin_db') is not None else "N/A"
        pq = f"{m.get('quiescent_power_mw', 0):.2f}" if m.get('quiescent_power_mw') is not None else "N/A"
        corners_str = "PASS" if res.get("corners_pass") else "FAIL"
        verdict = res.get("status", "FAIL")

        lines.append(f"{name:<42s} | {step_pk:>8s} | {rel_pk:>8s} | {rel_1ms:>8s} | {rel_set:>8s} | {pm_0:>7s} | {pm_full:>7s} | {min_gm:>7s} | {pq:>8s} | {corners_str:>7s} | {verdict:>7s}")

    lines.append("=" * 135)
    lines.append("Limits: Step Peak <= 20 mV | Rel Peak <= 20 mV | Rel 1ms Residual <= 1.0 mV | Rel Settle <= 1.0 ms | PM >= 60° (Nom) / 45° (Corner) | GM >= 10 dB | Pq <= 50 mW")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Compliance booster load-release fix diagnostics.")
    parser.add_argument("--all", action="store_true", help="Evaluate all candidate options.")
    parser.add_argument("--option", type=str, choices=list(LOAD_RELEASE_OPTIONS.keys()), help="Evaluate single option.")
    parser.add_argument("--skip-corners", action="store_true", help="Skip 21-corner sweeps for faster evaluation.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_ROOT, help="Directory to save artifacts.")
    parser.add_argument("--ngspice-bin", type=str, default=DEFAULT_NGSPICE, help="ngspice binary path.")
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)

    if args.option:
        print(f"Evaluating single option: {args.option}...")
        res = evaluate_candidate_option(
            option_key=args.option,
            skip_corners=args.skip_corners,
            ngspice_bin=args.ngspice_bin,
            output_dir=args.output_dir / args.option,
        )
        report = {"options": {args.option: res}}
    else:
        print(f"Evaluating all {len(LOAD_RELEASE_OPTIONS)} load-release fix options...")
        report = evaluate_all_load_release_options(
            skip_corners=args.skip_corners,
            ngspice_bin=args.ngspice_bin,
            output_dir=args.output_dir,
        )

    table = format_comparison_table(report)
    print("\n" + table + "\n")

    json_path = args.output_dir / "booster_load_release_report.json"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Saved JSON report to {json_path}")

    # Return 0 if at least one leading option passes, else 1
    has_pass = any(o.get("status") == "PASS" for o in report.get("options", {}).values())
    return 0 if has_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
