import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from simulation.diagnostics.channel_loop_gain import run_channel_loop_gain

DECK = "circuits/candidates/channel_test_gnd_ref.cir"

CORNERS = [
    (1.054, 1e-9),
    (1.054, 100e-9),
    (1.054, 1e-6),
    (1.054, 10e-6),
    (0.400, 1e-9),
    (0.400, 100e-9),
    (0.400, 1e-6),
    (0.400, 10e-6),
]

def eval_candidate(rint, cint, rz, cdiff, stop_s=0.35):
    params = {
        "R_SOURCE": 30.0,
        "RINT": rint,
        "RMEAS_IN": rint,
        "CINT": cint,
        "C_PLUS": cint,
        "RZ": rz,
        "CDIFF": cdiff,
    }
    
    # Quick filter on the two most difficult corners first:
    # Corner A: 0.4V, 1nF (risk of fc > 1000 Hz, low PM)
    # Corner B: 0.4V, 10uF (risk of low PM)
    for vcmd, cj in [(0.400, 1e-9), (0.400, 10e-6)]:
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
        
        ok = (st == "PASS") and (pm is not None and pm >= 58.0) and (fc is not None and fc <= 1000.0) and (gm >= 10.0)
        if not ok:
            return False, f"Filtered at {vcmd}V, {cj*1e9:.0f}n: st={st}, PM={pm}, fc={fc}, GM={gm}"
            
    # If filter passed, run ALL 8 corners
    all_results = []
    for vcmd, cj in CORNERS:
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
        ok = (st == "PASS") and (pm is not None and pm >= 60.0) and (fc is not None and fc <= 1000.0) and (gm >= 10.0)
        all_results.append((vcmd, cj, ok, pm, fc, gm))
        if not ok:
            return False, f"Failed at {vcmd}V, {cj*1e9:.0f}n: st={st}, PM={pm}, fc={fc}, GM={gm}"
            
    return True, all_results

if __name__ == "__main__":
    # Test candidates systematically
    grid = [
        # (rint, cint, rz, cdiff)
        (100e3, 470e-9, 3.3e3, 470e-12),
        (100e3, 470e-9, 4.7e3, 470e-12),
        (100e3, 470e-9, 6.8e3, 470e-12),
        (100e3, 470e-9, 10.0e3, 470e-12),
        (100e3, 1.0e-6, 3.3e3, 470e-12),
        (100e3, 1.0e-6, 4.7e3, 470e-12),
        (100e3, 1.0e-6, 6.8e3, 470e-12),
        (100e3, 1.0e-6, 10.0e3, 470e-12),
        (150e3, 470e-9, 3.3e3, 470e-12),
        (150e3, 470e-9, 4.7e3, 470e-12),
        (150e3, 470e-9, 6.8e3, 470e-12),
        (200e3, 470e-9, 3.3e3, 470e-12),
        (200e3, 470e-9, 4.7e3, 470e-12),
        (200e3, 470e-9, 6.8e3, 470e-12),
        # CDIFF=680p
        (100e3, 470e-9, 3.3e3, 680e-12),
        (100e3, 470e-9, 4.7e3, 680e-12),
        (100e3, 470e-9, 6.8e3, 680e-12),
        (100e3, 1.0e-6, 3.3e3, 680e-12),
        (100e3, 1.0e-6, 4.7e3, 680e-12),
        # CDIFF=1n
        (100e3, 470e-9, 3.3e3, 1.0e-9),
        (100e3, 470e-9, 4.7e3, 1.0e-9),
        (100e3, 470e-9, 6.8e3, 1.0e-9),
        (100e3, 1.0e-6, 3.3e3, 1.0e-9),
        (100e3, 1.0e-6, 4.7e3, 1.0e-9),
    ]
    
    for rint, cint, rz, cdiff in grid:
        desc = f"RINT={rint/1e3:.0f}k, CINT={cint*1e9:.0f}n, RZ={rz/1e3:.1f}k, CDIFF={cdiff*1e12:.0f}p"
        passed, res = eval_candidate(rint, cint, rz, cdiff)
        if passed:
            print(f"\n=======================================================")
            print(f"*** FOUND ALL-CORNER PASS: {desc} ***")
            print(f"=======================================================")
            for vcmd, cj, ok, pm, fc, gm in res:
                print(f"  Vcmd={vcmd:5.3f}V, Cj={cj*1e9:7.0f}n: PM={pm:5.1f} deg, fc={fc:6.1f} Hz, GM={gm:5.1f} dB")
            break
        else:
            print(f"  {desc} -> {res}")
