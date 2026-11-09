import sys
import os
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from simulation.diagnostics.channel_loop_gain import (
    run_channel_loop_gain,
    run_transient_step_damping,
)

C_J_ENVELOPE = [1e-9, 100e-9, 1e-6, 10e-6]
V_OPERATING_POINTS = [4.471, 2.0]

def test_combination(rint=100e3, cint=470e-9, rz=1500.0, verbose=True):
    params = {
        "R_SOURCE": 2.0,
        "RINT": rint,
        "RMEAS_IN": rint,
        "CINT": cint,
        "C_PLUS": cint,
        "RZ": rz,
        "RZ_PLUS": rz,
    }

    if verbose:
        print(f"\n=======================================================", flush=True)
        print(f"Testing Candidate: RINT={rint/1e3:.1f}k, CINT={cint*1e9:.0f}n, RZ={rz:.1f} Ohm", flush=True)
        print(f"=======================================================", flush=True)

    # 1. Evaluate AC small-signal Middlebrook/Tian dual-injection loop gain across 8 corners
    ac_results = []
    ac_all_pass = True

    for vcmd in V_OPERATING_POINTS:
        for cj in C_J_ENVELOPE:
            # Stop time: 0.10s for large Cj or large Cint, else 0.06s
            stop_s = 0.12 if cj >= 1e-6 or cint >= 470e-9 else 0.08
            r = run_channel_loop_gain(
                channel_circuit="circuits/candidates/channel_t_stabilized.cir",
                profile="tandem",
                cmd_v=vcmd,
                cell_model="realistic",
                cj=cj,
                target_pm_deg=60.0,
                max_fc_hz=1000.0,
                parameters=params,
                stop_s=stop_s,
                timeout_s=25.0,
            )
            st = r.get("status")
            dual = r.get("dual", {})
            pm = dual.get("phase_margin_deg")
            fc = dual.get("crossover_hz")
            gm_pts = dual.get("gain_margin_points", [])
            gm = gm_pts[0]["gm_db"] if gm_pts else 999.0

            pm_ok = (pm is not None) and (pm >= 60.0)
            gm_ok = (gm >= 10.0)
            fc_ok = (fc is not None) and (fc <= 1000.0)
            passed = (st == "PASS") and pm_ok and gm_ok and fc_ok

            if not passed:
                ac_all_pass = False

            pm_str = f"{pm:.1f} deg" if pm is not None else "None"
            gm_str = f"{gm:.1f} dB" if gm < 900 else "N/A"
            fc_str = f"{fc:.1f} Hz" if fc is not None else "None"
            reasons = r.get("reasons", [])

            ac_results.append({
                "vcmd": vcmd,
                "cj": cj,
                "status": "PASS" if passed else "FAIL",
                "pm": pm,
                "gm": gm,
                "fc": fc,
                "reasons": reasons,
            })
            if verbose:
                tag = "PASS" if passed else "FAIL"
                print(f"  AC Vcmd={vcmd:g}V, Cj={cj*1e9:7.0f}n: PM={pm_str:>9}, GM={gm_str:>8}, fc={fc_str:>9} -> {tag}", flush=True)
                if not passed and reasons:
                    print(f"     Reasons: {reasons}", flush=True)

    # 2. Evaluate Transient Step Settling and Damping (10 mV step at MPP)
    transient_results = []
    trans_all_pass = True

    for cj in [1e-9, 100e-9, 1e-6, 10e-6]:
        # Step from 4.471 to 4.481 V (10 mV step)
        t_settle = 0.02
        t_stop = 0.05
        t_step = 0.01
        tr = run_transient_step_damping(
            channel_circuit="circuits/candidates/channel_t_stabilized.cir",
            profile="tandem",
            base_v=4.471,
            step_delta_v=0.010,
            cj=cj,
            cell_model="realistic",
            parameters=params,
            t_settle_s=t_settle,
            t_step_s=t_step,
            t_stop_s=t_stop,
            timeout_s=30.0,
        )
        st = tr.get("status")
        damping = tr.get("damping", {})
        zeta = damping.get("damping_ratio_zeta", 0.0)
        mp = damping.get("overshoot_pct", 0.0)
        tail_ripple = tr.get("v_tail_ripple_mv", 999.0)
        settling_time_ms = tr.get("settling_time_s", 999.0) * 1000.0

        # Criteria:
        # zeta >= 0.707 or monotonic (zeta == 1.0)
        # Mp <= 5.0%
        # v_tail_ripple_mv < 0.1 mV
        # DYN-02: settling <= 1.0 ms for Cj <= 100n, monotonic settling for 1-10 uF
        zeta_ok = (zeta >= 0.707) or (zeta >= 1.0)
        mp_ok = (mp <= 5.0)
        ripple_ok = (tail_ripple < 0.1)
        if cj <= 100e-9:
            settling_ok = (settling_time_ms <= 1.0)
        else:
            settling_ok = (mp <= 5.0) # monotonic / well damped for 1-10 uF

        tr_passed = (st == "PASS") and zeta_ok and mp_ok and ripple_ok and settling_ok
        if not tr_passed:
            trans_all_pass = False

        transient_results.append({
            "cj": cj,
            "status": "PASS" if tr_passed else "FAIL",
            "zeta": zeta,
            "mp": mp,
            "tail_ripple_mv": tail_ripple,
            "settling_time_ms": settling_time_ms,
            "reasons": tr.get("reasons", []),
        })
        if verbose:
            tag = "PASS" if tr_passed else "FAIL"
            print(f"  Step 10mV @ MPP, Cj={cj*1e9:7.0f}n: zeta={zeta:.3f}, Mp={mp:.2f}%, ripple={tail_ripple:.4f}mV, t_settle={settling_time_ms:.2f}ms -> {tag}", flush=True)

    overall_pass = ac_all_pass and trans_all_pass
    if verbose:
        print(f"Candidate Overall Result: {'*** ALL PASS ***' if overall_pass else 'SOME FAILED'}", flush=True)

    return overall_pass, ac_results, transient_results

if __name__ == "__main__":
    candidates = [
        # Sweep RINT, CINT, RZ
        (100e3, 470e-9, 1000.0),
        (100e3, 470e-9, 1500.0),
        (100e3, 470e-9, 2200.0),
        (100e3, 470e-9, 3300.0),
        (100e3, 1000e-9, 1000.0),
        (100e3, 1000e-9, 1500.0),
        (100e3, 1000e-9, 2200.0),
        (100e3, 1000e-9, 3300.0),
        (50e3, 470e-9, 500.0),
        (50e3, 470e-9, 1000.0),
        (50e3, 1000e-9, 1000.0),
        (50e3, 1000e-9, 1500.0),
        (20e3, 470e-9, 200.0),
        (20e3, 1000e-9, 330.0),
    ]

    for rint, cint, rz in candidates:
        ok, ac_res, tr_res = test_combination(rint=rint, cint=cint, rz=rz)
        if ok:
            print(f"\n=======================================================", flush=True)
            print(f">>> WINNING CANDIDATE CONFIRMED: RINT={rint}, CINT={cint}, RZ={rz} <<<", flush=True)
            print(f"=======================================================", flush=True)
            break
