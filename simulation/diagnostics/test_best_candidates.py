import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from simulation.diagnostics.channel_loop_gain import run_channel_loop_gain

def eval_config(rint, cint, rz, stop_s=0.25):
    print(f"\n=======================================================")
    print(f"Testing Config: RINT={rint/1e3:.1f}k, CINT={cint*1e9:.0f}n, RZ={rz}")
    print(f"=======================================================")
    all_pass = True
    n_pass = 0
    for vcmd in [4.471, 2.0]:
        for cj in [1e-9, 100e-9, 1e-6, 10e-6]:
            res = run_channel_loop_gain(
                channel_circuit="circuits/candidates/channel_t_stabilized.cir",
                profile="tandem",
                cmd_v=vcmd,
                cj=cj,
                cell_model="realistic",
                stop_s=stop_s,
                parameters={
                    "R_SOURCE": 2.0,
                    "RINT": rint,
                    "RMEAS_IN": rint,
                    "CINT": cint,
                    "C_PLUS": cint,
                    "RZ": rz,
                    "RZ_PLUS": rz,
                },
            )
            status = res.get("status")
            dual = res.get("dual", {})
            pm = dual.get('phase_margin_deg')
            fc = dual.get('crossover_hz')
            gm = dual.get('gain_margin_db')
            pm_s = f"{pm:.1f} deg" if pm is not None else "None"
            fc_s = f"{fc:.1f} Hz" if fc is not None else "None"
            gm_s = f"{gm:.1f} dB" if gm is not None else "None"
            reasons = res.get("reasons", [])
            print(f"  Vcmd={vcmd:5.3f}V, Cj={cj*1e9:7.0f}nF -> {status:7s} | PM={pm_s:>10s}, fc={fc_s:>10s}, GM={gm_s:>10s} | reasons: {reasons}")
            if status == "PASS":
                n_pass += 1
            else:
                all_pass = False
    print(f"Summary for RINT={rint/1e3:.1f}k, CINT={cint*1e9:.0f}n, RZ={rz}: {n_pass}/8 PASS")
    return all_pass

eval_config(100e3, 1e-6, 250, stop_s=0.25)
eval_config(100e3, 1e-6, 330, stop_s=0.25)
eval_config(75e3,  1e-6, 250, stop_s=0.25)
eval_config(75e3,  1e-6, 330, stop_s=0.25)
