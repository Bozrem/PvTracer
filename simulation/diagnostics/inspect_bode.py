import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from simulation.diagnostics.channel_loop_gain import run_channel_loop_gain

res = run_channel_loop_gain(
    channel_circuit="circuits/candidates/channel_t_stabilized.cir",
    profile="tandem",
    cmd_v=2.0,
    cj=1e-9,
    cell_model="realistic",
    stop_s=0.15,
    parameters={
        "R_SOURCE": 2.0,
        "RINT": 49.9e3,
        "RMEAS_IN": 49.9e3,
        "CINT": 470e-9,
        "C_PLUS": 470e-9,
        "RZ": 100,
        "RZ_PLUS": 100,
    },
)
dual = res.get("dual", {})
freqs = dual.get("freq_hz", [])
mags = dual.get("gain_mag", [])
dbs = dual.get("gain_db", [])
phases = dual.get("phase_deg", [])

print(f"Dual keys: {list(dual.keys())}")
print(f"{'Freq (Hz)':>12s} | {'Gain (dB)':>10s} | {'Phase (deg)':>12s}")
print("-" * 42)
for f, db, p in zip(freqs, dbs, phases):
    if 10 <= f <= 5000:
        # print select frequencies
        if any(abs(f - target) / target < 0.1 for target in [10, 30, 100, 300, 500, 800, 1000, 1500, 2000, 3000, 5000]):
            print(f"{f:12.1f} | {db:10.2f} | {p:12.2f}")

print(f"\nCrossover: {dual.get('crossover_hz')} Hz, PM: {dual.get('phase_margin_deg')} deg")
