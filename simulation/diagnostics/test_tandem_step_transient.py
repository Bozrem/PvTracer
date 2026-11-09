import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from simulation.diagnostics.channel_loop_gain import run_transient_step_damping

params = {
    "R_SOURCE": 2.0,
    "RINT": 84.5e3,
    "RMEAS_IN": 84.5e3,
    "CINT": 470e-9,
    "C_PLUS": 470e-9,
    "RZ": 120,
    "RZ_PLUS": 120,
}

print("===================================================================")
print("Testing Transient Step Response Damping on Tandem Stabilized Loop")
print(f"Parameters: RINT=84.5k, CINT=470n, RZ=120, R_SOURCE=2.0")
print("===================================================================")

for base_v in [4.471, 2.000]:
    step_v = 0.010 if base_v > 3.0 else 0.020
    print(f"\n--- Base V = {base_v:.3f} V, Step = {step_v*1e3:.0f} mV ---")
    for cj in [1e-9, 100e-9, 1e-6, 10e-6]:
        res = run_transient_step_damping(
            channel_circuit="circuits/candidates/channel_t_stabilized.cir",
            profile="tandem",
            base_v=base_v,
            step_v=step_v,
            cj=cj,
            cell_model="realistic",
            step_time_s=0.15,
            hold_after_step_s=0.08,
            parameters=params,
        )
        st = res.get("status")
        if st == "OK":
            mp = res.get("overshoot_pct", 0.0)
            zeta = res.get("damping_ratio_zeta", 1.0)
            pm_eq = res.get("pm_equivalent_deg", 90.0)
            passed = res.get("damping_pass")
            print(f"  Cj={cj*1e9:7.0f} nF -> status={st} | Overshoot={mp:5.2f}% | Zeta={zeta:.4f} | PM_eq={pm_eq:5.1f} deg | Pass={passed}")
        else:
            print(f"  Cj={cj*1e9:7.0f} nF -> status={st} | reasons: {res.get('reasons')}")
