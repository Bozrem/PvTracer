"""Command line interface for comparable SPICE measurements."""

from __future__ import annotations

import argparse
import csv
from dataclasses import replace
from itertools import product
import json
import math
import os
from pathlib import Path
import re
from tempfile import mkdtemp

from .circuit import load_circuit
from .experiments import EXPERIMENTS, calibrate, run_experiment
from .fixture import Harness, leakage_deck
from .forced import calibrate_forced
from .provenance import file_identity, run_metadata
from .scenarios import ROOT, nominal
from .spice import NUMERICS, SpiceError, initial_conditions_card, run_parallel


def _delay_rows(result, case):
    for key in ("transient", "calibrated_transient", "application", "release"):
        for delay, errors in result.get(key, {}).get("delay_errors", {}).items():
            for metric, values in errors.items():
                yield {"case": case, "phase": key, "delay_s": delay, "metric": metric,
                       **result["conditions"], **values}


def _fixture_options(path, circuit):
    if path is None:
        return {}
    if circuit.kind != "channel":
        raise ValueError("harness and leakage configuration requires a channel")
    raw = json.loads(path.read_text())
    if not isinstance(raw, dict) or set(raw) - {"harness", "leakage"}:
        raise ValueError("fixture JSON must contain only harness and/or leakage objects")
    try:
        harness = Harness(**raw.get("harness", {}))
    except TypeError as exc:
        raise ValueError(f"invalid harness configuration: {exc}") from exc
    leakage = raw.get("leakage", {})
    leakage_deck(circuit, leakage)
    return {"harness": harness, "leakage": leakage}


def _fixture_specs(raw_values, circuit):
    if not raw_values:
        return [(None, {})], []
    if circuit.kind != "channel":
        raise ValueError("harness and leakage configuration requires a channel")
    entries = []
    unique_paths = {}
    for raw in raw_values:
        if raw.lower() == "none" and not Path(raw).exists():
            entries.append((None, {}))
            continue
        path = Path(raw)
        opts = _fixture_options(path, circuit)
        entries.append((path, opts))
        unique_paths.setdefault(path.resolve(), path)
    return entries, list(unique_paths.values())


def _unavailable(result, path=""):
    if isinstance(result, dict):
        if "unavailable" in result:
            yield f"{path}: {result['unavailable']}" if path else result["unavailable"]
        for key, value in result.items():
            if key != "unavailable":
                yield from _unavailable(value, f"{path}.{key}" if path else key)
    elif isinstance(result, list):
        for i, value in enumerate(result):
            yield from _unavailable(value, f"{path}[{i}]")


def _profile(path, kind="channel"):
    tokens = {tok for tok in re.split(r"[-_.]+", path.stem.lower()) if tok}
    matches = [name for name in ("perovskite", "tandem", "silicon") if name in tokens]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError(f"ambiguous cell profile in {path.name!r}; pass --cell explicitly")
    if kind == "channel":
        print(f"Note: --cell omitted and {path.name!r} does not name a profile; defaulting to 'perovskite'")
    return "perovskite"


def _initial_conditions(path):
    def unique_pairs(pairs):
        nodes = {}
        for node, voltage in pairs:
            if node in nodes:
                raise ValueError(f"duplicate initial-condition node: {node!r}")
            nodes[node] = voltage
        return nodes

    voltages = json.loads(path.read_text(), object_pairs_hook=unique_pairs)
    initial_conditions_card(voltages)
    return voltages


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("circuit", type=Path, help="path to a circuit API JSON descriptor")
    parser.add_argument("experiment", choices=sorted(set().union(*EXPERIMENTS.values())))
    parser.add_argument("--cell", choices=("perovskite", "tandem", "silicon"))
    parser.add_argument("--source", choices=("norton", "diode"), default="norton")
    parser.add_argument("--mode", choices=("hold", "sweep"), action="append")
    parser.add_argument("--temperature", type=float, action="append", metavar="C")
    parser.add_argument("--capacitance-nf", type=float, action="append")
    parser.add_argument("--supply-v", type=float, action="append")
    parser.add_argument("--isc-ma", type=float, action="append")
    parser.add_argument("--voc-v", type=float, action="append")
    parser.add_argument("--dwell-ms", type=float, action="append")
    parser.add_argument("--jitter", type=float, default=0, help="fractional sweep dwell variation")
    parser.add_argument("--seed", type=int, action="append")
    parser.add_argument("--precondition-ms", type=float, default=20)
    parser.add_argument("--observation-ms", type=float, default=20)
    parser.add_argument("--max-step-us", type=float, action="append")
    parser.add_argument("--probe", help="loop probe name from circuit descriptor")
    parser.add_argument("--command-v", type=float, action="append", help="channel AC bias or step target")
    parser.add_argument("--from-v", type=float, action="append", help="initial command for a step")
    parser.add_argument("--load-ma", type=float, action="append", help="booster AC bias or coupling load step")
    parser.add_argument("--fixture", type=str, action="append",
                        help="channel harness and leakage JSON (or 'none' for nominal)")
    parser.add_argument("--victim", type=Path, help="quiet channel descriptor for coupling")
    parser.add_argument("--victim-cell", choices=("perovskite", "tandem", "silicon"))
    parser.add_argument("--victim-fixture", type=Path, help="quiet channel harness and leakage JSON")
    parser.add_argument("--victim-command-v", type=float, action="append", help="quiet channel hold target")
    parser.add_argument("--booster", type=Path, help="shared booster descriptor for coupling")
    parser.add_argument("--shared-supply-ohm", type=float, default=0.1)
    parser.add_argument("--shared-ground-ohm", type=float, default=0.01)
    parser.add_argument("--initial-conditions", type=Path,
                        help="coupling diagnostic: use transient UIC with node voltages from JSON")
    parser.add_argument("--calibrate", action="store_true",
                        help="fit once at nominal conditions, then report corrected readout")
    parser.add_argument("--calibration-protocol", choices=("cell", "forced"),
                        help="calibration method; defaults to forced for range and cell otherwise")
    parser.add_argument("--output", type=Path, default=ROOT / "simulation/runs",
                        help="parent directory for a new run")
    parser.add_argument("--label", type=str.strip, help="short run description saved in run.json")
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1),
                        help="maximum parallel ngspice invocations")
    parser.add_argument("--timeout-s", type=float, default=30, help="wall-clock limit per simulator invocation")
    parser.add_argument("--abstol-a", type=float, help="ngspice absolute current tolerance (A)")
    parser.add_argument("--vntol-v", type=float, help="ngspice absolute voltage tolerance (V)")
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be at least 1")
    numerics = {"timeout_s": args.timeout_s}
    for key, value in (("abstol", args.abstol_a), ("vntol", args.vntol_v)):
        if value is not None:
            numerics[key] = value
    if any(not math.isfinite(v) or v <= 0 for v in numerics.values()):
        parser.error("numerical tolerances and timeout must be finite and positive")
    numerics_token = NUMERICS.set(numerics)
    try:
        circuit = load_circuit(args.circuit)
        if args.experiment not in EXPERIMENTS[circuit.kind]:
            raise ValueError(f"{circuit.kind} experiments: {', '.join(EXPERIMENTS[circuit.kind])}")
        if args.calibrate and args.experiment not in {"step", "sweep", "readout", "compliance", "range"}:
            raise ValueError("--calibrate is available for channel time-domain experiments")
        if args.calibration_protocol and not args.calibrate:
            raise ValueError("--calibration-protocol requires --calibrate")
        if args.experiment == "range" and args.calibration_protocol == "cell":
            raise ValueError("range calibration requires the forced protocol")
        if args.probe is not None and args.experiment != "loop":
            raise ValueError("probe selection is only available for loop analysis")
        if args.initial_conditions is not None and args.experiment != "coupling":
            raise ValueError("--initial-conditions is only available for coupling")
        supply_vs = args.supply_v or [3.3]
        isc_mas = args.isc_ma or [None]
        voc_vs = args.voc_v or [None]
        modes = args.mode or ["sweep"]
        max_step_us_list = args.max_step_us or [5.0]
        command_vs = args.command_v or [None]
        from_vs = args.from_v or [None]
        load_mas = args.load_ma or [None]
        victim_command_vs = args.victim_command_v or [None]
        if len(command_vs) > 1 and args.experiment not in {"step", "loop", "response"}:
            raise ValueError(f"multiple --command-v values are not supported for {args.experiment}")
        if len(from_vs) > 1 and args.experiment != "step":
            raise ValueError(f"multiple --from-v values are not supported for {args.experiment}")
        if len(load_mas) > 1 and args.experiment not in {"loop", "response", "coupling"}:
            raise ValueError(f"multiple --load-ma values are not supported for {args.experiment}")

        profile = args.cell or _profile(args.circuit, circuit.kind)
        base = nominal(profile)
        fixture_entries, fixture_paths = _fixture_specs(args.fixture, circuit)
        base = replace(base, source=args.source, jitter=args.jitter,
                       precondition_s=args.precondition_ms / 1000,
                       observation_s=args.observation_ms / 1000)
        coupling = None
        extra_inputs = {}
        if len(fixture_paths) == 1:
            extra_inputs["fixture"] = fixture_paths[0]
        elif len(fixture_paths) > 1:
            for idx, fixture_path in enumerate(fixture_paths, 1):
                extra_inputs[f"fixture_{idx}"] = fixture_path
        if args.experiment == "coupling":
            if args.victim is None:
                raise ValueError("coupling requires --victim")
            booster_path = args.booster or ROOT / "simulation/circuits/booster.json"
            victim, booster = load_circuit(args.victim), load_circuit(booster_path)
            if victim.kind != "channel" or booster.kind != "booster":
                raise ValueError("coupling requires a channel victim and a booster")
            victim_base = replace(nominal(args.victim_cell or _profile(args.victim, victim.kind)),
                                  source=base.source, mode="hold",
                                  **_fixture_options(args.victim_fixture, victim))
            coupling = {"victim": victim, "booster": booster,
                        "shared_supply_ohm": args.shared_supply_ohm,
                        "shared_ground_ohm": args.shared_ground_ohm}
            extra_inputs.update(victim=args.victim, booster=booster_path)
            if args.victim_fixture is not None:
                extra_inputs["victim_fixture"] = args.victim_fixture
            if args.initial_conditions is not None:
                coupling["initial_conditions"] = _initial_conditions(args.initial_conditions)
                extra_inputs["initial_conditions"] = args.initial_conditions
        elif any(x is not None for x in (args.victim, args.victim_cell, args.victim_fixture,
                                         args.victim_command_v, args.booster)):
            raise ValueError("victim and shared booster options require coupling")

        case_specs = []
        for (temp, cap, dwell, seed, supply_v, isc_ma, voc_v, mode,
             max_step_us, (_, fixture_opts), command_v, from_v, load_ma, victim_cmd_v) in product(
                 args.temperature or [base.temperature_c],
                 args.capacitance_nf or [base.capacitance_f * 1e9],
                 args.dwell_ms or [base.dwell_s * 1000],
                 args.seed or [base.seed],
                 supply_vs, isc_mas, voc_vs, modes, max_step_us_list,
                 fixture_entries, command_vs, from_vs, load_mas, victim_command_vs):
            case = replace(
                base,
                temperature_c=temp,
                capacitance_f=cap / 1e9,
                dwell_s=dwell / 1000,
                seed=seed,
                supply_v=supply_v,
                isc_a=base.isc_a if isc_ma is None else isc_ma / 1000,
                voc_v=base.voc_v if voc_v is None else voc_v,
                mode=mode,
                max_step_s=max_step_us / 1e6,
                **fixture_opts,
            )
            load_a = load_ma / 1000 if load_ma is not None else (.017 if coupling is not None else .0125)
            case_specs.append((case, command_v, from_v, load_a, victim_cmd_v))

        metadata = run_metadata(args.circuit)
        if args.initial_conditions is not None:
            metadata["simulator_settings"]["transient_initialization"] = "uic"
        if extra_inputs:
            metadata["additional_inputs"] = {key: file_identity(path)
                                             for key, path in extra_inputs.items()}
        args.output.mkdir(parents=True, exist_ok=True)
        output = Path(mkdtemp(prefix=f"{args.experiment}-", dir=args.output)).resolve()
        records = []
        delay_rows = []
        unavailable = False
        calibration = None
        if args.calibrate:
            try:
                protocol = args.calibration_protocol or ("forced" if args.experiment == "range" else "cell")
                calibrator = calibrate_forced if protocol == "forced" else calibrate
                cal_fixture_opts = (
                    fixture_entries[0][1]
                    if len(fixture_entries) == 1
                    else ({} if any(path is None for path, _ in fixture_entries) else fixture_entries[0][1])
                )
                cal_ref = replace(
                    base,
                    supply_v=supply_vs[0],
                    mode=modes[0],
                    isc_a=base.isc_a if (len(isc_mas) != 1 or isc_mas[0] is None) else isc_mas[0] / 1000,
                    voc_v=base.voc_v if (len(voc_vs) != 1 or voc_vs[0] is None) else voc_vs[0],
                    max_step_s=max_step_us_list[0] / 1e6,
                    **cal_fixture_opts,
                )
                reference = replace(cal_ref, harness=Harness(), leakage={}) if protocol == "forced" else cal_ref
                calibration = calibrator(circuit, reference, output / "calibration", jobs=args.jobs)
                calibration_record = calibration
                for reason in _unavailable(calibration):
                    print(f"Calibration unavailable: {reason}")
                    unavailable = True
                if args.experiment != "range" and any(
                    "gain" not in calibration[key] for key in ("voltage", "current")
                ):
                    calibration = None
            except (SpiceError, ValueError) as exc:
                print(f"Calibration unavailable: {exc}")
                calibration_record = {"unavailable": str(exc)}
                unavailable = True
            (output / "calibration.json").write_text(
                json.dumps(calibration_record, indent=2, allow_nan=False) + "\n")

        case_workers = min(args.jobs, len(case_specs))
        inner_jobs = max(1, args.jobs // case_workers)

        def _execute_case(item):
            i, (case, command_v, from_v, load_a, victim_cmd_v) = item
            path = output / f"case-{i:03d}"
            path.mkdir()
            case_coupling = None if coupling is None else {
                **coupling,
                "victim_command_v": victim_cmd_v,
                "victim_conditions": replace(
                    victim_base, supply_v=case.supply_v, temperature_c=case.temperature_c),
            }
            result = run_experiment(circuit, args.experiment, case, path, probe=args.probe,
                                    command_v=command_v, from_v=from_v,
                                    load_a=load_a, calibration=calibration,
                                    coupling=case_coupling, jobs=inner_jobs)
            result_path = path / "result.json"
            result_path.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
            reasons = list(_unavailable(result))
            return path.name, str(result_path.relative_to(output)), reasons, list(_delay_rows(result, path.name))

        for case_name, rel_path, reasons, rows in run_parallel(
            _execute_case, enumerate(case_specs, 1), max_workers=case_workers
        ):
            for reason in reasons:
                print(f"{case_name} measurement unavailable: {reason}")
            unavailable |= bool(reasons)
            records.append(rel_path)
            delay_rows.extend(rows)
        if delay_rows:
            with (output / "delays.csv").open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(delay_rows[0]))
                writer.writeheader()
                writer.writerows(delay_rows)
        manifest = {
            "circuit": str(args.circuit.resolve()), "cell": profile,
            "experiment": args.experiment, "cases": records,
            "calibration": "calibration.json" if args.calibrate else None,
            **metadata,
        }
        if args.label:
            manifest["label"] = args.label
        (output / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")
        print(f"Measurements: {output / 'run.json'}")
        return int(bool(unavailable))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    finally:
        NUMERICS.reset(numerics_token)


if __name__ == "__main__":
    raise SystemExit(main())
