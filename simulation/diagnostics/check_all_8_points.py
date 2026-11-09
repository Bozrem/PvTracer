import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from simulation.diagnostics.channel_loop_gain import run_channel_loop_gain

candidates = [
    # (rint, cint, rz, label)
    (100e3, 1.0e-6, 200.0, "RINT=100k, CINT=1u, RZ=200"),
    (100e3, 1.0e-6, 100.0, "RINT=100k, CINT=1u, RZ=100"),
    (100e3, 470e-9, 200.0, "RINT=100k, CINT=470n, RZ=200"),
    (100e3, 470e-9, 100.0, "RINT=100k, CINT=470n, RZ=100"),
    (50e3, 1.0e-6, 100.0, "RINT=50k, CINT=1u, RZ=100"),
    (50e3, 1.0e-6, 50.0, "RINT=50k, CINT=1u, RZ=50"),
    (50e3, 470e-9, 100.0, "RINT=50k, CINT=470n, RZ=100"),
    (20e3, 1.0e-6, 50.0, "RINT=20k, CINT=1u, RZ=50"),
    (20e3, 470e-9, 50.0, "RINT=20k, CINT=470n, RZ=50"),
]

cj_list = [1e-9, 100e-9, 1e-6, 10e-6]
vcmd_list = [4.471, 2.0]

for rint, cint, rz, label in candidates:
    print(f"\n=======================================================", flush=True)
    print(f"Testing Candidate: {label}", flush=True)
    print(f"=======================================================", flush=True)
    all_ok = True
    params = {
        "R_SOURCE": 2.0,
        "RINT": rint,
        "RMEAS_IN": rint,
        "CINT": cint,
        "C_PLUS": cint,
        "RZ": rz,
        "RZ_PLUS": rz,
    }

    for vcmd in vcmd_list:
        for cj in cj_list:
            stop_s = 0.12 if cj >= 1e-6 else 0.08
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
                all_ok = False

            pm_str = f"{pm:.1f} deg" if pm is not None else "None"
            gm_str = f"{gm:.1f} dB" if gm < 900 else "N/A"
            fc_str = f"{fc:.1f} Hz" if fc is not None else "None"
            reasons = r.get("reasons", [])

            tag = "PASS" if passed else "FAIL"
            print(f"  Vcmd={vcmd:g}V, Cj={cj*1e9:7.0f}n: PM={pm_str:>9}, GM={gm_str:>8}, fc={fc_str:>9} -> {tag}", flush=True)
            if not passed and reasons:
                print(f"     Reasons: {reasons}", flush=True)

    print(f"Result for {label}: {'*** ALL 8 CORNERS PASS DYN-01 ***' if all_ok else 'SOME FAILED'}", flush=True)
