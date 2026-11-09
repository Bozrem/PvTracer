import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from simulation.diagnostics.channel_loop_gain import run_channel_loop_gain

res = run_channel_loop_gain(
    channel_circuit="circuits/candidates/channel_t_stabilized.cir",
    profile="tandem",
    cmd_v=4.471,
    cj=10e-6,
    cell_model="realistic",
    stop_s=0.25,
    parameters={
        "R_SOURCE": 2.0,
        "RINT": 84.5e3,
        "RMEAS_IN": 84.5e3,
        "CINT": 470e-9,
        "C_PLUS": 470e-9,
        "RZ": 120,
        "RZ_PLUS": 120,
    },
)

print("Status:", res.get("status"))
print("Bias Valid:", res.get("bias_valid"))
print("Bias Metrics:", res.get("bias"))
print("Dual Analysis:", res.get("dual"))
print("Reasons:", res.get("reasons"))
