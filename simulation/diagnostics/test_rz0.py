import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from simulation.diagnostics.channel_loop_gain import run_channel_loop_gain

def test_point(vcmd, cj, rint, cint, rz, rsource=2.0, stop_s=0.1):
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
    if res.get("status") == "PASS":
        dual = res["dual"]
        return f"PASS: PM={dual['phase_margin_deg']:.1f} deg, fc={dual['crossover_hz']:.1f} Hz, GM={dual.get('gain_margin_db', 0):.1f} dB"
    elif res.get("bias_valid"):
        dual = res.get("dual", {})
        pm = dual.get('phase_margin_deg')
        fc = dual.get('crossover_hz')
        pm_s = f"{pm:.1f}" if pm is not None else "None"
        fc_s = f"{fc:.1f}" if fc is not None else "None"
        return f"FAIL (loop): PM={pm_s} deg, fc={fc_s} Hz. Reasons: {res.get('reasons')}"
    else:
        return f"FAIL (bias): {res.get('reasons')}"

print("--- Testing RZ=0, CINT=470n, RINT=20k ---")
print("4.471V, 1nF: ", test_point(4.471, 1e-9, 20e3, 470e-9, 0))
print("2.0V,   1nF: ", test_point(2.0,   1e-9, 20e3, 470e-9, 0))

print("\n--- Testing RZ=0, CINT=470n, RINT=100k ---")
print("4.471V, 1nF: ", test_point(4.471, 1e-9, 100e3, 470e-9, 0, stop_s=0.15))
print("2.0V,   1nF: ", test_point(2.0,   1e-9, 100e3, 470e-9, 0, stop_s=0.15))
