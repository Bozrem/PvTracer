"""Test if .ic inside subckt sets initial operating point under UIC."""
from pathlib import Path
import json

from simulation.diagnostics.full_curve_sweep import execute_sweep_configuration

SIM_ROOT = Path("/Users/remybozung/PerovSat/PvTracer/simulation")
BASE_CIR = (SIM_ROOT / "circuits/candidates/channel_symm_rz_3300.cir").read_text()

# Add .ic inside .subckt
deck = BASE_CIR.replace(
    ".ends PVTRACER_CHANNEL",
    ".ic v(SERVO_OUT)=0.945 v(GATE)=0.945 v(CV_MINUS)=1.861 v(CV_PLUS)=1.861 v(VMEAS)=1.861\n.ends PVTRACER_CHANNEL"
)

cir_path = SIM_ROOT / "circuits/candidates/channel_symm_rz_3300_ic.cir"
cir_path.write_text(deck)

out_dir = SIM_ROOT / "runs/f1_test_symm_3300_ic"
out_dir.mkdir(parents=True, exist_ok=True)

res = execute_sweep_configuration(
    profile="perovskite",
    r_source=30.0,
    label="Symm RZ=3.3k + IC",
    corner_ids=["nominal"],
    output_base_dir=out_dir,
    simulation_root=SIM_ROOT,
    channel_circuit="circuits/candidates/channel_symm_rz_3300_ic.cir",
    booster_circuit="circuits/candidates/booster_dual_feedback.cir",
    timeout_s=120.0,
    max_workers=1,
)
cond = res["conditions"][0]
settling = cond.get("settling", {})
rate = settling.get("settled_rate_pct", 0.0)
count = settling.get("settled_count", 0)
ts = settling.get("worst_settling_time_s")
reasons = cond.get("reasons", [])
print(f"Status: {cond.get('status')}, Settled: {count}/60 ({rate:.1f}%), worst_ts: {ts}")
print("Reasons:", reasons)
