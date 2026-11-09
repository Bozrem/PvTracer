"""Package F1 Exploration Script: Evaluate Candidate Options A, B, and C.

Runs nominal full-curve sweep for candidate parameter variations and reports:
- settled_rate_pct (DYN-02 >= 95%)
- settled_count
- final terminal voltage (Proposal P1 [0, 3 mV])
- peak-to-peak oscillation amplitude during descent
"""
from __future__ import annotations

import glob
import json
import os
from pathlib import Path
import shutil
import sys

from simulation.diagnostics.full_curve_sweep import execute_sweep_configuration

SIM_ROOT = Path(__file__).resolve().parents[1]

def run_candidate(channel_circuit_path: str, label: str, output_dir: Path) -> dict:
    res = execute_sweep_configuration(
        profile="perovskite",
        r_source=30.0,
        label=label,
        corner_ids=["nominal"],
        output_base_dir=output_dir,
        simulation_root=SIM_ROOT,
        channel_circuit=channel_circuit_path,
        booster_circuit="circuits/candidates/booster_dual_feedback.cir",
        timeout_s=120.0,
        max_workers=1,
    )
    cond = res["conditions"][0]
    settling = cond.get("settling", {})
    p1 = cond.get("p1_endpoint", {})
    return {
        "label": label,
        "circuit": channel_circuit_path,
        "status": cond.get("status"),
        "settled_rate_pct": settling.get("settled_rate_pct", 0.0),
        "settled_count": settling.get("settled_count", 0),
        "total_steps": settling.get("total_steps", 60),
        "worst_ts_s": settling.get("worst_settling_time_s"),
        "p1_terminal_mv": p1.get("terminal_voltage_v", 0.0) * 1000.0 if p1.get("terminal_voltage_v") is not None else None,
        "p1_status": p1.get("status"),
        "reasons": cond.get("reasons", [])[:5],
    }

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python f1_exploration.py <circuit_path> <label>")
        sys.exit(1)
    circuit = sys.argv[1]
    lbl = sys.argv[2]
    out = SIM_ROOT / "runs/f1_exploration"
    out.mkdir(parents=True, exist_ok=True)
    summary = run_candidate(circuit, lbl, out)
    print("\n=== Result ===")
    print(json.dumps(summary, indent=2))
