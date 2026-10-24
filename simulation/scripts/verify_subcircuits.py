#!/usr/bin/env python3
"""Compatibility launcher for the shared simulation CLI."""
from pathlib import Path
import subprocess
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]
raise SystemExit(subprocess.run(
    [sys.executable, "-m", "simulation.pvtracer_sim", "run", "--suite", "subcircuits"],
    cwd=PROJECT_ROOT,
).returncode)
