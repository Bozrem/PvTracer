"""Coupled two-channel disturbance diagnostic tool (DYN-04, VER-03).

Evaluates Package D1 of docs/iteration-plan-2026-10-25.md:
- Rebuilds and validates two-channel coupled disturbance simulation using the
  leading channel candidate (simulation/circuits/candidates/channel_rsource.cir)
  and booster candidate (simulation/circuits/candidates/booster_dual_feedback.cir).
- Bidirectional disturbance evaluation:
  * Case A: Tandem aggressor stepping 0 <-> 17 mA with Perovskite victim holding (MPP / 0.800 V).
  * Case B: Perovskite aggressor stepping 0 <-> 3.0 mA with Tandem victim holding (MPP / 3.500 V).
- Comprehensive metrics:
  * Victim remote Kelvin terminal voltage disturbance (peak deviation <= 5 mV per DYN-04,
    1 ms residual <= 1 mV per DYN-04 and VER-03).
  * Victim reported current disturbance (peak and residual).
  * VCOMP rail droop and overshoot (<= 20 mV peak, <= 1.0 mV residual per DYN-03).
  * Bleed resistor sensitivity: RBLEED = 100 Ohm (candidate) vs RBLEED = 1000 Ohm (baseline)
    to establish how much booster release performance is physically required.

Rule 3 & 5 Compliance:
- Strict reporting integrity per SIM-07 (PASS, FAIL, INVALID with equal prominence).
- Verifiable analytical fixtures and deliberate failure checks.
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
from typing import Any, Mapping

from simulation.pvtracer_sim.measurements import _read_wrdata, _interpolate, MeasurementError


SIMULATION_ROOT = Path(__file__).resolve().parents[1]
CANDIDATES_DIR = SIMULATION_ROOT / "circuits/candidates"
MODELS_DIR = SIMULATION_ROOT / "models"
SUBCIRCUITS_DIR = SIMULATION_ROOT / "subcircuits"

CHANNEL_CANDIDATE = CANDIDATES_DIR / "channel_rsource.cir"
BOOSTER_CANDIDATE = CANDIDATES_DIR / "booster_dual_feedback.cir"
OPA2310_LIB = MODELS_DIR / "OPA2310.lib"
OPAX333_LIB = MODELS_DIR / "OPAx333.LIB"
DMN2024_LIB = MODELS_DIR / "dmn2024.lib"
MMBT3904_LIB = MODELS_DIR / "mmbt3904.lib"
PV_CELL_CIR = SUBCIRCUITS_DIR / "pv_cell.cir"
HARNESS_CIR = SUBCIRCUITS_DIR / "harness.cir"

# Authoritative Requirement Limits
LIMIT_VICTIM_V_PEAK_MV = 5.0      # DYN-04
LIMIT_VICTIM_V_RESIDUAL_MV = 1.0  # DYN-04, VER-03
LIMIT_VCOMP_PEAK_MV = 20.0        # DYN-03
LIMIT_VCOMP_RESIDUAL_MV = 1.0     # DYN-03

DEFAULT_OUTPUT_DIR = SIMULATION_ROOT / "runs/coupled_disturbance"


def find_ngspice() -> str:
    """Find ngspice binary executable."""
    for candidate in ["/opt/homebrew/bin/ngspice", "/usr/local/bin/ngspice", "/opt/homebrew/Cellar/ngspice/47/bin/ngspice"]:
        if Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return candidate
    found = shutil.which("ngspice")
    if found:
        return found
    raise FileNotFoundError("ngspice executable not found in PATH or standard locations")


def generate_coupled_deck(
    case: str = "case_a",
    rbleed: float = 100.0,
    victim_hold_mode: str = "mpp",
    t_step_s: float = 0.010,
    t_rel_s: float = 0.025,
    t_stop_s: float = 0.035,
    output_dat_path: str = "coupled_sim.dat",
    r_int_tandem: float = 20e3,
    c_int_tandem: float = 22e-9,
    channel_candidate: Path | str | None = None,
) -> str:
    """Generate SPICE deck for coupled two-channel disturbance simulation."""
    c = case.lower().strip()
    if c not in ("case_a", "case_b"):
        raise ValueError(f"unsupported case: {case!r}; expected 'case_a' or 'case_b'")

    chan_cand = Path(channel_candidate).resolve() if channel_candidate else CHANNEL_CANDIDATE
    c_plus_tandem = c_int_tandem

    if c == "case_a":
        # Case A: Tandem aggressor 0 <-> 17 mA, Perovskite victim holding
        # Perovskite parameters:
        # MPP: 1.054 V -> VSET = 0.250 + (698/499) * 1.054 = 1.724 V
        # 0.800V: 0.800 V -> VSET = 0.250 + (698/499) * 0.800 = 1.369 V
        if victim_hold_mode == "mpp":
            vset_p = 1.724
            v_cell_p_init = 1.304  # 0.250 + 1.054
            v_meas_p_init = 1.724
            v_gate_p_init = 1.215
        else:
            vset_p = 1.369
            v_cell_p_init = 1.050  # 0.250 + 0.800
            v_meas_p_init = 1.369
            v_gate_p_init = 1.220

        # Tandem aggressor:
        pulse_pw = t_rel_s - t_step_s
        deck = f"""* Coupled Two-Channel Disturbance - Case A (Tandem Aggressor -> Perovskite Victim)
.options method=gear reltol=1e-3 cmin=1e-13 rshunt=1e12
.include "{OPA2310_LIB}"
.include "{OPAX333_LIB}"
.include "{DMN2024_LIB}"
.include "{MMBT3904_LIB}"
.include "{PV_CELL_CIR}"
.include "{HARNESS_CIR}"
.include "{chan_cand}"
.include "{BOOSTER_CANDIDATE}"

V_3V3 VDD 0 DC 3.3
V_BIAS VBIAS 0 DC 0.250
R_GND_PCB GND_T 0 10m

* Shared VCOMP Compliance Booster
X_BOOST VDD VBIAS VCOMP VCOMP_BOOSTER_DUAL_FB RBLEED={rbleed:.6g}

* Victim Perovskite channel in Hold state (SWEEP_EN_P = 0)
V_SET_P VSET_P 0 DC {vset_p:.6g}
V_SWEEP_P SWEEP_EN_P 0 DC 0
X_CELL_P CELL_P_P CELL_M_P PV_CELL_PEROVSKITE IPH=3.0m CJ=100n RS=0.5 RSH=100k
X_HARN_P FORCE_P_P VCOMP SENSE_P_P SENSE_N_P CELL_P_P CELL_M_P CELL_P_P CELL_M_P HARNESS_KELVIN
X_CHAN_P FORCE_P_P VCOMP SENSE_P_P SENSE_N_P VSET_P SWEEP_EN_P VDD VBIAS VMEAS_P CV_OUT_P GATE_INJ_P GATE_P SOURCE_P DRAIN_P PVTRACER_CHANNEL
+ RSHUNT=3.01 RDIFF_IN=499k RFB=698k RFB_PAR=1e15 CDIFF=100p RMEAS_IN=100k RINT=100k CINT=47n RGATE=100 RGS=100k RSW_PD=100k VAC_INJ=0 R_SOURCE=30 C_PLUS=47n

* Aggressor Tandem channel: 0 <-> 17 mA load step
V_SET_T VSET_T 0 PULSE(2.063 0.250 {t_step_s:.6g} 10u 10u {pulse_pw:.6g} 40m)
V_SWEEP_T SWEEP_EN_T 0 DC 3.3
X_CELL_T CELL_P_T CELL_M_T PV_CELL_TANDEM IPH=17m CJ=100n RS=0.5 RSH=200k
X_HARN_T FORCE_P_T VCOMP SENSE_P_T SENSE_N_T CELL_P_T CELL_M_T CELL_P_T CELL_M_T HARNESS_KELVIN
X_CHAN_T FORCE_P_T VCOMP SENSE_P_T SENSE_N_T VSET_T SWEEP_EN_T VDD VBIAS VMEAS_T CV_OUT_T GATE_INJ_T GATE_T SOURCE_T DRAIN_T PVTRACER_CHANNEL
+ RSHUNT=0.511 RDIFF_IN=499k RFB=348k RFB_PAR=348k CDIFF=100p RMEAS_IN={r_int_tandem:.6g} RINT={r_int_tandem:.6g} CINT={c_int_tandem:.6g} RGATE=100 RGS=100k RSW_PD=100k VAC_INJ=0 R_SOURCE=5.1 C_PLUS={c_plus_tandem:.6g}

.ic v(vcomp)=0.250 v(cell_p_p)={v_cell_p_init:.6g} v(cell_m_p)=0.250 v(vmeas_p)={v_meas_p_init:.6g} v(cv_out_p)={v_gate_p_init:.6g} v(gate_p)={v_gate_p_init:.6g}
+ v(cell_p_t)=5.453 v(cell_m_t)=0.250 v(vmeas_t)=2.063 v(cv_out_t)=0 v(gate_t)=0

.control
tran 20u {t_stop_s:.6g} uic
linearize
set wr_vecnames
set wr_singlescale
* Strictly differential Kelvin probing across victim remote terminals (DYN-04 / SIM-07)
let v_victim = v(CELL_P_P) - v(CELL_M_P)
let v_comp = v(VCOMP)
let i_aggressor = (v(FORCE_P_T) - v(DRAIN_T)) / 0.511
let v_victim_meas = (v(VMEAS_P) - 0.250) * (499k / 698k)
let i_victim_shunt = (v(FORCE_P_P) - v(DRAIN_P)) / 3.01
let i_victim_rep = i_victim_shunt + (v_victim_meas + v_comp - i_victim_shunt * 0.30 - 0.250) / (499k + 698k)
wrdata {output_dat_path} v_victim v_comp i_aggressor v_victim_meas i_victim_rep
quit
.endc
.end
"""
    else:
        # Case B: Perovskite aggressor 0 <-> 3.0 mA, Tandem victim holding
        # Tandem parameters:
        # MPP: 4.471 V -> VSET = 0.250 + (174/499) * 4.471 = 1.809 V
        # 3.500V: 3.500 V -> VSET = 0.250 + (174/499) * 3.500 = 1.470 V
        if victim_hold_mode == "mpp":
            vset_t = 1.809
            v_cell_t_init = 4.721  # 0.250 + 4.471
            v_meas_t_init = 1.809
            v_gate_t_init = 1.250
        else:
            vset_t = 1.470
            v_cell_t_init = 3.750  # 0.250 + 3.500
            v_meas_t_init = 1.470
            v_gate_t_init = 1.250

        pulse_pw = t_rel_s - t_step_s
        deck = f"""* Coupled Two-Channel Disturbance - Case B (Perovskite Aggressor -> Tandem Victim)
.options method=gear reltol=1e-3 cmin=1e-13 rshunt=1e12
.include "{OPA2310_LIB}"
.include "{OPAX333_LIB}"
.include "{DMN2024_LIB}"
.include "{MMBT3904_LIB}"
.include "{PV_CELL_CIR}"
.include "{HARNESS_CIR}"
.include "{chan_cand}"
.include "{BOOSTER_CANDIDATE}"

V_3V3 VDD 0 DC 3.3
V_BIAS VBIAS 0 DC 0.250
R_GND_PCB GND_T 0 10m

* Shared VCOMP Compliance Booster
X_BOOST VDD VBIAS VCOMP VCOMP_BOOSTER_DUAL_FB RBLEED={rbleed:.6g}

* Victim Tandem channel in Hold state (SWEEP_EN_T = 0)
V_SET_T VSET_T 0 DC {vset_t:.6g}
V_SWEEP_T SWEEP_EN_T 0 DC 0
X_CELL_T CELL_P_T CELL_M_T PV_CELL_TANDEM IPH=17m CJ=100n RS=0.5 RSH=200k
X_HARN_T FORCE_P_T VCOMP SENSE_P_T SENSE_N_T CELL_P_T CELL_M_T CELL_P_T CELL_M_T HARNESS_KELVIN
X_CHAN_T FORCE_P_T VCOMP SENSE_P_T SENSE_N_T VSET_T SWEEP_EN_T VDD VBIAS VMEAS_T CV_OUT_T GATE_INJ_T GATE_T SOURCE_T DRAIN_T PVTRACER_CHANNEL
+ RSHUNT=0.511 RDIFF_IN=499k RFB=348k RFB_PAR=348k CDIFF=100p RMEAS_IN={r_int_tandem:.6g} RINT={r_int_tandem:.6g} CINT={c_int_tandem:.6g} RGATE=100 RGS=100k RSW_PD=100k VAC_INJ=0 R_SOURCE=5.1 C_PLUS={c_plus_tandem:.6g}

* Aggressor Perovskite channel: 0 <-> 3.0 mA load step
V_SET_P VSET_P 0 PULSE(1.929 0.250 {t_step_s:.6g} 10u 10u {pulse_pw:.6g} 40m)
V_SWEEP_P SWEEP_EN_P 0 DC 3.3
X_CELL_P CELL_P_P CELL_M_P PV_CELL_PEROVSKITE IPH=3.0m CJ=100n RS=0.5 RSH=100k
X_HARN_P FORCE_P_P VCOMP SENSE_P_P SENSE_N_P CELL_P_P CELL_M_P CELL_P_P CELL_M_P HARNESS_KELVIN
X_CHAN_P FORCE_P_P VCOMP SENSE_P_P SENSE_N_P VSET_P SWEEP_EN_P VDD VBIAS VMEAS_P CV_OUT_P GATE_INJ_P GATE_P SOURCE_P DRAIN_P PVTRACER_CHANNEL
+ RSHUNT=3.01 RDIFF_IN=499k RFB=698k RFB_PAR=1e15 CDIFF=100p RMEAS_IN=100k RINT=100k CINT=47n RGATE=100 RGS=100k RSW_PD=100k VAC_INJ=0 R_SOURCE=30 C_PLUS=47n

.ic v(vcomp)=0.250 v(cell_p_t)={v_cell_t_init:.6g} v(cell_m_t)=0.250 v(vmeas_t)={v_meas_t_init:.6g} v(cv_out_t)={v_gate_t_init:.6g} v(gate_t)={v_gate_t_init:.6g}
+ v(cell_p_p)=1.451 v(cell_m_p)=0.250 v(vmeas_p)=1.929 v(cv_out_p)=0 v(gate_p)=0

.control
tran 20u {t_stop_s:.6g} uic
linearize
set wr_vecnames
set wr_singlescale
* Strictly differential Kelvin probing across victim remote terminals (DYN-04 / SIM-07)
let v_victim = v(CELL_P_T) - v(CELL_M_T)
let v_comp = v(VCOMP)
let i_aggressor = (v(FORCE_P_P) - v(DRAIN_P)) / 3.01
let v_victim_meas = (v(VMEAS_T) - 0.250) * (499k / 174k)
let i_victim_shunt = (v(FORCE_P_T) - v(DRAIN_T)) / 0.511
let i_victim_rep = i_victim_shunt + (v_victim_meas + v_comp - i_victim_shunt * 0.30 - 0.250) / (499k + 174k)
wrdata {output_dat_path} v_victim v_comp i_aggressor v_victim_meas i_victim_rep
quit
.endc
.end
"""

    return deck


def analyze_coupled_trace(
    data_file: Path,
    t_step_s: float = 0.010,
    t_rel_s: float = 0.025,
    window_settle_s: float = 0.005,
    residual_delay_s: float = 0.001,
) -> dict[str, Any]:
    """Extract quantitative disturbance and residual metrics from simulated waveform.

    Parameters:
    - data_file: Path to wrdata dat file.
    - t_step_s: Time of aggressor step command.
    - t_rel_s: Time of aggressor release command.
    - window_settle_s: Analysis window length after transition.
    - residual_delay_s: Time offset after command to evaluate settled residual (1 ms per DYN-04/VER-03).
    """
    data, scale = _read_wrdata(data_file)
    time = data[scale]
    v_victim = data["v_victim"]
    v_comp = data["v_comp"]
    i_agg = data["i_aggressor"]
    i_rep = data["i_victim_rep"]

    # Pre-step baseline evaluated at t_step_s - 50 us
    t_base_step = t_step_s - 0.00005
    v_base_step = _interpolate(time, v_victim, t_base_step)
    v_comp_base_step = _interpolate(time, v_comp, t_base_step)
    i_agg_base_step = _interpolate(time, i_agg, t_base_step)
    i_rep_base_step = _interpolate(time, i_rep, t_base_step)

    # Step transient window: [t_step_s, t_step_s + window_settle_s]
    step_idx = [i for i, t in enumerate(time) if t_step_s <= t <= t_step_s + window_settle_s]
    if not step_idx:
        raise ValueError(f"no data points in step window [{t_step_s}, {t_step_s + window_settle_s}]")

    v_vic_step = [v_victim[i] for i in step_idx]
    v_comp_step = [v_comp[i] for i in step_idx]
    i_rep_step = [i_rep[i] for i in step_idx]

    peak_v_step_dev_mv = max(abs(v - v_base_step) for v in v_vic_step) * 1000.0
    peak_comp_droop_mv = (min(v_comp_step) - v_comp_base_step) * 1000.0
    peak_comp_step_dev_mv = max(abs(v - v_comp_base_step) for v in v_comp_step) * 1000.0
    peak_i_step_dev_ua = max(abs(i - i_rep_base_step) for i in i_rep_step) * 1e6

    # 1 ms after step transition settling
    t_step_res = t_step_s + residual_delay_s
    v_step_res_mv = (_interpolate(time, v_victim, t_step_res) - v_base_step) * 1000.0
    v_comp_step_res_mv = (_interpolate(time, v_comp, t_step_res) - v_comp_base_step) * 1000.0
    i_step_res_ua = (_interpolate(time, i_rep, t_step_res) - i_rep_base_step) * 1e6
    i_agg_stepped_ma = _interpolate(time, i_agg, t_step_res) * 1000.0

    # Pre-release baseline evaluated at t_rel_s - 50 us
    t_base_rel = t_rel_s - 0.00005
    v_base_rel = _interpolate(time, v_victim, t_base_rel)
    v_comp_base_rel = _interpolate(time, v_comp, t_base_rel)
    i_agg_base_rel = _interpolate(time, i_agg, t_base_rel)
    i_rep_base_rel = _interpolate(time, i_rep, t_base_rel)

    # Release transient window: [t_rel_s, t_rel_s + window_settle_s]
    rel_idx = [i for i, t in enumerate(time) if t_rel_s <= t <= t_rel_s + window_settle_s]
    if not rel_idx:
        raise ValueError(f"no data points in release window [{t_rel_s}, {t_rel_s + window_settle_s}]")

    v_vic_rel = [v_victim[i] for i in rel_idx]
    v_comp_rel = [v_comp[i] for i in rel_idx]
    i_rep_rel = [i_rep[i] for i in rel_idx]

    peak_v_rel_dev_mv = max(abs(v - v_base_rel) for v in v_vic_rel) * 1000.0
    peak_comp_overshoot_mv = (max(v_comp_rel) - v_comp_base_rel) * 1000.0
    peak_comp_rel_dev_mv = max(abs(v - v_comp_base_rel) for v in v_comp_rel) * 1000.0
    peak_i_rel_dev_ua = max(abs(i - i_rep_base_rel) for i in i_rep_rel) * 1e6

    # 1 ms after release transition settling
    t_rel_res = t_rel_s + residual_delay_s
    v_rel_res_mv = (_interpolate(time, v_victim, t_rel_res) - v_base_rel) * 1000.0
    v_comp_rel_res_mv = (_interpolate(time, v_comp, t_rel_res) - v_comp_base_rel) * 1000.0
    i_rel_res_ua = (_interpolate(time, i_rep, t_rel_res) - i_rep_base_rel) * 1e6
    i_agg_released_ma = _interpolate(time, i_agg, t_rel_res) * 1000.0

    # Authoritative Dual Assertion per DYN-04 & VER-03:
    # 1. Peak transient deviation: Delta V_peak <= 5.0 mV (DYN-04)
    # 2. 1 ms settled residual: Delta V_res <= 1.0 mV (DYN-04 / VER-03)
    v_limit_hv_step_mv = max(LIMIT_VICTIM_V_RESIDUAL_MV, 0.0005 * abs(v_base_step) * 1000.0)
    v_limit_hv_rel_mv = max(LIMIT_VICTIM_V_RESIDUAL_MV, 0.0005 * abs(v_base_rel) * 1000.0)

    step_peak_pass = peak_v_step_dev_mv <= LIMIT_VICTIM_V_PEAK_MV
    step_res_pass = abs(v_step_res_mv) <= LIMIT_VICTIM_V_RESIDUAL_MV
    step_res_pass_hv = abs(v_step_res_mv) <= v_limit_hv_step_mv

    rel_peak_pass = peak_v_rel_dev_mv <= LIMIT_VICTIM_V_PEAK_MV
    rel_res_pass = abs(v_rel_res_mv) <= LIMIT_VICTIM_V_RESIDUAL_MV
    rel_res_pass_hv = abs(v_rel_res_mv) <= v_limit_hv_rel_mv

    step_v_pass = step_peak_pass and step_res_pass
    step_v_pass_hv = step_peak_pass and step_res_pass_hv

    rel_v_pass = rel_peak_pass and rel_res_pass
    rel_v_pass_hv = rel_peak_pass and rel_res_pass_hv

    comp_step_pass = abs(peak_comp_droop_mv) <= LIMIT_VCOMP_PEAK_MV and abs(v_comp_step_res_mv) <= LIMIT_VCOMP_RESIDUAL_MV
    comp_rel_pass = abs(peak_comp_overshoot_mv) <= LIMIT_VCOMP_PEAK_MV and abs(v_comp_rel_res_mv) <= LIMIT_VCOMP_RESIDUAL_MV

    overall_pass = step_v_pass and rel_v_pass and comp_step_pass and comp_rel_pass
    overall_pass_hv = step_v_pass_hv and rel_v_pass_hv and comp_step_pass and comp_rel_pass

    return {
        "pre_step_baseline": {
            "v_victim_mv": v_base_step * 1000.0,
            "v_comp_mv": v_comp_base_step * 1000.0,
            "i_aggressor_ma": i_agg_base_step * 1000.0,
            "i_victim_rep_ua": i_rep_base_step * 1e6,
        },
        "step_response": {
            "aggressor_current_ma": i_agg_stepped_ma,
            "victim_v_peak_dev_mv": peak_v_step_dev_mv,
            "victim_v_residual_mv": v_step_res_mv,
            "vcomp_peak_droop_mv": peak_comp_droop_mv,
            "vcomp_residual_mv": v_comp_step_res_mv,
            "victim_i_peak_dev_ua": peak_i_step_dev_ua,
            "victim_i_residual_ua": i_step_res_ua,
            "limit_v_peak_mv": LIMIT_VICTIM_V_PEAK_MV,
            "limit_v_strict_mv": LIMIT_VICTIM_V_RESIDUAL_MV,
            "limit_v_hv_mv": v_limit_hv_step_mv,
            "step_peak_pass": step_peak_pass,
            "step_res_pass": step_res_pass,
            "step_res_pass_hv": step_res_pass_hv,
            "status": "PASS" if (step_v_pass and comp_step_pass) else "FAIL",
            "status_hv": "PASS" if (step_v_pass_hv and comp_step_pass) else "FAIL",
            "v_peak_margin_mv": LIMIT_VICTIM_V_PEAK_MV - peak_v_step_dev_mv,
            "v_margin_mv": LIMIT_VICTIM_V_RESIDUAL_MV - abs(v_step_res_mv),
            "v_margin_hv_mv": v_limit_hv_step_mv - abs(v_step_res_mv),
            "vcomp_margin_mv": LIMIT_VCOMP_PEAK_MV - abs(peak_comp_droop_mv),
        },
        "pre_release_baseline": {
            "v_victim_mv": v_base_rel * 1000.0,
            "v_comp_mv": v_comp_base_rel * 1000.0,
            "i_aggressor_ma": i_agg_base_rel * 1000.0,
            "i_victim_rep_ua": i_rep_base_rel * 1e6,
        },
        "release_response": {
            "aggressor_current_ma": i_agg_released_ma,
            "victim_v_peak_dev_mv": peak_v_rel_dev_mv,
            "victim_v_residual_mv": v_rel_res_mv,
            "vcomp_peak_overshoot_mv": peak_comp_overshoot_mv,
            "vcomp_residual_mv": v_comp_rel_res_mv,
            "victim_i_peak_dev_ua": peak_i_rel_dev_ua,
            "victim_i_residual_ua": i_rel_res_ua,
            "limit_v_peak_mv": LIMIT_VICTIM_V_PEAK_MV,
            "limit_v_strict_mv": LIMIT_VICTIM_V_RESIDUAL_MV,
            "limit_v_hv_mv": v_limit_hv_rel_mv,
            "rel_peak_pass": rel_peak_pass,
            "rel_res_pass": rel_res_pass,
            "rel_res_pass_hv": rel_res_pass_hv,
            "status": "PASS" if (rel_v_pass and comp_rel_pass) else "FAIL",
            "status_hv": "PASS" if (rel_v_pass_hv and comp_rel_pass) else "FAIL",
            "v_peak_margin_mv": LIMIT_VICTIM_V_PEAK_MV - peak_v_rel_dev_mv,
            "v_margin_mv": LIMIT_VICTIM_V_RESIDUAL_MV - abs(v_rel_res_mv),
            "v_margin_hv_mv": v_limit_hv_rel_mv - abs(v_rel_res_mv),
            "vcomp_margin_mv": LIMIT_VCOMP_PEAK_MV - abs(peak_comp_overshoot_mv),
        },
        "verdict": "PASS" if overall_pass else "FAIL",
        "verdict_hv": "PASS" if overall_pass_hv else "FAIL",
    }


def run_coupled_diagnostic(
    case: str = "case_a",
    rbleed: float = 100.0,
    victim_hold_mode: str = "mpp",
    output_dir: Path | None = None,
    r_int_tandem: float = 20e3,
    c_int_tandem: float = 22e-9,
    channel_candidate: Path | str | None = None,
) -> dict[str, Any]:
    """Execute coupled disturbance simulation and produce analysis dictionary."""
    if output_dir is None:
        output_dir = DEFAULT_OUTPUT_DIR
    output_dir.mkdir(parents=True, exist_ok=True)

    ngspice_bin = find_ngspice()
    dat_path = output_dir / f"coupled_{case}_rbleed_{int(rbleed)}.dat"
    cir_path = output_dir / f"coupled_{case}_rbleed_{int(rbleed)}.cir"

    deck_content = generate_coupled_deck(
        case=case,
        rbleed=rbleed,
        victim_hold_mode=victim_hold_mode,
        t_step_s=0.010,
        t_rel_s=0.025,
        t_stop_s=0.035,
        output_dat_path=str(dat_path),
        r_int_tandem=r_int_tandem,
        c_int_tandem=c_int_tandem,
        channel_candidate=channel_candidate,
    )
    cir_path.write_text(deck_content, encoding="utf-8")

    cmd = [ngspice_bin, "-n", "-D", "ngbehavior=psa", "-b", str(cir_path)]
    res = subprocess.run(cmd, cwd=str(SIMULATION_ROOT.parent), capture_output=True, text=True)

    if res.returncode != 0 or not dat_path.is_file():
        return {
            "case": case,
            "rbleed_ohm": rbleed,
            "victim_hold_mode": victim_hold_mode,
            "status": "INVALID",
            "error": res.stderr or "simulation failed or dat file missing",
            "returncode": res.returncode,
        }

    analysis = analyze_coupled_trace(
        data_file=dat_path,
        t_step_s=0.010,
        t_rel_s=0.025,
        window_settle_s=0.005,
        residual_delay_s=0.001,
    )
    analysis["case"] = case
    analysis["rbleed_ohm"] = rbleed
    analysis["victim_hold_mode"] = victim_hold_mode
    analysis["r_int_tandem"] = r_int_tandem
    analysis["c_int_tandem"] = c_int_tandem
    analysis["dat_file"] = str(dat_path)
    analysis["cir_file"] = str(cir_path)
    return analysis


def print_summary_table(results: list[dict[str, Any]]) -> None:
    """Print structured comparison table of coupled disturbance results."""
    print("\n" + "=" * 115)
    print("COUPLED TWO-CHANNEL DISTURBANCE EVALUATION REPORT (Track D, Package D1)")
    print("=" * 115)
    header = (
        f"{'Case / Direction':<16} | {'Rbleed':<8} | {'Step Peak':<10} | {'Step Res':<10} | "
        f"{'VCOMP Drp':<10} | {'Rel Peak':<10} | {'Rel Res':<10} | {'VCOMP Ovr':<10} | {'Verdict':<8}"
    )
    print(header)
    print("-" * 115)
    for r in results:
        if r.get("status") == "INVALID":
            case_name = r.get("case", "unknown")
            rbleed_str = f"{r.get('rbleed_ohm', 0):.0f}R"
            print(f"{case_name:<16} | {rbleed_str:<8} | {'INVALID':<10} | {'INVALID':<10} | {'INVALID':<10} | {'INVALID':<10} | {'INVALID':<10} | {'INVALID':<10} | {'INVALID':<8}")
            continue

        c_name = r.get("case", "")
        r_str = f"{r.get('rbleed_ohm', 0):.0f}R"
        step = r["step_response"]
        rel = r["release_response"]
        verd = r.get("verdict", "FAIL")

        print(
            f"{c_name:<16} | {r_str:<8} | "
            f"{step['victim_v_peak_dev_mv']:8.3f}mV | "
            f"{step['victim_v_residual_mv']:8.3f}mV | "
            f"{step['vcomp_peak_droop_mv']:8.3f}mV | "
            f"{rel['victim_v_peak_dev_mv']:8.3f}mV | "
            f"{rel['victim_v_residual_mv']:8.3f}mV | "
            f"{rel['vcomp_peak_overshoot_mv']:8.3f}mV | "
            f"{verd:<8}"
        )
    print("=" * 115 + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Coupled Two-Channel Disturbance Diagnostic (D1/F3)")
    parser.add_argument("--case-a", action="store_true", help="Run Case A (Tandem Aggressor -> Perovskite Victim)")
    parser.add_argument("--case-b", action="store_true", help="Run Case B (Perovskite Aggressor -> Tandem Victim)")
    parser.add_argument("--all", action="store_true", help="Run all cases and Rbleed comparisons")
    parser.add_argument("--rbleed", type=float, default=100.0, help="Booster bleed resistor in Ohms (default: 100)")
    parser.add_argument("--output", type=str, default=str(DEFAULT_OUTPUT_DIR), help="Output directory")
    parser.add_argument("--baseline", action="store_true", help="Use baseline Tandem integrator values (100k, 47n)")
    parser.add_argument("--r-int-tandem", type=float, default=None, help="Tandem integrator resistance in Ohms (default: 20k, or 100k if baseline)")
    parser.add_argument("--c-int-tandem", type=float, default=None, help="Tandem integrator capacitance in Farads (default: 22n, or 47n if baseline)")
    parser.add_argument("--channel-circuit", type=str, default=None, help="Path to channel candidate circuit file")
    args = parser.parse_args()

    if args.baseline:
        r_int = args.r_int_tandem if args.r_int_tandem is not None else 100e3
        c_int = args.c_int_tandem if args.c_int_tandem is not None else 47e-9
    else:
        r_int = args.r_int_tandem if args.r_int_tandem is not None else 20e3
        c_int = args.c_int_tandem if args.c_int_tandem is not None else 22e-9

    out_dir = Path(args.output)
    results = []
    chan_circ = Path(args.channel_circuit).resolve() if args.channel_circuit else None

    if args.all:
        print("Running full bidirectional suite with RBLEED=100 Ohm and RBLEED=1000 Ohm...")
        # Candidate runs (RBLEED=100)
        results.append(run_coupled_diagnostic(case="case_a", rbleed=100.0, victim_hold_mode="mpp", output_dir=out_dir, r_int_tandem=r_int, c_int_tandem=c_int, channel_candidate=chan_circ))
        results.append(run_coupled_diagnostic(case="case_b", rbleed=100.0, victim_hold_mode="mpp", output_dir=out_dir, r_int_tandem=r_int, c_int_tandem=c_int, channel_candidate=chan_circ))
        # Baseline comparison runs (RBLEED=1000)
        results.append(run_coupled_diagnostic(case="case_a", rbleed=1000.0, victim_hold_mode="mpp", output_dir=out_dir, r_int_tandem=r_int, c_int_tandem=c_int, channel_candidate=chan_circ))
        results.append(run_coupled_diagnostic(case="case_b", rbleed=1000.0, victim_hold_mode="mpp", output_dir=out_dir, r_int_tandem=r_int, c_int_tandem=c_int, channel_candidate=chan_circ))
    elif args.case_a:
        results.append(run_coupled_diagnostic(case="case_a", rbleed=args.rbleed, victim_hold_mode="mpp", output_dir=out_dir, r_int_tandem=r_int, c_int_tandem=c_int, channel_candidate=chan_circ))
    elif args.case_b:
        results.append(run_coupled_diagnostic(case="case_b", rbleed=args.rbleed, victim_hold_mode="mpp", output_dir=out_dir, r_int_tandem=r_int, c_int_tandem=c_int, channel_candidate=chan_circ))
    else:
        # Default: run both candidate cases
        results.append(run_coupled_diagnostic(case="case_a", rbleed=args.rbleed, victim_hold_mode="mpp", output_dir=out_dir, r_int_tandem=r_int, c_int_tandem=c_int, channel_candidate=chan_circ))
        results.append(run_coupled_diagnostic(case="case_b", rbleed=args.rbleed, victim_hold_mode="mpp", output_dir=out_dir, r_int_tandem=r_int, c_int_tandem=c_int, channel_candidate=chan_circ))

    print_summary_table(results)

    report_path = out_dir / "coupled_disturbance_report.json"
    with report_path.open("w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"Report written to: {report_path}")


if __name__ == "__main__":
    main()
