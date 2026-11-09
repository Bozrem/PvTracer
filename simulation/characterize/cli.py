"""Command line interface for comparable SPICE measurements."""

import argparse
import csv
from dataclasses import replace
from itertools import product
import json
from pathlib import Path
from tempfile import mkdtemp

from .circuit import load_circuit
from .experiments import EXPERIMENTS, calibrate, run_experiment
from .scenarios import ROOT, nominal
from .spice import SpiceError


def _delay_rows(result, case):
    for key in ("transient", "calibrated_transient", "application", "release"):
        for delay, errors in result.get(key, {}).get("delay_errors", {}).items():
            for metric, values in errors.items():
                yield {"case": case, "phase": key, "delay_s": delay, "metric": metric,
                       **result["conditions"], **values}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("circuit", type=Path, help="path to a circuit API JSON descriptor")
    parser.add_argument("experiment", choices=sorted(set().union(*EXPERIMENTS.values())))
    parser.add_argument("--cell", choices=("perovskite", "tandem", "silicon"))
    parser.add_argument("--source", choices=("norton", "diode"), default="norton")
    parser.add_argument("--mode", choices=("hold", "sweep"), default="sweep")
    parser.add_argument("--temperature", type=float, action="append", metavar="C")
    parser.add_argument("--capacitance-nf", type=float, action="append")
    parser.add_argument("--supply-v", type=float, default=3.3)
    parser.add_argument("--isc-ma", type=float)
    parser.add_argument("--voc-v", type=float)
    parser.add_argument("--dwell-ms", type=float, action="append")
    parser.add_argument("--jitter", type=float, default=0, help="fractional sweep dwell variation")
    parser.add_argument("--seed", type=int, action="append")
    parser.add_argument("--precondition-ms", type=float, default=20)
    parser.add_argument("--observation-ms", type=float, default=20)
    parser.add_argument("--max-step-us", type=float, default=5)
    parser.add_argument("--probe", help="loop probe name from circuit descriptor")
    parser.add_argument("--command-v", type=float, help="channel AC bias or step target")
    parser.add_argument("--from-v", type=float, help="initial command for a step")
    parser.add_argument("--load-ma", type=float, default=12.5, help="booster AC bias load")
    parser.add_argument("--calibrate", action="store_true",
                        help="fit once at nominal conditions, then report corrected readout")
    parser.add_argument("--output", type=Path, default=ROOT / "simulation/runs",
                        help="parent directory for a new run")
    args = parser.parse_args(argv)
    try:
        circuit = load_circuit(args.circuit)
        if args.experiment not in EXPERIMENTS[circuit.kind]:
            raise ValueError(f"{circuit.kind} experiments: {', '.join(EXPERIMENTS[circuit.kind])}")
        if args.calibrate and args.experiment not in {"step", "sweep", "readout", "compliance"}:
            raise ValueError("--calibrate is available for channel time-domain experiments")
        profile = args.cell or ("tandem" if args.circuit.stem == "tandem" else "perovskite")
        base = nominal(profile)
        base = replace(base, supply_v=args.supply_v, mode=args.mode, source=args.source,
                       isc_a=base.isc_a if args.isc_ma is None else args.isc_ma / 1000,
                       voc_v=base.voc_v if args.voc_v is None else args.voc_v,
                       jitter=args.jitter, precondition_s=args.precondition_ms / 1000,
                       observation_s=args.observation_ms / 1000,
                       max_step_s=args.max_step_us / 1e6)
        cases = [replace(base, temperature_c=temp, capacitance_f=cap / 1e9,
                         dwell_s=dwell / 1000, seed=seed)
                 for temp, cap, dwell, seed in product(
                     args.temperature or [base.temperature_c],
                     args.capacitance_nf or [base.capacitance_f * 1e9],
                     args.dwell_ms or [base.dwell_s * 1000],
                     args.seed or [base.seed])]
        args.output.mkdir(parents=True, exist_ok=True)
        output = Path(mkdtemp(prefix=f"{args.experiment}-", dir=args.output)).resolve()
        records = []
        delay_rows = []
        unavailable = False
        calibration = None
        if args.calibrate:
            try:
                calibration = calibrate(circuit, base, output / "calibration")
                calibration_record = calibration
            except (SpiceError, ValueError) as exc:
                print(f"Calibration unavailable: {exc}")
                calibration_record = {"unavailable": str(exc)}
                unavailable = True
            (output / "calibration.json").write_text(
                json.dumps(calibration_record, indent=2, allow_nan=False) + "\n")
        for i, case in enumerate(cases, 1):
            path = output / f"case-{i:03d}"
            path.mkdir()
            result = run_experiment(circuit, args.experiment, case, path, probe=args.probe,
                                    command_v=args.command_v, from_v=args.from_v,
                                    load_a=args.load_ma / 1000, calibration=calibration)
            result_path = path / "result.json"
            result_path.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
            reasons = [entry["unavailable"] for entry in [result, *result.get("loads", [])]
                       if "unavailable" in entry]
            for reason in reasons:
                print(f"{path.name} measurement unavailable: {reason}")
            unavailable |= bool(reasons)
            records.append(str(result_path.relative_to(output)))
            delay_rows.extend(_delay_rows(result, path.name))
        if delay_rows:
            with (output / "delays.csv").open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(delay_rows[0]))
                writer.writeheader()
                writer.writerows(delay_rows)
        (output / "run.json").write_text(json.dumps({
            "circuit": str(args.circuit.resolve()), "cell": profile,
            "experiment": args.experiment, "cases": records,
        }, indent=2) + "\n")
        print(f"Measurements: {output / 'run.json'}")
        return int(bool(unavailable))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
