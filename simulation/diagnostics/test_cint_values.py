import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from simulation.diagnostics.channel_loop_gain import run_channel_loop_gain

DECK = "circuits/candidates/channel_test_gnd_ref.cir"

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

for cint in [2.2e-6, 4.7e-6, 10e-6]:
    for rz in [2200.0, 3300.0, 4700.0]:
        params = {
            "R_SOURCE": 30.0,
            "RINT": 100e3,
            "RMEAS_IN": 100e3,
            "CINT": cint,
            "C_PLUS": cint,
            "RZ": rz,
        }
        print(f"\n=======================================================")
        print(f"Testing: CINT={cint*1e6:.1f}uF, RZ={rz:.0f} Ohm, RINT=100k")
        print(f"=======================================================")
        all_ok = True
        for vcmd, cj in corners:
            res = run_channel_loop_gain(
                channel_circuit=DECK,
                profile="perovskite",
                cmd_v=vcmd,
                cj=cj,
                cell_model="realistic",
                stop_s=1.2,
                parameters=params,
            )
            st = res.get("status")
            dual = res.get("dual", {})
            pm = dual.get("phase_margin_deg")
            fc = dual.get("crossover_hz")
            gm_pts = dual.get("gain_margin_points", [])
            gm = gm_pts[0]["gm_db"] if gm_pts else 999.0
            reasons = res.get("reasons", [])
            ok = (st == "PASS") and (pm is not None and pm >= 60.0) and (fc is not None and fc <= 1000.0) and (gm >= 10.0)
            if not ok:
                all_ok = False
            pm_s = f"{pm:5.1f} deg" if pm else "  None  "
            fc_s = f"{fc:6.1f} Hz" if fc else "  None  "
            gm_s = f"{gm:5.1f} dB" if gm < 900 else "  >30 dB"
            tag = "PASS" if ok else "FAIL"
            print(f"  Vcmd={vcmd:5.3f}V, Cj={cj*1e9:7.0f}nF -> {tag:4s} | PM={pm_s}, fc={fc_s}, GM={gm_s} | reasons: {reasons}")
        if all_ok:
            print(f"*** ALL 8 CORNERS PASSED FOR CINT={cint*1e6:.1f}uF, RZ={rz:.0f} Ohm! ***")
            sys.exit(0)
