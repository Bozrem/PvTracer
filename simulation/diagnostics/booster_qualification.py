"""Comprehensive qualification of the compliance booster candidate and baseline circuits.

Evaluates:
- Small-signal stability (complete loop broken at the op-amp inverting input as primary,
  with the outer loop broken at VCOMP reported as diagnostic only per DYN-01 / Package A3).
- Every unity-gain crossing and phase-margin crossing per SIM-07 (missing crossings produce
  INVALID, never an automatic stable pass; gain margin undefined if no -180 deg crossing).
- Dynamic load response (DYN-03: scoring both load application step and load release).
  Metrics for both step and release: peak deviation (<=20 mV), deviation at 1 ms (<=1 mV),
  and time to enter +/-1 mV band (<=1 ms).
- Quiescent and full-load power consumption (PWR-01: hold power <50 mW).
- Environmental and component corner sweeps (ENV-02 supply 3.135/3.3/3.465 V, ENV-03
  temperature -15/25/65 deg C, BJT BF 100/300/500, C3/C7 +/-20%, ESR 0.2x-5x, R2/RFB/C6 tolerances).

References:
- Analog Devices, "Practical Techniques to Avoid Instability Due to Capacitive Loading"
- docs/specification.md (DYN-01, DYN-03, PWR-01, ENV-02, ENV-03, SIM-07)
- simulation/runs/independent_review_2026-10-24/booster_recheck/ (numerical reproduction targets)
- docs/iteration-plan-2026-10-25.md (Package A3)

Usage:
    PATH="/opt/homebrew/bin:$PATH" python3 -m simulation.diagnostics.booster_qualification
"""
from __future__ import annotations

import argparse
import bisect
import copy
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any

from simulation.pvtracer_sim.measurements import _read_wrdata, _unity_crossings
from simulation.pvtracer_sim.screening.limits import get_requirement_limit

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "simulation"
OPA_LIB = SIM / "models/OPA2310.lib"
BJT_LIB = SIM / "models/mmbt3904.lib"
ORIGINAL_BOOSTER_CIR = SIM / "circuits/candidates/booster_original.cir"
CANDIDATE_CIR = SIM / "circuits/candidates/booster_dual_feedback.cir"
DEFAULT_OUTPUT_ROOT = SIM / "runs/booster_qualification"

DEFAULT_NGSPICE = "/opt/homebrew/bin/ngspice" if Path("/opt/homebrew/bin/ngspice").is_file() else "ngspice"

# Vendor model nominal parameters (from simulation/models/mmbt3904.lib)
BF_VENDOR_NOMINAL: float = 416.4
VAF_VENDOR_NOMINAL: float = 74.03

# ---------------------------------------------------------------------------
# Datasheet-based bounds for OPA2310 temperature behavior (Package C1)
# Note: The Texas Instruments OPA2310 PSpice macro-model (Rev. B) is
# temperature-invariant: it does not model input offset voltage (Vos) drift,
# input bias current (Ib) drift, or open-loop gain (Aol) drift across .temp.
# To establish physical temperature bounds, explicit datasheet values from
# the TI OPA2310 datasheet (SBOS840B / Texas Instruments) are cataloged here.
# ---------------------------------------------------------------------------
OPA2310_TEMPERATURE_BOUNDS: dict[str, Any] = {
    "model_notes": (
        "TI OPA2310 PSpice macro-model (Rev. B) is temperature-invariant and omits "
        "Vos drift, Ib drift, and open-loop gain drift across .temp simulation."
    ),
    "model_is_temperature_invariant": True,
    "datasheet_specified_temperature_range_c": [-40.0, 125.0],
    "precision_envelope_temperature_range_c": [-15.0, 65.0],
    "nominal_temperature_c": 25.0,
    "max_delta_t_from_nominal_c": 40.0,
    # Input offset voltage drift
    "vos_drift_typ_uv_per_c": 0.5,
    "vos_drift_max_uv_per_c": 2.5,
    "max_vos_shift_precision_range_uv": 100.0,
    "max_vos_shift_precision_range_mv": 0.1,
    # Input bias current drift
    "ib_25c_typ_pa": 0.2,
    "ib_max_precision_range_pa": 150.0,
    "ib_max_error_rfb_10k_uv": 0.0015,
    # Quiescent current drift
    "iq_per_amp_25c_typ_ma": 1.5,
    "iq_per_amp_max_temp_range_ma": 2.2,
    "max_quiescent_power_increase_at_3v3_mw": 2.31,
    # Open-loop gain variations
    "aol_25c_typ_db": 130.0,
    "aol_25c_min_db": 114.0,
    "aol_min_across_temp_db": 110.0,
    # Gain-bandwidth product variation
    "gbw_25c_typ_mhz": 30.0,
    "gbw_temp_variation_pct": 10.0,
}


# ---------------------------------------------------------------------------
# Thresholds imported directly from simulation.pvtracer_sim.screening.limits
# ---------------------------------------------------------------------------
_DYN_01 = get_requirement_limit("DYN-01")["parameters"]
PM_MIN_NOMINAL_DEG: float = _DYN_01["nominal_phase_margin_min_deg"]      # 60.0 deg
PM_MIN_CORNER_DEG: float = _DYN_01["corner_phase_margin_min_deg"]        # 45.0 deg
GM_MIN_DB: float = _DYN_01["gain_margin_min_db"]                        # 10.0 dB
CROSSOVER_TARGET_HZ: float = _DYN_01["target_crossover_max_hz"]          # 1000.0 Hz

_DYN_03 = get_requirement_limit("DYN-03")["parameters"]
PEAK_DEV_MAX_MV: float = _DYN_03["return_transition_peak_deviation_v"] * 1000.0     # 20.0 mV
DEV_1MS_MAX_MV: float = _DYN_03["return_transition_settling_deviation_v"] * 1000.0  # 1.0 mV
SETTLING_TIME_MAX_MS: float = _DYN_03["return_transition_settling_time_s"] * 1000.0 # 1.0 ms

_PWR_01 = get_requirement_limit("PWR-01")["parameters"]
HOLD_POWER_MAX_MW: float = _PWR_01["continuous_hold_max_w"] * 1000.0    # 50.0 mW

_ENV_02 = get_requirement_limit("ENV-02")["parameters"]
VIN_NOMINAL_V: float = _ENV_02["supply_nominal_v"]                       # 3.3 V
VIN_MIN_V: float = _ENV_02["supply_min_v"]                               # 3.135 V
VIN_MAX_V: float = _ENV_02["supply_max_v"]                               # 3.465 V

_ENV_03 = get_requirement_limit("ENV-03")["parameters"]
TEMP_NOMINAL_C: float = 27.0
TEMP_MIN_C: float = _ENV_03["precision_min_c"]                           # -15.0 deg C
TEMP_MAX_C: float = _ENV_03["precision_max_c"]                           # 65.0 deg C

DEFAULT_CANDIDATE_PARAMS = {
    "r2": 0.30,
    "rfb": 10000.0,
    "c6": 22e-9,
    "rbleed": 1000.0,
    "r9": 100.0,
    "c3": 47e-6,
    "esr3": 5e-3,
    "c7": 10e-6,
    "esr7": 10e-3,
    "c8": 100e-9,
    "esr8": 50e-3,
}

DEFAULT_ORIGINAL_PARAMS = {
    "r2": 1e-3,
    "rfb": 0.0,
    "c6": 1e-9,
    "rbleed": 1000.0,
    "r9": 100.0,
    "c3": 47e-6,
    "esr3": 5e-3,
    "c7": 10e-6,
    "esr7": 10e-3,
    "c8": 100e-9,
    "esr8": 50e-3,
}


def _interpolate_waveform(times: list[float], values: list[float], target_time: float) -> float:
    """Linearly interpolate value at target_time."""
    if not times:
        return 0.0
    k = bisect.bisect_left(times, target_time)
    if k <= 0:
        return values[0]
    if k >= len(times):
        return values[-1]
    dt = times[k] - times[k - 1]
    if dt == 0.0:
        return values[k]
    frac = (target_time - times[k - 1]) / dt
    return values[k - 1] + frac * (values[k] - values[k - 1])


def _analyze_loop_data(
    freqs: list[float],
    re: list[float],
    im: list[float],
) -> dict[str, Any]:
    """Calculate all unity-gain crossings and gain margin crossings per SIM-07."""
    mags = [math.hypot(r, i) for r, i in zip(re, im)]
    phases: list[float] = []
    prev: float | None = None
    for r, i in zip(re, im):
        ph = math.degrees(math.atan2(i, r))
        if prev is not None:
            ph += 360.0 * round((prev - ph) / 360.0)
        phases.append(ph)
        prev = ph

    # Find all unity crossings
    try:
        raw_crossings = _unity_crossings(freqs, re, im)
    except Exception as exc:
        return {
            "status": "INVALID",
            "reason": f"Unity crossing check failed: {exc} (SIM-07: missing crossing is INVALID, never PASS)",
            "unity_crossings": [],
            "gain_margin_points": [],
            "phase_margin_deg": None,
            "gain_margin_db": None,
            "crossover_hz": None,
        }

    unity_crossings = []
    for f_cross, ph_cross in raw_crossings:
        # Phase margin relative to -180 deg
        pm = 180.0 + ph_cross
        unity_crossings.append({
            "frequency_hz": f_cross,
            "phase_deg": ph_cross,
            "phase_margin_deg": pm,
        })

    min_pm = min(c["phase_margin_deg"] for c in unity_crossings)
    crossover = unity_crossings[0]["frequency_hz"]

    # Calculate Gain Margin at all phase = -180 deg (mod 360) crossings
    gm_points: list[dict[str, float]] = []
    for j in range(len(freqs) - 1):
        p1, p2 = phases[j], phases[j + 1]
        n1, n2 = math.floor((p1 + 180.0) / 360.0), math.floor((p2 + 180.0) / 360.0)
        if n1 != n2:
            target = -180.0 + 360.0 * max(n1, n2)
            frac = (target - p1) / (p2 - p1)
            log_f = math.log(freqs[j]) + frac * (math.log(freqs[j + 1]) - math.log(freqs[j]))
            f_180 = math.exp(log_f)
            log_mag = math.log(mags[j]) + frac * (math.log(mags[j + 1]) - math.log(mags[j]))
            mag_180 = math.exp(log_mag)
            gm_db = -20.0 * math.log10(mag_180)
            gm_points.append({"frequency_hz": f_180, "gain_margin_db": gm_db, "phase_deg": target})

    # SIM-07 outcome rule: if no -180 crossing occurs, gain margin cannot be arbitrarily
    # defaulted to 999 dB and scored PASS. It requires explicit recognition.
    if not gm_points:
        return {
            "status": "INVALID",
            "reason": "No phase=-180 deg crossing found; gain margin undefined (SIM-07 prohibits defaulting to infinite GM)",
            "unity_crossings": unity_crossings,
            "gain_margin_points": [],
            "phase_margin_deg": min_pm,
            "gain_margin_db": None,
            "crossover_hz": crossover,
        }

    min_gm = min(p["gain_margin_db"] for p in gm_points)

    return {
        "status": "PASS",
        "phase_margin_deg": min_pm,
        "crossover_hz": crossover,
        "unity_crossings_count": len(unity_crossings),
        "unity_crossings": unity_crossings,
        "gain_margin_db": min_gm,
        "gain_margin_points": gm_points,
    }


def _make_ac_deck(
    r2_val: float,
    rfb_val: float,
    c6_val: float,
    rbleed_val: float = 1000.0,
    r9_val: float = 100.0,
    loop_mode: str = "combined",
    circuit_path: Path = CANDIDATE_CIR,
    subckt_name: str = "VCOMP_BOOSTER_DUAL_FB",
    vin: float = VIN_NOMINAL_V,
    temp_c: float = TEMP_NOMINAL_C,
    bf: float = BF_VENDOR_NOMINAL,
    vaf: float = VAF_VENDOR_NOMINAL,
    c3_val: float = 47e-6,
    esr3_val: float = 5e-3,
    c7_val: float = 10e-6,
    esr7_val: float = 10e-3,
    c8_val: float = 100e-9,
    esr8_val: float = 50e-3,
    loads: list[float] | None = None,
    reltol: float = 1e-5,
) -> str:
    """Build AC stability deck including candidate or baseline circuit file."""
    if loads is None:
        loads = [0.0, 0.025]

    outer_inj = 1 if loop_mode == "outer" else 0
    amp_inj = 1 if loop_mode == "combined" else 0

    if subckt_name == "VCOMP_BOOSTER_DUAL_FB":
        inst = (
            f"X_BOOST VIN VBIAS VCOMP {subckt_name}\n"
            f"+ RBLEED={rbleed_val:.12g} R9_VALUE={r9_val:.12g} R2_VALUE={r2_val:.12g}\n"
            f"+ RFB_VALUE={rfb_val:.12g} C6_VALUE={c6_val:.12g}\n"
            f"+ C3_VALUE={c3_val:.12g} R_ESR3_VALUE={esr3_val:.12g}\n"
            f"+ C7_VALUE={c7_val:.12g} R_ESR7_VALUE={esr7_val:.12g}\n"
            f"+ C8_VALUE={c8_val:.12g} R_ESR8_VALUE={esr8_val:.12g}\n"
            f"+ OUTER_INJ={outer_inj} AMP_INJ={amp_inj}\n"
        )
        probe_num = "x_boost.fb_sum" if loop_mode == "combined" else "vcomp"
        probe_den = "x_boost.fb_sense" if loop_mode == "combined" else "x_boost.fb_outer"
    else:
        vac_inj = 1 if amp_inj else 0
        inst = (
            f"X_BOOST VIN VBIAS VCOMP {subckt_name}\n"
            f"+ RBLEED={rbleed_val:.12g} R9_VALUE={r9_val:.12g} R2_VALUE={r2_val:.12g}\n"
            f"+ C6_VALUE={c6_val:.12g}\n"
            f"+ C3_VALUE={c3_val:.12g} R_ESR3_VALUE={esr3_val:.12g}\n"
            f"+ C7_VALUE={c7_val:.12g} R_ESR7_VALUE={esr7_val:.12g}\n"
            f"+ C8_VALUE={c8_val:.12g} R_ESR8_VALUE={esr8_val:.12g}\n"
            f"+ VAC_INJ={vac_inj}\n"
        )
        probe_num = "x_boost.vcomp_fb"
        probe_den = "x_boost.fb_inj"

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

    bjt_include = f'.include "{BJT_LIB}"\n' if circuit_path != ORIGINAL_BOOSTER_CIR else ""

    return f"""* Booster AC stability deck ({loop_mode})
.include "{OPA_LIB}"
{bjt_include}.include "{circuit_path}"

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


def _make_tran_deck(
    r2_val: float,
    rfb_val: float,
    c6_val: float,
    rbleed_val: float = 1000.0,
    r9_val: float = 100.0,
    step_current: float = 0.025,
    circuit_path: Path = CANDIDATE_CIR,
    subckt_name: str = "VCOMP_BOOSTER_DUAL_FB",
    vin: float = VIN_NOMINAL_V,
    temp_c: float = TEMP_NOMINAL_C,
    bf: float = BF_VENDOR_NOMINAL,
    vaf: float = VAF_VENDOR_NOMINAL,
    c3_val: float = 47e-6,
    esr3_val: float = 5e-3,
    c7_val: float = 10e-6,
    esr7_val: float = 10e-3,
    c8_val: float = 100e-9,
    esr8_val: float = 50e-3,
    tmax: float = 10e-6,
    reltol: float = 1e-3,
    cshunt: float = 1e-15,
) -> str:
    """Build transient deck directly including the candidate or baseline circuit file.

    NUMERICAL REGULARIZATION NOTE (Package A3 / SIM-06):
    The option `cshunt=1e-15` (1 fF to ground) regularizes the nodal admittance matrix during
    transient simulation. When Q1 turns off at load release (25 mA -> 0), the op-amp output
    slews rapidly into negative supply ground saturation. In the candidate netlist, the ideal
    0V DC source V_TEST_AMP connects directly to the op-amp inverting input; during saturation
    its branch-current Jacobian becomes numerically stiff, causing timestep collapse
    (timestep < 1.25e-17; trouble with node "v.x_boost.v_test_amp#branch").
    A 1 fF cshunt eliminates this matrix singularity without perturbing the dynamics, matching
    the probe-free netlist within <0.01% and completing in ~0.55s.
    """
    if subckt_name == "VCOMP_BOOSTER_DUAL_FB":
        inst = (
            f"X_BOOST VIN VBIAS VCOMP {subckt_name}\n"
            f"+ RBLEED={rbleed_val:.12g} R9_VALUE={r9_val:.12g} R2_VALUE={r2_val:.12g}\n"
            f"+ RFB_VALUE={rfb_val:.12g} C6_VALUE={c6_val:.12g}\n"
            f"+ C3_VALUE={c3_val:.12g} R_ESR3_VALUE={esr3_val:.12g}\n"
            f"+ C7_VALUE={c7_val:.12g} R_ESR7_VALUE={esr7_val:.12g}\n"
            f"+ C8_VALUE={c8_val:.12g} R_ESR8_VALUE={esr8_val:.12g}\n"
            f"+ OUTER_INJ=0 AMP_INJ=0\n"
        )
    else:
        inst = (
            f"X_BOOST VIN VBIAS VCOMP {subckt_name}\n"
            f"+ RBLEED={rbleed_val:.12g} R9_VALUE={r9_val:.12g} R2_VALUE={r2_val:.12g}\n"
            f"+ C6_VALUE={c6_val:.12g}\n"
            f"+ C3_VALUE={c3_val:.12g} R_ESR3_VALUE={esr3_val:.12g}\n"
            f"+ C7_VALUE={c7_val:.12g} R_ESR7_VALUE={esr7_val:.12g}\n"
            f"+ C8_VALUE={c8_val:.12g} R_ESR8_VALUE={esr8_val:.12g}\n"
            f"+ VAC_INJ=0\n"
        )

    cshunt_str = f" cshunt={cshunt:g}" if cshunt > 0.0 else ""

    altermod_lines = []
    if bf is not None and abs(bf - BF_VENDOR_NOMINAL) > 1e-3:
        altermod_lines.append(f"altermod @mmbt3904[bf] = {bf:.12g}")
    if vaf is not None and abs(vaf - VAF_VENDOR_NOMINAL) > 1e-3:
        altermod_lines.append(f"altermod @mmbt3904[vaf] = {vaf:.12g}")
    altermod_str = ("\n".join(altermod_lines) + "\n") if altermod_lines else ""

    bjt_include = f'.include "{BJT_LIB}"\n' if circuit_path != ORIGINAL_BOOSTER_CIR else ""

    return f"""* Booster transient qualification deck
.include "{OPA_LIB}"
{bjt_include}.include "{circuit_path}"

.options method=gear reltol={reltol:g} abstol=1e-12 vntol=1e-8{cshunt_str}
.temp {temp_c:.12g}
V_3V3 VIN 0 DC {vin:.12g}
V_BIAS VBIAS 0 DC 0.25

{inst}

* Load command: 0 mA to 10 ms, ramp to Iload at 1 us, hold to 20 ms, release to 0 mA at 1 us, hold to 30 ms
V_CMD load_cmd 0 PWL(0 0 0.010 0 0.010001 {step_current:.12g} 0.020 {step_current:.12g} 0.020001 0 0.030 0)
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


def _run_ngspice(deck_content: str, ngspice_bin: str, run_dir: Path) -> dict[str, Any]:
    deck_path = run_dir / "deck.cir"
    deck_path.write_text(deck_content, encoding="utf-8")
    env = dict(os.environ, PATH=f"/opt/homebrew/bin:{os.environ.get('PATH', '')}")
    cmd = [ngspice_bin, "-n", "-D", "ngbehavior=psa", "-b", "deck.cir"]
    proc = subprocess.run(cmd, cwd=run_dir, capture_output=True, text=True, env=env)
    return {"returncode": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}


def evaluate_stability(
    r2: float = 0.30,
    rfb: float = 10000.0,
    c6: float = 22e-9,
    rbleed: float = 1000.0,
    r9: float = 100.0,
    step_current: float = 0.025,
    circuit_path: Path = CANDIDATE_CIR,
    subckt_name: str = "VCOMP_BOOSTER_DUAL_FB",
    vin: float = VIN_NOMINAL_V,
    temp_c: float = TEMP_NOMINAL_C,
    bf: float = BF_VENDOR_NOMINAL,
    vaf: float = VAF_VENDOR_NOMINAL,
    c3: float = 47e-6,
    esr3: float = 5e-3,
    c7: float = 10e-6,
    esr7: float = 10e-3,
    c8: float = 100e-9,
    esr8: float = 50e-3,
    reltol: float = 1e-5,
    ngspice_bin: str = DEFAULT_NGSPICE,
    work_dir: Path | None = None,
) -> dict[str, Any]:
    """Evaluate small-signal stability.

    Per Package A3:
    - Primary result is the COMPLETE LOOP broken at the op-amp inverting input (loop_mode='combined').
    - OUTER LOOP broken at VCOMP (loop_mode='outer') is reported as diagnostic only.
    - Every unity crossing is reported.
    - SIM-07 outcome rules: missing crossing produces INVALID, never PASS.
    """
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
        deck = _make_ac_deck(
            r2_val=r2,
            rfb_val=rfb,
            c6_val=c6,
            rbleed_val=rbleed,
            r9_val=r9,
            loop_mode=loop_mode,
            circuit_path=circuit_path,
            subckt_name=subckt_name,
            vin=vin,
            temp_c=temp_c,
            bf=bf,
            vaf=vaf,
            c3_val=c3,
            esr3_val=esr3,
            c7_val=c7,
            esr7_val=esr7,
            c8_val=c8,
            esr8_val=esr8,
            loads=loads,
            reltol=reltol,
        )
        exec_res = _run_ngspice(deck, ngspice_bin, sub_dir)
        if exec_res["returncode"] != 0:
            raw_results[loop_mode] = {"status": "ERROR", "stderr": exec_res["stderr"][-2000:]}
            continue

        mode_res: dict[str, Any] = {}
        for ld, ld_tag in zip(loads, load_tags):
            b_path = sub_dir / f"bias_{ld_tag}.dat"
            bias_dict = {}
            if b_path.is_file():
                b_data, _ = _read_wrdata(b_path)
                bias_dict = {k: v[0] for k, v in b_data.items()}

            l_path = sub_dir / f"loop_{ld_tag}.dat"
            if not l_path.is_file():
                mode_res[ld_tag] = {"status": "INVALID", "reason": f"missing {l_path.name}"}
                continue

            data, scale = _read_wrdata(l_path)
            freqs = data[scale]
            re = data[f"loop_real_{ld_tag}"]
            im = data[f"loop_imag_{ld_tag}"]

            analysis = _analyze_loop_data(freqs, re, im)
            analysis["bias"] = bias_dict
            analysis["load_a"] = ld
            mode_res[ld_tag] = analysis

        raw_results[loop_mode] = mode_res

    # Primary result is COMBINED (complete loop broken at op-amp input)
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

    # Check against DYN-01 limits: nominal PM >= 60 deg, GM >= 10 dB
    stability_pass = False
    overall_status = "FAIL"

    if has_error:
        overall_status = "ERROR"
    elif has_invalid or min_pm is None or min_gm is None:
        overall_status = "INVALID"
    else:
        # Pass if min PM >= 60.0 deg (or corner 45.0 deg) and GM >= 10.0 dB
        if min_pm >= PM_MIN_NOMINAL_DEG and min_gm >= GM_MIN_DB:
            overall_status = "PASS"
            stability_pass = True
        else:
            overall_status = "FAIL"

    out = {
        "status": overall_status,
        "stability_pass": stability_pass,
        "primary_loop": "combined",
        "minimum_phase_margin_deg": min_pm,
        "minimum_gain_margin_db": min_gm,
        "max_crossover_hz": max_fc,
        "combined": primary,
        "diagnostic_outer": diagnostic_outer,
        # Keep outer for backward compatibility
        "outer": diagnostic_outer,
    }

    if temp_obj is not None:
        temp_obj.cleanup()

    return out


def _score_segment(
    times: list[float],
    vcomp: list[float],
    t_start: float,
    t_end: float,
    band_v: float = 0.001,
) -> dict[str, Any]:
    """Score one dynamic transition segment (application or release)."""
    # Pre-transition baseline value right before transition
    vpre = _interpolate_waveform(times, vcomp, t_start - 1e-6)
    idx = [k for k, t in enumerate(times) if t_start <= t <= t_end]
    if not idx:
        return {
            "status": "INVALID",
            "reason": f"No data points in segment [{t_start:g}, {t_end:g}]",
            "peak_dev_mv": 999.0,
            "dev_1ms_mv": 999.0,
            "settle_time_ms": 999.0,
            "pass": False,
        }

    devs = [vcomp[k] - vpre for k in idx]
    pk = max(devs, key=abs)

    # Last exit from +/-1 mV band, measured from transition start
    last_out = t_start
    for k in idx:
        if abs(vcomp[k] - vpre) > band_v:
            last_out = times[k]

    # Deviation at 1 ms after transition start
    v_1ms = _interpolate_waveform(times, vcomp, t_start + 1e-3)
    dev_1ms = v_1ms - vpre

    settle_ms = (last_out - t_start) * 1000.0
    pk_mv = pk * 1000.0
    d1ms_mv = dev_1ms * 1000.0

    pk_pass = abs(pk_mv) <= PEAK_DEV_MAX_MV
    d1ms_pass = abs(d1ms_mv) <= DEV_1MS_MAX_MV
    settle_pass = settle_ms <= SETTLING_TIME_MAX_MS
    seg_pass = pk_pass and d1ms_pass and settle_pass

    return {
        "status": "PASS" if seg_pass else "FAIL",
        "pass": seg_pass,
        "v_pre_v": vpre,
        "peak_dev_mv": pk_mv,
        "peak_dev_pass": pk_pass,
        "dev_1ms_mv": d1ms_mv,
        "dev_1ms_pass": d1ms_pass,
        "settle_time_ms": settle_ms,
        "settle_pass": settle_pass,
        "limits": {
            "peak_dev_max_mv": PEAK_DEV_MAX_MV,
            "dev_1ms_max_mv": DEV_1MS_MAX_MV,
            "settling_time_max_ms": SETTLING_TIME_MAX_MS,
        },
    }


def evaluate_transient(
    r2: float = 0.30,
    rfb: float = 10000.0,
    c6: float = 22e-9,
    rbleed: float = 1000.0,
    r9: float = 100.0,
    step_current: float = 0.025,
    circuit_path: Path = CANDIDATE_CIR,
    subckt_name: str = "VCOMP_BOOSTER_DUAL_FB",
    vin: float = VIN_NOMINAL_V,
    temp_c: float = TEMP_NOMINAL_C,
    bf: float = BF_VENDOR_NOMINAL,
    vaf: float = VAF_VENDOR_NOMINAL,
    c3: float = 47e-6,
    esr3: float = 5e-3,
    c7: float = 10e-6,
    esr7: float = 10e-3,
    c8: float = 100e-9,
    esr8: float = 50e-3,
    tmax: float = 10e-6,
    reltol: float = 1e-3,
    cshunt: float = 1e-15,
    ngspice_bin: str = DEFAULT_NGSPICE,
    work_dir: Path | None = None,
) -> dict[str, Any]:
    """Score transient load application (step) and load release per DYN-03 and PWR-01."""
    temp_obj = None
    if work_dir is None:
        temp_obj = tempfile.TemporaryDirectory()
        work_dir = Path(temp_obj.name)

    tran_dir = work_dir / "transient"
    tran_dir.mkdir(parents=True, exist_ok=True)
    deck = _make_tran_deck(
        r2_val=r2,
        rfb_val=rfb,
        c6_val=c6,
        rbleed_val=rbleed,
        r9_val=r9,
        step_current=step_current,
        circuit_path=circuit_path,
        subckt_name=subckt_name,
        vin=vin,
        temp_c=temp_c,
        bf=bf,
        vaf=vaf,
        c3_val=c3,
        esr3_val=esr3,
        c7_val=c7,
        esr7_val=esr7,
        c8_val=c8,
        esr8_val=esr8,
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

    # Pre-step baseline (at t=9.9 ms)
    p_quiescent = _interpolate_waveform(times, p_supply, 0.0099)
    p_full_load = _interpolate_waveform(times, p_supply, 0.0199)

    # Score load application (10 ms to 20 ms)
    step_scores = _score_segment(times, vcomp, 0.010, 0.020, band_v=0.001)

    # Score load release (20 ms to 30 ms)
    release_scores = _score_segment(times, vcomp, 0.020, 0.030, band_v=0.001)

    # Power requirements (PWR-01: hold power <50 mW)
    quiescent_power_mw = p_quiescent * 1000.0
    full_load_power_mw = p_full_load * 1000.0
    power_pass = quiescent_power_mw <= HOLD_POWER_MAX_MW

    # Overall transient status
    transient_pass = step_scores["pass"] and release_scores["pass"] and power_pass

    peak_to_peak_mv = (max(vcomp) - min(vcomp)) * 1000.0

    result = {
        "status": "PASS" if transient_pass else "FAIL",
        "transient_pass": transient_pass,
        "step": step_scores,
        "release": release_scores,
        "peak_to_peak_excursion_mv": peak_to_peak_mv,
        "quiescent_supply_power_mw": quiescent_power_mw,
        "full_load_supply_power_mw": full_load_power_mw,
        "power_pass": power_pass,
        "opa2310_output_min_v": min(vcomp_drv),
        "opa2310_output_max_v": max(vcomp_drv),
        "opa2310_headroom_v": vin - max(vcomp_drv),
        "vce_q1_min_v": min(vce_q1),
        # Backward compatibility fields
        "peak_undershoot_mv": abs(step_scores["peak_dev_mv"]),
        "peak_overshoot_mv": abs(release_scores["peak_dev_mv"]),
        "residual_1ms_step_uv": abs(step_scores["dev_1ms_mv"]) * 1000.0,
        "residual_1ms_release_uv": abs(release_scores["dev_1ms_mv"]) * 1000.0,
        "dc_load_regulation_error_v": abs(step_scores.get("v_pre_v", 0.25) - release_scores.get("v_pre_v", 0.25)),
    }

    if temp_obj is not None:
        temp_obj.cleanup()

    return result


def qualify_candidate(
    name: str = "candidate_dual_feedback",
    r2: float = 0.30,
    rfb: float = 10000.0,
    c6: float = 22e-9,
    rbleed: float = 1000.0,
    r9: float = 100.0,
    step_current: float = 0.025,
    circuit_path: Path = CANDIDATE_CIR,
    subckt_name: str = "VCOMP_BOOSTER_DUAL_FB",
    ngspice_bin: str = DEFAULT_NGSPICE,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Perform full qualification of a booster circuit candidate."""
    stability = evaluate_stability(
        r2=r2,
        rfb=rfb,
        c6=c6,
        rbleed=rbleed,
        r9=r9,
        step_current=step_current,
        circuit_path=circuit_path,
        subckt_name=subckt_name,
        ngspice_bin=ngspice_bin,
        work_dir=output_dir,
    )
    transient = evaluate_transient(
        r2=r2,
        rfb=rfb,
        c6=c6,
        rbleed=rbleed,
        r9=r9,
        step_current=step_current,
        circuit_path=circuit_path,
        subckt_name=subckt_name,
        ngspice_bin=ngspice_bin,
        work_dir=output_dir,
    )

    stability_pass = stability.get("stability_pass", False)
    transient_pass = transient.get("transient_pass", False)
    overall_pass = stability_pass and transient_pass

    comb_0 = stability.get("combined", {}).get("0ma", {})
    comb_full = stability.get("combined", {}).get(f"{int(step_current * 1000):d}ma", {})
    outer_0 = stability.get("diagnostic_outer", {}).get("0ma", {})
    outer_full = stability.get("diagnostic_outer", {}).get(f"{int(step_current * 1000):d}ma", {})

    step = transient.get("step", {})
    release = transient.get("release", {})

    return {
        "candidate_name": name,
        "circuit_path": str(circuit_path),
        "parameters": {
            "R2_isolation_ohm": r2,
            "RFB_remote_sense_ohm": rfb,
            "C6_local_feedback_f": c6,
            "RBLEED_ohm": rbleed,
            "R9_base_ohm": r9,
            "step_current_a": step_current,
        },
        "status": "PASS" if overall_pass else "FAIL",
        "stability_pass": stability_pass,
        "transient_pass": transient_pass,
        "summary_metrics": {
            "minimum_phase_margin_deg": stability.get("minimum_phase_margin_deg"),
            "minimum_gain_margin_db": stability.get("minimum_gain_margin_db"),
            "complete_loop_pm_0ma_deg": comb_0.get("phase_margin_deg"),
            "complete_loop_pm_full_load_deg": comb_full.get("phase_margin_deg"),
            "complete_loop_crossover_0ma_hz": comb_0.get("crossover_hz"),
            "complete_loop_crossover_full_load_hz": comb_full.get("crossover_hz"),
            "diagnostic_outer_loop_pm_0ma_deg": outer_0.get("phase_margin_deg"),
            "diagnostic_outer_loop_pm_full_load_deg": outer_full.get("phase_margin_deg"),
            "diagnostic_outer_loop_crossover_0ma_hz": outer_0.get("crossover_hz"),
            "step_peak_dev_mv": step.get("peak_dev_mv"),
            "step_dev_1ms_mv": step.get("dev_1ms_mv"),
            "step_settle_time_ms": step.get("settle_time_ms"),
            "step_pass": step.get("pass"),
            "release_peak_dev_mv": release.get("peak_dev_mv"),
            "release_dev_1ms_mv": release.get("dev_1ms_mv"),
            "release_settle_time_ms": release.get("settle_time_ms"),
            "release_pass": release.get("pass"),
            "quiescent_power_mw": transient.get("quiescent_supply_power_mw"),
            "full_load_power_mw": transient.get("full_load_supply_power_mw"),
            "transient_peak_to_peak_mv": transient.get("peak_to_peak_excursion_mv"),
            # Backward compatibility
            "outer_loop_pm_0ma_deg": outer_0.get("phase_margin_deg"),
            "outer_loop_pm_25ma_deg": outer_full.get("phase_margin_deg"),
            "outer_loop_crossover_0ma_hz": outer_0.get("crossover_hz"),
            "outer_loop_crossover_25ma_hz": outer_full.get("crossover_hz"),
            "combined_loop_pm_0ma_deg": comb_0.get("phase_margin_deg"),
            "combined_loop_pm_25ma_deg": comb_full.get("phase_margin_deg"),
            "transient_step_undershoot_mv": transient.get("peak_undershoot_mv"),
            "transient_release_overshoot_mv": transient.get("peak_overshoot_mv"),
            "transient_1ms_step_residual_uv": transient.get("residual_1ms_step_uv"),
            "dc_regulation_error_uv": transient.get("dc_load_regulation_error_v", 0.0) * 1e6,
            "opa2310_model_temperature_invariant": True,
            "opa2310_max_vos_shift_precision_range_uv": OPA2310_TEMPERATURE_BOUNDS["max_vos_shift_precision_range_uv"],
        },
        "opa2310_temperature_bounds": copy.deepcopy(OPA2310_TEMPERATURE_BOUNDS),
        "stability_details": stability,
        "transient_details": transient,
    }


def evaluate_corners(
    candidate_params: dict[str, float] | None = None,
    circuit_path: Path = CANDIDATE_CIR,
    subckt_name: str = "VCOMP_BOOSTER_DUAL_FB",
    step_current: float = 0.025,
    ngspice_bin: str = DEFAULT_NGSPICE,
    work_dir: Path | None = None,
) -> dict[str, Any]:
    """Perform stability corner sweep over supply, temperature, BJT BF, load capacitors, and tolerances.

    Corners evaluated:
    - Supply: 3.135 V (-5%), 3.3 V (nom), 3.465 V (+5%) [ENV-02]
    - Temperature: -15 deg C (precision min), 27 deg C (nom), 65 deg C (precision max) [ENV-03]
    - BJT BF: 100, 300, 500
    - C3: 37.6 uF (-20%), 47 uF (nom), 56.4 uF (+20%)
    - ESR3: 1 mOhm (0.2x), 5 mOhm (1x), 25 mOhm (5x)
    - C7: 8 uF (-20%), 10 uF (nom), 12 uF (+20%)
    - ESR7: 2 mOhm (0.2x), 10 mOhm (1x), 50 mOhm (5x)
    - R2 tolerance: 0.27 Ohm (-10%), 0.30 Ohm (nom), 0.33 Ohm (+10%)
    - RFB tolerance: 9.9 kOhm (-1%), 10.0 kOhm (nom), 10.1 kOhm (+1%)
    - C6 tolerance: 19.8 nF (-10%), 22.0 nF (nom), 24.2 nF (+10%)

    Acceptance criteria (DYN-01 corner):
    - Corner Phase Margin >= 45.0 deg
    - Gain Margin >= 10.0 dB
    - Valid unity crossing present (SIM-07)
    """
    temp_obj = None
    if work_dir is None:
        temp_obj = tempfile.TemporaryDirectory()
        work_dir = Path(temp_obj.name)

    base = dict(DEFAULT_CANDIDATE_PARAMS)
    if candidate_params:
        base.update(candidate_params)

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
        res = evaluate_stability(
            r2=p["r2"],
            rfb=p["rfb"],
            c6=p["c6"],
            rbleed=p["rbleed"],
            r9=p["r9"],
            step_current=step_current,
            circuit_path=circuit_path,
            subckt_name=subckt_name,
            vin=c_vin,
            temp_c=c_temp,
            bf=c_bf,
            vaf=c_vaf,
            c3=p["c3"],
            esr3=p["esr3"],
            c7=p["c7"],
            esr7=p["esr7"],
            c8=p["c8"],
            esr8=p["esr8"],
            ngspice_bin=ngspice_bin,
            work_dir=c_dir,
        )

        min_pm = res.get("minimum_phase_margin_deg")
        min_gm = res.get("minimum_gain_margin_db")

        # Corner pass requirement: PM >= 45 deg, GM >= 10 dB
        pass_corner = (
            min_pm is not None
            and min_gm is not None
            and min_pm >= PM_MIN_CORNER_DEG
            and min_gm >= GM_MIN_DB
            and res.get("status") in ("PASS", "FAIL")  # not INVALID or ERROR
        )

        if not pass_corner:
            all_pass = False

        if min_pm is not None:
            all_pm.append(min_pm)
        if min_gm is not None:
            all_gm.append(min_gm)

        corner_entry: dict[str, Any] = {
            "corner_name": spec["name"],
            "pass": pass_corner,
            "phase_margin_deg": min_pm,
            "gain_margin_db": min_gm,
            "crossover_hz": res.get("max_crossover_hz"),
            "status": "PASS" if pass_corner else "FAIL",
        }
        if "temp" in spec["name"]:
            corner_entry["temperature_limitations"] = (
                "TI OPA2310 PSpice macro-model is temperature-invariant. "
                f"Datasheet max Vos drift across delta 40C is +/-{OPA2310_TEMPERATURE_BOUNDS['max_vos_shift_precision_range_uv']:.0f} uV "
                f"(+/-{OPA2310_TEMPERATURE_BOUNDS['max_vos_shift_precision_range_mv']:.1f} mV); "
                f"Iq max is {OPA2310_TEMPERATURE_BOUNDS['iq_per_amp_max_temp_range_ma']} mA "
                f"(power impact <= {OPA2310_TEMPERATURE_BOUNDS['max_quiescent_power_increase_at_3v3_mw']:.2f} mW)."
            )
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", default=DEFAULT_NGSPICE, help="Path to ngspice binary")
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT, help="Output directory")
    parser.add_argument("--step-current", type=float, default=0.025, help="Transient step current in A (default 0.025)")
    parser.add_argument("--corners", action="store_true", help="Run corner sweep")
    parser.add_argument("--report", type=Path, help="Path to write report JSON")
    args = parser.parse_args()

    args.output_root.mkdir(parents=True, exist_ok=True)

    candidates = [
        {"name": "dual_fb_r2_0p30_rfb_10k_c6_22n", "r2": 0.30, "rfb": 10000.0, "c6": 22e-9},
        {"name": "dual_fb_r2_0p50_rfb_10k_c6_22n", "r2": 0.50, "rfb": 10000.0, "c6": 22e-9},
        {"name": "dual_fb_r2_0p50_rfb_10k_c6_47n", "r2": 0.50, "rfb": 10000.0, "c6": 47e-9},
    ]

    report: dict[str, Any] = {
        "schema_version": 2,
        "title": "VCOMP Booster Dual-Feedback Qualification Report",
        "reference": "Analog Devices: Practical Techniques to Avoid Instability Due to Capacitive Loading",
        "step_current_a": args.step_current,
        "opa2310_temperature_bounds": copy.deepcopy(OPA2310_TEMPERATURE_BOUNDS),
        "results": [],
    }

    print(f"Running dual-feedback booster qualification matrix at {args.step_current * 1000:.1f} mA...")
    all_pass = True
    for c in candidates:
        cand_dir = args.output_root / c["name"]
        cand_dir.mkdir(parents=True, exist_ok=True)
        q = qualify_candidate(
            name=c["name"],
            r2=c["r2"],
            rfb=c["rfb"],
            c6=c["c6"],
            step_current=args.step_current,
            ngspice_bin=args.ngspice,
            output_dir=cand_dir,
        )
        report["results"].append(q)
        print(f"\nCandidate: {c['name']} -> {q['status']}")
        m = q["summary_metrics"]
        print(f"  Complete Loop PM: {m['minimum_phase_margin_deg']:.2f} deg (@0mA={m['complete_loop_pm_0ma_deg']:.1f} deg, @load={m['complete_loop_pm_full_load_deg']:.1f} deg)")
        print(f"  Complete Loop GM: {m['minimum_gain_margin_db']:.2f} dB")
        print(f"  Diagnostic Outer Crossover: 0mA={m['diagnostic_outer_loop_crossover_0ma_hz']:.1f} Hz (target <= 1000 Hz)")
        print(f"  Step: pk={m['step_peak_dev_mv']:.2f} mV, 1ms={m['step_dev_1ms_mv']:.4f} mV, settle={m['step_settle_time_ms']:.3f} ms -> {'PASS' if m['step_pass'] else 'FAIL'}")
        print(f"  Release: pk={m['release_peak_dev_mv']:.2f} mV, 1ms={m['release_dev_1ms_mv']:.4f} mV, settle={m['release_settle_time_ms']:.3f} ms -> {'PASS' if m['release_pass'] else 'FAIL'}")
        print(f"  Quiescent Power: {m['quiescent_power_mw']:.3f} mW (limit < 50 mW)")
        if q["status"] != "PASS":
            all_pass = False

    if args.corners:
        print("\nRunning stability corner sweep...")
        corner_dir = args.output_root / "corners"
        c_rep = evaluate_corners(step_current=args.step_current, ngspice_bin=args.ngspice, work_dir=corner_dir)
        report["corners"] = c_rep
        print(f"Corner Sweep Status: {c_rep['status']} (min PM: {c_rep['minimum_phase_margin_deg']:.2f} deg, min GM: {c_rep['minimum_gain_margin_db']:.2f} dB)")
        if c_rep["status"] != "PASS":
            all_pass = False

    print("\nOPA2310 Temperature Limitations (Datasheet Analytical Bounds):")
    print("  PSpice model: Temperature-invariant (omits Vos/Ib/.temp drift)")
    print(f"  Operating range (-15°C to +65°C, delta 40°C): max Vos shift = ±{OPA2310_TEMPERATURE_BOUNDS['max_vos_shift_precision_range_uv']:.1f} µV")
    print(f"  Quiescent current: typ {OPA2310_TEMPERATURE_BOUNDS['iq_per_amp_25c_typ_ma']} mA, max {OPA2310_TEMPERATURE_BOUNDS['iq_per_amp_max_temp_range_ma']} mA (power impact <= {OPA2310_TEMPERATURE_BOUNDS['max_quiescent_power_increase_at_3v3_mw']:.2f} mW)")
    print(f"  Open-loop gain Aol: typ {OPA2310_TEMPERATURE_BOUNDS['aol_25c_typ_db']} dB, min across temp {OPA2310_TEMPERATURE_BOUNDS['aol_min_across_temp_db']} dB")

    report["overall_status"] = "PASS" if all_pass else "FAIL"

    report_path = args.report or (args.output_root / "qualification_report.json")
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"\nQualification report saved to: {report_path}")

    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
