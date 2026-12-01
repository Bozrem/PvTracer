"""Recreate the November 13 comparison grid using the normal characterization CLI."""

import argparse
from pathlib import Path

from simulation.characterize.cli import main as characterize
from simulation.characterize.scenarios import ROOT


def commands(build):
    if build == "booster":
        yield "0 ↔ 25 mA load step", ["load-step"]
        yield "12.5 mA loop", ["loop", "--load-ma", "12.5"]
        return

    def caps(*values):
        return [arg for value in values for arg in ("--capacitance-nf", str(value))]

    yield "Fast sweep", ["sweep", *caps(1, 10, 100, 1000, 10000)]
    yield "20 ms settling sweep", ["sweep", "--dwell-ms", "20", *caps(1, 100, 1000)]
    low_current_ma = {"perovskite": "0.3", "silicon": "0.85", "tandem": "1.7"}[build]
    yield "10% nominal current fast sweep", ["sweep", "--isc-ma", low_current_ma, *caps(100, 1000)]
    yield "Hold step", ["step", "--mode", "hold", *caps(1000)]
    yield "Hold loop at half Voc", ["loop", "--mode", "hold", *caps(100)]
    yield "Forced range and calibration", ["range", "--calibrate"]
    if build in ("perovskite", "tandem"):
        victim = "tandem" if build == "perovskite" else "perovskite"
        yield f"{build.capitalize()} sweeps, {victim} holds", [
            "coupling", "--victim", str(ROOT / "simulation/circuits" / f"{victim}.json"),
            "--load-ma", "17",
        ]
        yield "10 µF at half timestep", ["sweep", "--max-step-us", "2.5", *caps(10000)]
    if build == "perovskite":
        yield "Hold step at half timestep", ["step", "--mode", "hold", *caps(1000), "--max-step-us", "2.5"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    builds = ("perovskite", "silicon", "tandem", "booster")
    parser.add_argument("--build", choices=builds, help="run just one build")
    parser.add_argument("--output", type=Path, default=ROOT / "simulation/runs/nov13-replay",
                        help="parent for the new run directories")
    parser.add_argument("--jobs", type=int, help="parallel ngspice workers per command")
    args = parser.parse_args()
    incomplete = False
    job_args = ["--jobs", str(args.jobs)] if args.jobs is not None else []
    for build in (args.build,) if args.build else builds:
        descriptor = ROOT / "simulation/circuits" / f"{build}.json"
        for label, experiment in commands(build):
            # Each independent run gets a fresh directory, even on repeated invocations.
            # November 13 used a shorter timeout for the three half-timestep retries.
            timeout = "45" if "--max-step-us" in experiment else "90"
            result = characterize([
                str(descriptor), experiment[0], "--temperature", "27", "--supply-v", "3.3",
                "--seed", "0", "--abstol-a", "1e-10", "--vntol-v", "1e-5",
                "--timeout-s", timeout, "--output", str(args.output / build),
                "--label", f"{build.capitalize()} · {label}", *job_args, *experiment[1:],
            ])
            incomplete |= bool(result)
    return int(incomplete)


if __name__ == "__main__":
    raise SystemExit(main())
