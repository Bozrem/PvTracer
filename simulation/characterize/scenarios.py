"""Repeatable command schedules and independent source conditions."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import random

from .fixture import Harness

ROOT = Path(__file__).resolve().parents[2]

FULL_SCALE = {"perovskite": (1.5, 0.0035), "silicon": (2.2, 0.010),
              "tandem": (6.0, 0.020)}


@dataclass(frozen=True)
class Conditions:
    voc_v: float
    isc_a: float
    capacitance_f: float
    supply_v: float = 3.3
    temperature_c: float = 27
    mode: str = "sweep"
    dwell_s: float = 0.1 / 60
    jitter: float = 0
    seed: int = 0
    precondition_s: float = 0.02
    observation_s: float = 0.02
    max_step_s: float = 5e-6
    source: str = "norton"
    cell: str = "perovskite"
    harness: Harness = field(default_factory=Harness)
    leakage: dict = field(default_factory=dict)

    def __post_init__(self):
        for name in ("voc_v", "isc_a", "supply_v", "dwell_s", "precondition_s",
                     "observation_s", "max_step_s"):
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be positive and finite")
        if not math.isfinite(self.capacitance_f) or self.capacitance_f < 0:
            raise ValueError("capacitance must be nonnegative and finite")
        if not math.isfinite(self.temperature_c) or self.temperature_c <= -273.15:
            raise ValueError("temperature must be finite and above absolute zero")
        if not 0 <= self.jitter < 1:
            raise ValueError("jitter must be a fractional dwell variation in [0, 1)")
        if self.mode not in {"hold", "sweep"}:
            raise ValueError("mode must be hold or sweep")
        if self.source not in {"norton", "diode"}:
            raise ValueError("source must be norton or diode")
        if self.cell not in {"perovskite", "tandem", "silicon"}:
            raise ValueError("unknown cell profile")


def nominal(cell: str) -> Conditions:
    cells = json.loads((ROOT / "cell-ranges.json").read_text())["cells"]
    for record in cells:
        if record["id"] == cell:
            return Conditions(record["voltageMax_V"], record["currentMax_A"],
                              1e-6 if cell == "perovskite" else 100e-9, cell=cell)
    raise ValueError(f"unknown cell profile: {cell}")


def staircase(values, start_s, durations_s):
    """Return finite-edge command PWL and per-point acquisition times."""
    if len(values) != len(durations_s) or not values:
        raise ValueError("each command requires one dwell duration")
    command = [(0.0, values[0])]
    windows = []
    updates = []
    t = start_s
    previous = values[0]
    for value, duration in zip(values, durations_s):
        edge = min(1e-6, duration / 100)
        command.extend(((t, previous), (t + edge, value)))
        updates.append(t)
        windows.append([t + ratio * duration for ratio in (0.72, 0.78, 0.84, 0.90)])
        t += duration
        previous = value
    return command, windows, updates, t


def sweep_schedule(conditions: Conditions):
    # Hold the first command during preconditioning, then acquire 60 points.
    commands = [0.8 * conditions.voc_v * (59 - index) / 59 for index in range(60)]
    rng = random.Random(conditions.seed)
    durations = [conditions.dwell_s * (1 + rng.uniform(-conditions.jitter, conditions.jitter))
                 for _ in commands]
    return staircase(commands, conditions.precondition_s, durations)
