import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from simulation.diagnostics.channel_loop_gain import run_channel_loop_gain

DECK = "circuits/candidates/channel_test_gnd_ref.cir"

critical_corners = [
    (1.054, 10e-6),  # Hardest for PM at MPP
    (0.400, 1e-9),   # Hardest for fc at 0.4V
    (0.400, 10e-6),  # Hardest for PM at 0.4V
]

candidates = [
    # (rint, cint, rz)
    (100e3, 47e-9, 3300.0),   # Baseline
    (100e3, 470e-9, 1000.0),
    (100e3, 470e-9, 2000.0),
    (100e3, 1e-6, 1000.0),
    (100e3, 1e-6, 2000.0),
    (100e3, 1e-6, 3000.0),
    (200e3, 470e-9, 1000.0),
    (200e3, 470e-9, 2000.0),
    (200e3, 1e-6, 1000.0),
    (200e3, 1e-6, 2000.0),
    (500e3, 1e-6, 1000.0),
    (500e3, 1e-6, 2000.0),
]

for rint, cint, rz in candidates:
    params = {
        "R_SOURCE": 30.0,
        "RINT": rint,
        "RMEAS_IN": rint,
        "CINT": cint,
        "C_PLUS": cint,
        "RZ": rz,
    }
    cand_ok = True
    summary = []
    for vcmd, cj in critical_corners:
        res = run_channel_loop_gain(
            channel_circuit=DECK,
            profile="perovskite",
            cmd_v=vcmd,
            cj=cj,
            cell_model="realistic",
            stop_s=0.8,
            parameters=params,
        )
        st = res.get("status")
        dual = res.get("dual", {})
        pm = dual.get("phase_margin_deg")
        fc = dual.get("crossover_hz")
        gm_pts = dual.get("gain_margin_points", [])
        gm = gm_pts[0]["gm_db"] if gm_pts else 999.0
        
        ok = (st == "PASS") and (pm is not None and pm >= 60.0) and (fc is not None and fc <= 1000.0) and (gm >= 10.0)
        if not ok:
            cand_ok = False
        pm_s = f"{pm:5.1f} deg" if pm else "  None  "
        fc_s = f"{fc:6.1f} Hz" if fc else "  None  "
        summary.append(f"({vcmd}V,{cj*1e9:5.0f}n: PM={pm_s}, fc={fc_s}, ok={ok})")
    print(f"RINT={rint/1e3:3.0f}k, CINT={cint*1e9:5.0f}n, RZ={rz:4.0f} -> {'ALL PASS' if cand_ok else 'FAIL: ' + ' | '.join(summary)}")
