import sys
import math
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from simulation.diagnostics.channel_loop_gain import (
    run_channel_loop_gain,
    run_transient_step_damping,
)

DECK = "circuits/candidates/channel_test_gnd_ref.cir"

def eval_ac_corners(rint, cint, rz, stop_s=0.35, verbose=True):
    corners = [
        (1.054, 1e-9),
        (1.054, 100e-9),
        (1.054, 1e-6),
        (1.054, 10e-6),
        (0.400, 1e-9),
        (0.400, 100e-9),
        (0.400, 1e-6),
        (0.400, 10e-6),
    ]
    params = {
        "R_SOURCE": 30.0,
        "RINT": rint,
        "RMEAS_IN": rint,
        "CINT": cint,
        "C_PLUS": cint,
        "RZ": rz,
    }
    results = []
    all_pass = True
    for vcmd, cj in corners:
        res = run_channel_loop_gain(
            channel_circuit=DECK,
            profile="perovskite",
            cmd_v=vcmd,
            cj=cj,
            cell_model="realistic",
            stop_s=stop_s,
            parameters=params,
        )
        st = res.get("status")
        dual = res.get("dual", {})
        pm = dual.get("phase_margin_deg")
        fc = dual.get("crossover_hz")
        gm_pts = dual.get("gain_margin_points", [])
        gm = gm_pts[0]["gm_db"] if gm_pts else 999.0
        reasons = res.get("reasons", [])
        
        pm_ok = (pm is not None) and (pm >= 60.0)
        gm_ok = (gm >= 10.0)
        fc_ok = (fc is not None) and (fc <= 1000.0)
        passed = (st == "PASS") and pm_ok and gm_ok and fc_ok
        if not passed:
            all_pass = False
            
        results.append({
            "vcmd": vcmd,
            "cj": cj,
            "passed": passed,
            "pm": pm,
            "fc": fc,
            "gm": gm,
            "reasons": reasons,
        })
        if verbose:
            pm_s = f"{pm:.1f} deg" if pm is not None else "None"
            fc_s = f"{fc:.1f} Hz" if fc is not None else "None"
            gm_s = f"{gm:.1f} dB" if gm < 900 else "N/A"
            tag = "PASS" if passed else "FAIL"
            print(f"  Vcmd={vcmd:5.3f}V, Cj={cj*1e9:7.0f}nF -> {tag:4s} | PM={pm_s:>9s}, fc={fc_s:>9s}, GM={gm_s:>8s} | reasons: {reasons}")
            
    return all_pass, results

if __name__ == "__main__":
    test_candidates = [
        # (rint, cint, rz)
        (100e3, 470e-9, 3300.0),
        (200e3, 470e-9, 3300.0),
        (200e3, 1e-6, 1500.0),
        (200e3, 2.2e-6, 1000.0),
    ]
    for rint, cint, rz in test_candidates:
        print(f"\n=======================================================")
        print(f"Testing Candidate: RINT={rint/1e3:.0f}k, CINT={cint*1e9:.0f}n, RZ={rz:.0f} Ohm")
        print(f"=======================================================")
        passed, res = eval_ac_corners(rint, cint, rz)
        print(f"Candidate Result: {'ALL 8 PASS' if passed else 'FAIL'}")
