import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from simulation.diagnostics.channel_loop_gain import run_channel_loop_gain

def test_point(vcmd, cj, rint, cint, rz, rsource=2.0, stop_s=0.15):
    res = run_channel_loop_gain(
        channel_circuit="circuits/candidates/channel_t_stabilized.cir",
        profile="tandem",
        cmd_v=vcmd,
        cj=cj,
        cell_model="realistic",
        stop_s=stop_s,
        parameters={
            "R_SOURCE": rsource,
            "RINT": rint,
            "RMEAS_IN": rint,
            "CINT": cint,
            "C_PLUS": cint,
            "RZ": rz,
            "RZ_PLUS": rz,
        },
    )
    bias_ok = res.get("bias_valid", False)
    status = res.get("status")
    dual = res.get("dual", {})
    pm = dual.get('phase_margin_deg')
    fc = dual.get('crossover_hz')
    gm = dual.get('gain_margin_db')
    pm_s = f"{pm:.1f} deg" if pm is not None else "None"
    fc_s = f"{fc:.1f} Hz" if fc is not None else "None"
    gm_s = f"{gm:.1f} dB" if gm is not None else "None"
    return {
        "status": status,
        "bias_ok": bias_ok,
        "pm": pm,
        "fc": fc,
        "gm": gm,
        "pm_s": pm_s,
        "fc_s": fc_s,
        "gm_s": gm_s,
        "reasons": res.get("reasons"),
    }

print("Testing RINT=100k, CINT=470n, RZ=100 with stop_s=0.15s...")
for vcmd in [4.471, 2.0]:
    for cj in [1e-9, 100e-9, 1e-6, 10e-6]:
        r = test_point(vcmd, cj, 100e3, 470e-9, 100, stop_s=0.15)
        print(f"  Vcmd={vcmd:5.3f}V, Cj={cj*1e9:7.0f}nF -> {r['status']:4s} | PM={r['pm_s']:>10s}, fc={r['fc_s']:>10s}, GM={r['gm_s']:>10s} | reasons: {r['reasons']}")
