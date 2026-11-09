import glob
import subprocess
from pathlib import Path

# Let's inspect what happens if SERVO_OUT has an initial condition .ic v(SERVO_OUT)=0.94 v(GATE)=0.94
SIM_ROOT = Path("/Users/remybozung/PerovSat/PvTracer/simulation")
BASE_CIR = (SIM_ROOT / "circuits/candidates/channel_rsource.cir").read_text()

# Create deck with .ic
variant = BASE_CIR.replace(
    ".ends PVTRACER_CHANNEL",
    ".ic v(SERVO_OUT)=0.945 v(GATE)=0.945 v(CV_MINUS)=1.861 v(CV_PLUS)=1.861\n.ends PVTRACER_CHANNEL"
)
path = SIM_ROOT / "circuits/candidates/channel_test_ic.cir"
path.write_text(variant)
print("Created channel_test_ic.cir")
