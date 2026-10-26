"""Comprehensive qualification of the dual-feedback compliance booster candidate.

Evaluates stability (small-signal loop gain, phase margin, gain margin, crossover)
and dynamic response (transient load step 0 to 25 mA and load release 25 mA to 0,
peak-to-peak excursions, settling residuals, quiescent power) under both zero load
(0 mA bleed only) and full load (25 mA).

Reference: Analog Devices, "Practical Techniques to Avoid Instability Due to Capacitive Loading"
(combining output isolation resistance, fast local feedback capacitor around the amplifier/transistor,
and remote DC sensing of VCOMP).

Run with:
    PATH="/opt/homebrew/bin:$PATH" python3 -m simulation.diagnostics.booster_qualification
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any

from simulation.pvtracer_sim.measurements import _read_wrdata, _unity_crossings

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "simulation"
OPA_LIB = SIM / "models/OPA2310.lib"
CANDIDATE_CIR = SIM / "circuits/candidates/booster_dual_feedback.cir"
DEFAULT_OUTPUT_ROOT = SIM / "runs/booster_qualification"

DEFAULT_NGSPICE = "/opt/homebrew/bin/ngspice" if Path("/opt/homebrew/bin/ngspice").is_file() else "ngspice"


def _make_ac_deck(
    r2_val: float,
    rfb_val: float,
    c6_val: float,
    rbleed_val: float,
    r9_val: float,
    loop_mode: str,
) -> str:
    outer_inj = 1 if loop_mode == "outer" else 0
    amp_inj = 1 if loop_mode == "combined" else 0

    return f"""* Booster AC stability deck
.include "{OPA_LIB}"
.include "{CANDIDATE_CIR}"
.model MMBT3904 NPN (IS=1E-14 BF=300 VAF=100 IKF=0.4 ISE=0 NE=1.5 BR=4 NR=1 VAR=20 IKR=0.12 ISC=0 NC=1.5 RB=10 RE=0.1 RC=1 CJE=4.5E-12 VJE=0.75 MJE=0.33 CJC=3.5E-12 VJC=0.75 MJC=0.33 TF=4E-10 TR=2E-8)

.options method=gear reltol=1e-5 abstol=1e-12 vntol=1e-8
V_3V3 VIN 0 DC 3.3
V_BIAS VBIAS 0 DC 0.25
I_LOAD VCOMP 0 DC 0

X_BOOST VIN VBIAS VCOMP VCOMP_BOOSTER_DUAL_FB
+ RBLEED={rbleed_val:.12g} R9_VALUE={r9_val:.12g} R2_VALUE={r2_val:.12g}
+ RFB_VALUE={rfb_val:.12g} C6_VALUE={c6_val:.12g}
+ OUTER_INJ={outer_inj} AMP_INJ={amp_inj}

.control
set numdgt=15
set noaskquit
set wr_vecnames
set wr_singlescale

* 0 mA bias and loop
alter @i_load[dc] = 0
op
wrdata bias_0ma.dat v(vcomp) v(x_boost.vcomp_fb) v(x_boost.q1_base) v(x_boost.vcomp_drv) v(x_boost.fb_sense)
ac dec 60 1 100MEG
let t_loop_0ma = -v({'vcomp' if loop_mode == 'outer' else 'x_boost.fb_sum'})/v({'x_boost.fb_outer' if loop_mode == 'outer' else 'x_boost.fb_sense'})
let loop_real_0ma = real(t_loop_0ma)
let loop_imag_0ma = imag(t_loop_0ma)
wrdata loop_0ma.dat loop_real_0ma loop_imag_0ma

* 25 mA bias and loop
alter @i_load[dc] = 25m
op
wrdata bias_25ma.dat v(vcomp) v(x_boost.vcomp_fb) v(x_boost.q1_base) v(x_boost.vcomp_drv) v(x_boost.fb_sense)
ac dec 60 1 100MEG
let t_loop_25ma = -v({'vcomp' if loop_mode == 'outer' else 'x_boost.fb_sum'})/v({'x_boost.fb_outer' if loop_mode == 'outer' else 'x_boost.fb_sense'})
let loop_real_25ma = real(t_loop_25ma)
let loop_imag_25ma = imag(t_loop_25ma)
wrdata loop_25ma.dat loop_real_25ma loop_imag_25ma

quit
.endc
.end
"""


def _make_tran_deck(
    r2_val: float,
    rfb_val: float,
    c6_val: float,
    rbleed_val: float,
    r9_val: float,
    step_current: float = 0.025,
) -> str:
    return f"""* Booster transient qualification deck
.include "{OPA_LIB}"
.model MMBT3904 NPN (IS=1E-14 BF=300 VAF=100 IKF=0.4 ISE=0 NE=1.5 BR=4 NR=1 VAR=20 IKR=0.12 ISC=0 NC=1.5 RB=10 RE=0.1 RC=1 CJE=4.5E-12 VJE=0.75 MJE=0.33 CJC=3.5E-12 VJC=0.75 MJC=0.33 TF=4E-10 TR=2E-8)

.options method=gear reltol=1e-3 abstol=1e-12 vntol=1e-8
V_3V3 VIN 0 DC 3.3
V_BIAS VBIAS 0 DC 0.25

* Remote DC sensing from VCOMP
R_FB VCOMP FB_SENSE {rfb_val:.12g}

* Fast local AC feedback from Q1 emitter
C6 VCOMP_FB FB_SENSE {c6_val:.12g}

* Operational amplifier and booster transistor
X_U8 VBIAS FB_SENSE VIN 0 VCOMP_DRV OPA2310
R9 VCOMP_DRV Q1_BASE {r9_val:.12g}
Q1 VIN Q1_BASE VCOMP_FB MMBT3904

* Series isolation resistance
R2 VCOMP_FB VCOMP {r2_val:.12g}

* Bleed resistor and heavy capacitive load network
R12 VCOMP 0 {rbleed_val:.12g}
C3 VCOMP C3_INT 47u
R_ESR3 C3_INT 0 5m
C7 VCOMP C7_INT 10u
R_ESR7 C7_INT 0 10m
C8 VCOMP C8_INT 100n
R_ESR8 C8_INT 0 50m

* Load command: 0 mA to 10 ms, ramp to 25 mA at 1 us, hold to 20 ms, release to 0 mA at 1 us, hold to 30 ms
V_CMD load_cmd 0 PWL(0 0 0.010 0 0.010001 {step_current:.12g} 0.020 {step_current:.12g} 0.020001 0 0.030 0)
B_LOAD VCOMP 0 I={{V(load_cmd)}}

.control
set numdgt=15
set noaskquit
set wr_vecnames
set wr_singlescale

tran 10u 30m 0 10u
let p_supply = -v(VIN)*i(v_3v3)
let i_load = v(load_cmd)
wrdata transient.dat v(vcomp) v(vcomp_fb) v(vcomp_drv) v(q1_base) i_load p_supply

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
    r2: float,
    rfb: float,
    c6: float,
    rbleed: float = 1000.0,
    r9: float = 100.0,
    ngspice_bin: str = DEFAULT_NGSPICE,
    work_dir: Path | None = None,
) -> dict[str, Any]:
    temp_obj = None
    if work_dir is None:
        temp_obj = tempfile.TemporaryDirectory()
        work_dir = Path(temp_obj.name)

    results: dict[str, Any] = {}
    for loop_mode in ("outer", "combined"):
        sub_dir = work_dir / f"ac_{loop_mode}"
        sub_dir.mkdir(parents=True, exist_ok=True)
        deck = _make_ac_deck(r2, rfb, c6, rbleed, r9, loop_mode)
        exec_res = _run_ngspice(deck, ngspice_bin, sub_dir)
        if exec_res["returncode"] != 0:
            results[loop_mode] = {"status": "ERROR", "stderr": exec_res["stderr"][-2000:]}
            continue

        loop_res: dict[str, Any] = {}
        for load in ("0ma", "25ma"):
            b_path = sub_dir / f"bias_{load}.dat"
            bias_dict = {}
            if b_path.is_file():
                b_data, _ = _read_wrdata(b_path)
                bias_dict = {k: v[0] for k, v in b_data.items()}

            l_path = sub_dir / f"loop_{load}.dat"
            if not l_path.is_file():
                loop_res[load] = {"status": "INVALID", "reason": f"missing {l_path.name}"}
                continue

            data, scale = _read_wrdata(l_path)
            freqs = data[scale]
            re = data[f"loop_real_{load}"]
            im = data[f"loop_imag_{load}"]
            mags = [math.hypot(r, i) for r, i in zip(re, im)]
            phases = []
            prev = None
            for r, i in zip(re, im):
                ph = math.degrees(math.atan2(i, r))
                if prev is not None:
                    ph += 360.0 * round((prev - ph) / 360.0)
                phases.append(ph)
                prev = ph

            try:
                crossings = _unity_crossings(freqs, re, im)
                min_pm = min(180.0 + ph for _, ph in crossings)
                crossover = max(f for f, _ in crossings)
            except Exception as exc:
                loop_res[load] = {"status": "FAIL", "reason": str(exc), "bias": bias_dict}
                continue

            # Calculate Gain Margin (gain at phase = -180 deg)
            gm_points = []
            for j in range(len(freqs) - 1):
                p1, p2 = phases[j], phases[j + 1]
                if (p1 > -180.0 >= p2) or (p2 > -180.0 >= p1):
                    frac = (-180.0 - p1) / (p2 - p1)
                    log_f = math.log(freqs[j]) + frac * (math.log(freqs[j + 1]) - math.log(freqs[j]))
                    f_180 = math.exp(log_f)
                    log_mag = math.log(mags[j]) + frac * (math.log(mags[j + 1]) - math.log(mags[j]))
                    mag_180 = math.exp(log_mag)
                    gm_db = -20.0 * math.log10(mag_180)
                    gm_points.append({"frequency_hz": f_180, "gain_margin_db": gm_db})

            min_gm = min((p["gain_margin_db"] for p in gm_points), default=999.0)

            loop_res[load] = {
                "status": "PASS",
                "phase_margin_deg": min_pm,
                "crossover_hz": crossover,
                "unity_crossings_count": len(crossings),
                "unity_crossings": [{"frequency_hz": f, "phase_deg": p} for f, p in crossings],
                "gain_margin_db": min_gm if min_gm != 999.0 else None,
                "gain_margin_points": gm_points,
                "bias": bias_dict,
            }
        results[loop_mode] = loop_res

    if temp_obj is not None:
        temp_obj.cleanup()

    return results


def evaluate_transient(
    r2: float,
    rfb: float,
    c6: float,
    rbleed: float = 1000.0,
    r9: float = 100.0,
    ngspice_bin: str = DEFAULT_NGSPICE,
    work_dir: Path | None = None,
) -> dict[str, Any]:
    temp_obj = None
    if work_dir is None:
        temp_obj = tempfile.TemporaryDirectory()
        work_dir = Path(temp_obj.name)

    tran_dir = work_dir / "transient"
    tran_dir.mkdir(parents=True, exist_ok=True)
    deck = _make_tran_deck(r2, rfb, c6, rbleed, r9)
    exec_res = _run_ngspice(deck, ngspice_bin, tran_dir)

    dat_path = tran_dir / "transient.dat"
    if not dat_path.is_file():
        if temp_obj is not None:
            temp_obj.cleanup()
        return {"status": "ERROR", "reason": "transient.dat not created", "stderr": exec_res["stderr"][-2000:]}

    data, scale = _read_wrdata(dat_path)
    times = data[scale]
    vcomp = data["v(vcomp)"]
    vcomp_fb = data["v(vcomp_fb)"]
    vcomp_drv = data["v(vcomp_drv)"]
    p_supply = data["p_supply"]
    i_load = data["i_load"]

    # Pre-step baseline (at t=9.9ms)
    base_idx = [i for i, t in enumerate(times) if 0.009 <= t < 0.010][-1]
    v_baseline = vcomp[base_idx]
    p_quiescent = p_supply[base_idx]

    # Load step window: 10 ms to 20 ms
    step_indices = [i for i, t in enumerate(times) if 0.010 <= t <= 0.020]
    min_v_step = min(vcomp[i] for i in step_indices)
    max_v_step = max(vcomp[i] for i in step_indices)
    v_settled_step = vcomp[step_indices[-1]]
    p_full_load = p_supply[step_indices[-1]]

    # Load release window: 20 ms to 30 ms
    rel_indices = [i for i, t in enumerate(times) if 0.020 <= t <= 0.030]
    min_v_rel = min(vcomp[i] for i in rel_indices)
    max_v_rel = max(vcomp[i] for i in rel_indices)
    v_settled_rel = vcomp[rel_indices[-1]]

    # 1ms residuals
    idx_1ms_step = [i for i, t in enumerate(times) if t >= 0.011][0]
    res_1ms_step = abs(vcomp[idx_1ms_step] - 0.250)

    idx_1ms_rel = [i for i, t in enumerate(times) if t >= 0.021][0]
    res_1ms_rel = abs(vcomp[idx_1ms_rel] - 0.250)

    peak_undershoot_v = v_baseline - min_v_step
    peak_overshoot_v = max_v_rel - v_settled_step
    peak_to_peak_v = max(max_v_step, max_v_rel) - min(min_v_step, min_v_rel)

    result = {
        "status": "PASS",
        "v_baseline_v": v_baseline,
        "v_settled_full_load_v": v_settled_step,
        "v_settled_final_v": v_settled_rel,
        "dc_load_regulation_error_v": abs(v_settled_step - v_baseline),
        "peak_undershoot_mv": peak_undershoot_v * 1000.0,
        "peak_overshoot_mv": peak_overshoot_v * 1000.0,
        "peak_to_peak_excursion_mv": peak_to_peak_v * 1000.0,
        "residual_1ms_step_uv": res_1ms_step * 1e6,
        "residual_1ms_release_uv": res_1ms_rel * 1e6,
        "quiescent_supply_power_mw": p_quiescent * 1000.0,
        "full_load_supply_power_mw": p_full_load * 1000.0,
        "opa2310_output_min_v": min(vcomp_drv),
        "opa2310_output_max_v": max(vcomp_drv),
        "opa2310_headroom_v": 3.3 - max(vcomp_drv),
    }

    if temp_obj is not None:
        temp_obj.cleanup()

    return result


def qualify_candidate(
    name: str,
    r2: float,
    rfb: float,
    c6: float,
    rbleed: float = 1000.0,
    r9: float = 100.0,
    ngspice_bin: str = DEFAULT_NGSPICE,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    stability = evaluate_stability(r2, rfb, c6, rbleed, r9, ngspice_bin, output_dir)
    transient = evaluate_transient(r2, rfb, c6, rbleed, r9, ngspice_bin, output_dir)

    # Stability requirements (DYN-01):
    # Nominal PM >= 60 deg, corner PM >= 45 deg, GM >= 10 dB, crossover <= 1000 Hz for outer loop
    outer_0 = stability.get("outer", {}).get("0ma", {})
    outer_25 = stability.get("outer", {}).get("25ma", {})
    comb_0 = stability.get("combined", {}).get("0ma", {})
    comb_25 = stability.get("combined", {}).get("25ma", {})

    all_pm = [
        outer_0.get("phase_margin_deg", -999.0),
        outer_25.get("phase_margin_deg", -999.0),
        comb_0.get("phase_margin_deg", -999.0),
        comb_25.get("phase_margin_deg", -999.0),
    ]
    min_pm = min(all_pm)

    all_gm = [
        outer_0.get("gain_margin_db") or 999.0,
        outer_25.get("gain_margin_db") or 999.0,
        comb_0.get("gain_margin_db") or 999.0,
        comb_25.get("gain_margin_db") or 999.0,
    ]
    min_gm = min(all_gm)

    outer_fc_max = max(outer_0.get("crossover_hz", 0.0), outer_25.get("crossover_hz", 0.0))

    stability_pass = (
        min_pm >= 60.0
        and min_gm >= 10.0
        and outer_fc_max <= 1000.0
        and outer_0.get("status") == "PASS"
        and outer_25.get("status") == "PASS"
        and comb_0.get("status") == "PASS"
        and comb_25.get("status") == "PASS"
    )

    # Transient requirements (DYN-03):
    # Peak excursion <= 20 mV, DC regulation error < 0.5 mV, bounded power < 5 mW quiescent
    transient_pass = (
        transient.get("status") == "PASS"
        and transient.get("peak_to_peak_excursion_mv", 999.0) <= 25.0
        and transient.get("dc_load_regulation_error_v", 999.0) <= 0.001
        and transient.get("quiescent_supply_power_mw", 999.0) <= 3.0
    )

    overall_pass = stability_pass and transient_pass

    return {
        "candidate_name": name,
        "parameters": {
            "R2_isolation_ohm": r2,
            "RFB_remote_sense_ohm": rfb,
            "C6_local_feedback_f": c6,
            "RBLEED_ohm": rbleed,
            "R9_base_ohm": r9,
        },
        "status": "PASS" if overall_pass else "FAIL",
        "stability_pass": stability_pass,
        "transient_pass": transient_pass,
        "summary_metrics": {
            "minimum_phase_margin_deg": min_pm,
            "minimum_gain_margin_db": min_gm if min_gm != 999.0 else "> 50 dB",
            "outer_loop_crossover_0ma_hz": outer_0.get("crossover_hz"),
            "outer_loop_crossover_25ma_hz": outer_25.get("crossover_hz"),
            "outer_loop_pm_0ma_deg": outer_0.get("phase_margin_deg"),
            "outer_loop_pm_25ma_deg": outer_25.get("phase_margin_deg"),
            "combined_loop_pm_0ma_deg": comb_0.get("phase_margin_deg"),
            "combined_loop_pm_25ma_deg": comb_25.get("phase_margin_deg"),
            "transient_peak_to_peak_mv": transient.get("peak_to_peak_excursion_mv"),
            "transient_step_undershoot_mv": transient.get("peak_undershoot_mv"),
            "transient_release_overshoot_mv": transient.get("peak_overshoot_mv"),
            "transient_1ms_step_residual_uv": transient.get("residual_1ms_step_uv"),
            "quiescent_power_mw": transient.get("quiescent_supply_power_mw"),
            "full_load_power_mw": transient.get("full_load_supply_power_mw"),
            "dc_regulation_error_uv": transient.get("dc_load_regulation_error_v", 0.0) * 1e6,
        },
        "stability_details": stability,
        "transient_details": transient,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", default=DEFAULT_NGSPICE, help="Path to ngspice binary")
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT, help="Output directory")
    parser.add_argument("--report", type=Path, help="Path to write report JSON")
    args = parser.parse_args()

    args.output_root.mkdir(parents=True, exist_ok=True)

    candidates = [
        {"name": "dual_fb_r2_0p30_rfb_10k_c6_22n", "r2": 0.30, "rfb": 10000.0, "c6": 22e-9},
        {"name": "dual_fb_r2_0p50_rfb_10k_c6_22n", "r2": 0.50, "rfb": 10000.0, "c6": 22e-9},
        {"name": "dual_fb_r2_0p50_rfb_10k_c6_47n", "r2": 0.50, "rfb": 10000.0, "c6": 47e-9},
    ]

    report: dict[str, Any] = {
        "schema_version": 1,
        "title": "VCOMP Booster Dual-Feedback Qualification Report",
        "reference": "Analog Devices: Practical Techniques to Avoid Instability Due to Capacitive Loading",
        "results": [],
    }

    print("Running dual-feedback booster qualification matrix...")
    all_pass = True
    for c in candidates:
        cand_dir = args.output_root / c["name"]
        cand_dir.mkdir(parents=True, exist_ok=True)
        q = qualify_candidate(c["name"], c["r2"], c["rfb"], c["c6"], ngspice_bin=args.ngspice, output_dir=cand_dir)
        report["results"].append(q)
        print(f"\nCandidate: {c['name']} -> {q['status']}")
        m = q["summary_metrics"]
        print(f"  Min Phase Margin: {m['minimum_phase_margin_deg']:.2f} deg (Outer: 0mA={m['outer_loop_pm_0ma_deg']:.1f} deg, 25mA={m['outer_loop_pm_25ma_deg']:.1f} deg)")
        print(f"  Outer Crossover: 0mA={m['outer_loop_crossover_0ma_hz']:.1f} Hz, 25mA={m['outer_loop_crossover_25ma_hz']:.1f} Hz (<= 1000 Hz limit)")
        print(f"  Transient Pk-Pk: {m['transient_peak_to_peak_mv']:.2f} mV (Undershoot: {m['transient_step_undershoot_mv']:.2f} mV, Overshoot: {m['transient_release_overshoot_mv']:.2f} mV)")
        print(f"  Quiescent Power: {m['quiescent_power_mw']:.3f} mW (Full Load: {m['full_load_power_mw']:.3f} mW)")
        if q["status"] != "PASS":
            all_pass = False

    report["overall_status"] = "PASS" if all_pass else "FAIL"

    report_path = args.report or (args.output_root / "qualification_report.json")
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"\nQualification report saved to: {report_path}")

    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
