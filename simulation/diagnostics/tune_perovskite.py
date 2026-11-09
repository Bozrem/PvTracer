import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from simulation.diagnostics.channel_loop_gain import run_channel_loop_gain

def test_combination(rint, cint, rz):
    params = {
        "R_SOURCE": 30.0,
        "RINT": rint,
        "RMEAS_IN": rint,
        "CINT": cint,
        "C_PLUS": cint,
        "RZ": rz,
    }
    
    cj_list = [1e-9, 100e-9, 1e-6, 10e-6]
    vcmd_list = [0.4, 1.054]
    
    print(f"\nEvaluating RINT={rint/1e3:.0f}k, CINT={cint*1e9:.0f}n, RZ={rz/1e3:.1f}k:")
    all_pass = True
    
    for vcmd in vcmd_list:
        for cj in cj_list:
            stop_s = 0.12 if cj >= 1e-6 else 0.06
            res = run_channel_loop_gain(
                channel_circuit="circuits/candidates/channel_f1_perovskite.cir",
                profile="perovskite",
                cmd_v=vcmd,
                cell_model="realistic",
                cj=cj,
                target_pm_deg=60.0,
                max_fc_hz=1000.0,
                parameters=params,
                stop_s=stop_s,
                timeout_s=25.0,
            )
            st = res.get("status")
            dual = res.get("dual", {})
            pm = dual.get("phase_margin_deg")
            fc = dual.get("crossover_hz")
            gm_pts = dual.get("gain_margin_points", [])
            gm = gm_pts[0]["gm_db"] if gm_pts else 999.0
            
            pm_ok = (pm is not None) and (pm >= 60.0)
            gm_ok = (gm >= 10.0)
            fc_ok = (fc is not None) and (fc <= 1000.0)
            passed = (st == "PASS") and pm_ok and gm_ok and fc_ok
            
            if not passed:
                all_pass = False
            
            pm_s = f"{pm:.1f} deg" if pm is not None else "None"
            gm_s = f"{gm:.1f} dB" if gm < 900 else ">30 dB"
            fc_s = f"{fc:.1f} Hz" if fc is not None else "None"
            print(f"  Vcmd={vcmd:g}V, Cj={cj*1e9:7.0f}n: PM={pm_s:>9}, GM={gm_s:>8}, fc={fc_s:>9} -> {'PASS' if passed else 'FAIL'}")
            if not passed:
                reasons = res.get("reasons", [])
                if reasons:
                    print(f"     Reasons: {reasons}")
    return all_pass

if __name__ == "__main__":
    # Test a few starting points
    candidates = [
        (100e3, 47e-9, 10e3),
        (200e3, 100e-9, 10e3),
        (470e3, 100e-9, 10e3),
        (100e3, 220e-9, 10e3),
    ]
    for rint, cint, rz in candidates:
        ok = test_combination(rint, cint, rz)
        print(f"Outcome: {'*** SUCCESS ***' if ok else 'FAILED'}")
