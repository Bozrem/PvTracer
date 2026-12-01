"""Prepare diagnostic channel adapters and leakage fixtures for the thermal review."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from simulation.circuits.candidate import LINEAR_INA190_CIR, write_candidate


def prepare(output: Path) -> None:
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    monitor = output / "linear_ina190.cir"
    monitor.write_text(LINEAR_INA190_CIR, encoding="utf-8")

    for profile in ("perovskite", "silicon", "tandem"):
        for scale in (1, 5):
            write_candidate(
                output,
                f"{profile}-linear-{scale}",
                profile,
                subckt=f"PVTRACER_{profile.upper()}_LEAKAGE",
                sense_divisor=float(scale),
                ina_include=monitor,
                comment=f"Diagnostic {profile} adapter with ideal 200 V/V monitor (sense divisor {scale}).",
            )

    for sign, name in ((1, "positive"), (-1, "negative")):
        fixture = {"leakage": {
            "sense_amp_plus": {"current_a": -sign * 1e-9, "to": "ground"},
            "sense_amp_minus": {"current_a": sign * 1e-9, "to": "ground"},
        }}
        (output / f"{name}.json").write_text(json.dumps(fixture, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="directory for generated adapters and fixtures")
    prepare(parser.parse_args().output)
