"""Command-line entry points for generalized behavioral screening."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

from .engine import DEFAULT_SIMULATION_ROOT, reevaluate, run_experiment


def add_parser(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("screen", help="Adapter-based behavioral screening and reference fixtures")
    commands = parser.add_subparsers(dest="screen_command", required=True)
    listing = commands.add_parser("list", help="List experiments or available DUT adapters")
    listing.add_argument("--json", action="store_true")
    listing.add_argument("--adapters", action="store_true")
    run = commands.add_parser("run", help="Measure errors and margins over explicit environmental conditions")
    run.add_argument("experiment_ids", nargs="*")
    run.add_argument("--all", action="store_true")
    run.add_argument("--experiment", type=Path, action="append", default=[], help="Additional experiment JSON file (repeatable)")
    run.add_argument("--adapter", help="Replace only the DUT adapter; keep source/protocol/limits")
    run.add_argument("--channel-circuit", help="Override the channel circuit file (relative to simulation/)")
    run.add_argument("--parameter", action="append", default=[], metavar="KEY=NUMBER", help="Explicit DUT parameter override (repeatable)")
    run.add_argument("--ngspice")
    run.add_argument("--timeout", type=float)
    run.add_argument("--output", type=Path, default=DEFAULT_SIMULATION_ROOT / "runs" / "screening")
    check = commands.add_parser("recheck", help="Verify and re-evaluate archived waveforms; do not rerun ngspice")
    check.add_argument("run_dir", type=Path)
    check.add_argument("--output", type=Path)
    plot = commands.add_parser("plot", help="Plot verified archived screening IV evidence")
    plot.add_argument("run_dir", type=Path, help="Original screening archive directory or its screening.json")
    plot.add_argument("--condition", dest="conditions", action="append", default=[], metavar="ID",
                      help="Condition to plot (repeatable; default: all conditions)")
    plot.add_argument("--output", type=Path, help="New output directory (defaults to a fresh sibling directory)")
    plot.add_argument("--format", choices=("png", "svg", "both"), default="both")


def _load_json(path: Path) -> dict:
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate JSON key {key!r} in {path}")
            result[key] = value
        return result
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=pairs)
    if not isinstance(data, dict):
        raise ValueError(f"experiment must be an object: {path}")
    return data


def load_experiments(root: Path = DEFAULT_SIMULATION_ROOT) -> list[tuple[Path, dict]]:
    experiments, ids = [], set()
    for path in sorted((root / "screening" / "experiments").glob("*.json")):
        data = _load_json(path)
        experiment_id = data.get("id")
        if not isinstance(experiment_id, str) or experiment_id in ids:
            raise ValueError(f"missing or duplicate experiment id: {path}")
        ids.add(experiment_id)
        experiments.append((path, data))
    return experiments


def _parameters(values: list[str]) -> dict[str, float]:
    result = {}
    for text in values:
        key, separator, value = text.partition("=")
        if not separator or not key or key in result:
            raise ValueError(f"parameter must be a unique KEY=NUMBER: {text!r}")
        try:
            number = float(value)
        except ValueError as exc:
            raise ValueError(f"parameter must be numeric: {text!r}") from exc
        if not math.isfinite(number):
            raise ValueError(f"parameter must be finite: {text!r}")
        result[key] = number
    return result


def _print_result(result: dict) -> None:
    print(f"{result['status']}  {result.get('experiment_id', 'screening')}")
    for condition in result.get("conditions", []):
        settings = condition.get("condition", {})
        print(f"  {condition['status']:<7} {condition['id']}  "
              f"temperature={settings.get('temperature_c')} C  settling={settings.get('settle_s')} s")
    for metric_id, item in result.get("summary", {}).items():
        if "minimum_margin" not in item:
            print(f"  {metric_id}: INVALID evidence")
            continue
        error = item.get("maximum_observed_absolute_error")
        prefix = f"max observed error={error:.8g} {item['unit']}; " if error is not None else ""
        print(f"  {metric_id}: {prefix}minimum margin={item['minimum_margin']:.8g} {item['unit']} "
              f"at {item['worst_margin_condition']}")
    for reason in result.get("reasons", []):
        print(f"  {reason}")
    print(f"  Report: {Path(result['run_dir']) / 'screening.json'}")
    print("  Qualification: NOT_ASSESSED")


def execute(args: argparse.Namespace) -> int:
    try:
        if args.screen_command == "recheck":
            result = reevaluate(args.run_dir, output_root=args.output)
            _print_result(result)
            return 0 if result["status"] == "PASS" else (2 if result["status"] == "INVALID" else 1)
        if args.screen_command == "plot":
            from .plotting import plot_archive
            result = plot_archive(args.run_dir, output_root=args.output,
                                  condition_ids=args.conditions or None, format=args.format)
            for item in result["skipped"]:
                print(f"SKIPPED {item['id']}: {item['reasons']}")
            print(f"Plots: {result['output_dir']}")
            print(f"Index: {result['index']}")
            for filename in result["files"]:
                print(f"  {filename}")
            return 0
        if args.screen_command == "list" and args.adapters:
            from .adapters import list_adapters
            adapters = list_adapters()
            if args.json:
                print(json.dumps(adapters, indent=2, allow_nan=False))
            else:
                for adapter in adapters:
                    print(f"{adapter['id']:<26} {adapter.get('description', '')}")
            return 0
        available = load_experiments()
        if args.screen_command == "list":
            if args.json:
                print(json.dumps([data for _, data in available], indent=2, allow_nan=False))
            else:
                for _, data in available:
                    print(f"{data['id']:<28} {data['adapter']:<24} {data.get('description', '')}")
            return 0
        if args.timeout is not None and (not math.isfinite(args.timeout) or args.timeout <= 0):
            raise ValueError("timeout must be positive and finite")
        if not args.all and not args.experiment_ids and not args.experiment:
            raise ValueError("select experiment IDs, --experiment FILE, or --all explicitly")
        unknown = set(args.experiment_ids) - {data["id"] for _, data in available}
        if unknown:
            raise ValueError(f"unknown screening experiments: {sorted(unknown)}")
        selected = [(path, data) for path, data in available if args.all or data["id"] in args.experiment_ids]
        selected.extend((path, _load_json(path)) for path in args.experiment)
        if not selected:
            raise ValueError("no screening experiments selected")
        overrides = _parameters(args.parameter)
        results = []
        for path, submitted in selected:
            experiment = dict(submitted)
            if args.adapter:
                experiment["adapter"] = args.adapter
                # An adapter replacement must not inherit parameters belonging
                # to a different DUT; explicit CLI values remain intentional.
                if args.adapter != submitted.get("adapter"):
                    experiment.pop("adapter_parameters", None)
            if args.channel_circuit:
                experiment["channel_circuit"] = args.channel_circuit
            if overrides:
                experiment["adapter_parameters"] = {**experiment.get("adapter_parameters", {}), **overrides}
            result = run_experiment(experiment, output_root=args.output, executable=args.ngspice,
                                    timeout_s=args.timeout, source_path=path)
            results.append(result)
            _print_result(result)
        return 2 if any(r["status"] == "INVALID" for r in results) else (
            1 if any(r["status"] == "FAIL" for r in results) else 0)
    except (ValueError, TypeError, KeyError, OSError, OverflowError, RuntimeError) as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 2
