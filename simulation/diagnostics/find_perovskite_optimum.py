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
V_OPERATING_POINTS = [1.054, 0.400]

def test_combination(rint=100e3, cint=220e-9, rz=3300.0, verbose=True):
    params = {
        "R_SOURCE": 30.0,
        "RINT": rint,
        "RMEAS_IN": rint,
        "CINT": cint,
        "C_PLUS": cint,
        "RZ": rz,
    }

    if verbose:
        print(f"\n=======================================================", flush=True)
        print(f"Testing Candidate: RINT={rint/1e3:.1f}k, CINT={cint*1e9:.0f}n, RZ={rz:.1f} Ohm", flush=True)
        print(f"=======================================================", flush=True)

    ac_results = []
    ac_all_pass = True

    for vcmd in V_OPERATING_POINTS:
        for cj in C_J_ENVELOPE:
            stop_s = 0.15 if cj >= 1e-6 or cint >= 470e-9 else 0.08
            r = run_channel_loop_gain(
                profile="perovskite",
                cmd_v=vcmd,
                cell_model="realistic",
                cj=cj,
                target_pm_deg=60.0,
                max_fc_hz=1000.0,
                parameters=params,
                stop_s=stop_s,
                timeout_s=30.0,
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

    if verbose:
        print(f"AC Assessment: {'ALL 8 CORNERS PASS' if ac_all_pass else 'SOME AC FAILED'}", flush=True)

    return ac_all_pass, ac_results

if __name__ == "__main__":
    candidates = [
        # (rint, cint, rz)
        (100e3, 220e-9, 3300.0),
        (100e3, 470e-9, 3300.0),
        (150e3, 220e-9, 3300.0),
        (150e3, 470e-9, 3300.0),
        (200e3, 220e-9, 3300.0),
        (200e3, 470e-9, 3300.0),
        (200e3, 470e-9, 2200.0),
        (200e3, 470e-9, 1500.0),
        (300e3, 470e-9, 2200.0),
    ]

    winners = []
    for rint, cint, rz in candidates:
        ok, ac_res = test_combination(rint=rint, cint=cint, rz=rz)
        if ok:
            print(f">>> CANDIDATE PASSES AC: RINT={rint}, CINT={cint}, RZ={rz} <<<", flush=True)
            winners.append((rint, cint, rz))

    print(f"\nFinal Winners: {winners}")
