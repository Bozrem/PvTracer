"""Reproduce, summarize, and probe the source-compensation coupling studies."""

from __future__ import annotations

import argparse
from bisect import bisect_left
from concurrent.futures import ThreadPoolExecutor
import itertools
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

from simulation.characterize.provenance import NGSPICE_ARGS
from simulation.characterize.scenarios import ROOT

DEFAULT_MODES = ("baseline", "victim", "both")
ALL_MODES = ("baseline", "victim", "aggressor", "both")
CHANNELS = ("perovskite", "tandem")


def _adapter_path(cell: str, source_comp: bool) -> Path:
    if source_comp:
        return ROOT / "simulation/circuits/candidates" / f"{cell}-source-comp.json"
    return ROOT / "simulation/circuits" / f"{cell}.json"


def _run_cli(args: list[str], log_path: Path) -> int:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8") as stream:
        proc = subprocess.run([sys.executable, "-m", "simulation.characterize.cli", *args],
                              cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT, check=False)
    return proc.returncode


def _coupling_task(task: tuple[str, str, float, Path]) -> tuple[str, str, int]:
    cell, mode, max_step_us, out_dir = task
    victim = "tandem" if cell == "perovskite" else "perovskite"
    agg_comp = mode in ("both", "aggressor")
    vic_comp = mode in ("both", "victim")
    ic_file = ROOT / "simulation/circuits/candidates/coupling-initialization" / f"{cell}-aggressor.json"
    args = [
        str(_adapter_path(cell, agg_comp)), "coupling",
        "--cell", cell,
        "--victim", str(_adapter_path(victim, vic_comp)),
        "--victim-cell", victim,
        "--initial-conditions", str(ic_file),
        "--max-step-us", f"{max_step_us:g}",
        "--precondition-ms", "20",
        "--observation-ms", "20",
        "--load-ma", "17",
        "--abstol-a", "1e-10",
        "--vntol-v", "1e-5",
        "--timeout-s", "120",
        "--output", str(out_dir),
        "--label", f"{cell} aggressor, {mode} source compensation",
    ]
    code = _run_cli(args, out_dir / f"{cell}-{mode}.log")
    return cell, mode, code


def _standalone_task(task: tuple[str, bool, str, str, Path]) -> tuple[str, bool, str, str, int]:
    cell, candidate, mode, exp, out_dir = task
    v = "2.6" if cell == "tandem" else "0.6"
    args = [
        str(_adapter_path(cell, candidate)), exp,
        "--mode", mode,
        "--cell", cell,
        "--command-v", v,
        "--output", str(out_dir),
        "--label", f"{cell} {'candidate' if candidate else 'baseline'} {mode} {exp}",
        "--timeout-s", "90",
        "--abstol-a", "1e-10",
        "--vntol-v", "1e-5",
    ]
    if exp == "step":
        args.extend(["--from-v", f"{float(v) + 0.1:g}",
                     "--precondition-ms", "20", "--observation-ms", "20", "--max-step-us", "5"])
    code = _run_cli(args, out_dir / f"{cell}-{'cand' if candidate else 'base'}-{mode}-{exp}.log")
    return cell, candidate, mode, exp, code


def _peak_delta(signal: dict) -> dict:
    return max((signal["min"], signal["max"]), key=lambda item: abs(item["delta"]))


def _read_waveform(path: Path) -> tuple[list[str], list[list[float]]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    headers = lines[0].split()
    rows = [[float(cell) for cell in line.split()] for line in lines[1:] if line.strip()]
    return headers, rows


def _interp_row(times: list[float], rows: list[list[float]], at: float) -> list[float]:
    idx = bisect_left(times, at)
    if idx == 0:
        return rows[0]
    if idx == len(times):
        return rows[-1]
    if times[idx] == at:
        return rows[idx]
    t0, t1 = times[idx - 1], times[idx]
    frac = (at - t0) / (t1 - t0)
    return [a + frac * (b - a) for a, b in zip(rows[idx - 1], rows[idx])]


def _selected_entry_extrema(waveform_path: Path, event_s: float, window_end_s: float) -> tuple[float, float] | None:
    if not waveform_path.is_file():
        return None
    headers, rows = _read_waveform(waveform_path)
    if "time" not in headers or "aggressor_terminal_v" not in headers:
        return None
    times = [row[0] for row in rows]
    if times[-1] < window_end_s - 1e-10:
        return None
    v_col = headers.index("aggressor_terminal_v")
    pre_v = _interp_row(times, rows, event_s)[v_col]
    segment = [r for r in rows if event_s <= r[0] <= window_end_s]
    segment.extend([_interp_row(times, rows, event_s), _interp_row(times, rows, window_end_s)])
    worst = max(segment, key=lambda r: abs(r[v_col] - pre_v))
    return (worst[v_col] - pre_v) * 1e3, (worst[0] - event_s) * 1e6


def _summarize_run(run_json: Path) -> None:
    manifest = json.loads(run_json.read_text(encoding="utf-8"))
    run_dir = run_json.parent
    label = manifest.get("label") or run_dir.name
    print(f"{label} ({run_dir})")
    for case_rel in manifest.get("cases", []):
        case = json.loads((run_dir / case_rel).read_text(encoding="utf-8"))
        for scenario in ("external_load", "aggressor"):
            section = case.get(scenario, {})
            if "unavailable" in section:
                print(f"  {scenario}: unavailable: {section['unavailable'][-200:]}")
                continue
            for phase in ("application", "release"):
                phase_data = section.get(phase, {})
                signals = phase_data.get("signals", {})
                victim = signals.get("victim_terminal_v")
                rail = signals.get("booster_output_v")
                if not victim or not rail:
                    continue
                v_pk = _peak_delta(victim)
                r_pk = _peak_delta(rail)
                tail = victim.get("tail_from_1ms", {})
                tail_str = (f"{tail['signed_delta'] * 1e3:+.4f} mV"
                            if "signed_delta" in tail else tail.get("unavailable", "—"))
                print(f"  {scenario}/{phase:<11} victim pk {v_pk['delta'] * 1e3:+.4f} mV @ {v_pk['delay_s'] * 1e6:.2f} us; "
                      f"tail>=1ms {tail_str}; VCOMP pk {r_pk['delta'] * 1e3:+.4f} mV")
            if scenario == "aggressor" and section.get("point_updates_s"):
                updates = section["point_updates_s"]
                if len(updates) >= 2:
                    entry = _selected_entry_extrema(run_dir / "case-001/aggressor/waveform.dat",
                                                    updates[0], updates[1])
                    if entry is not None:
                        print(f"  aggressor/entry-hold   selected ΔV {entry[0]:+.4f} mV @ {entry[1]:.2f} us")


def cmd_run(args: argparse.Namespace) -> int:
    out_dir = args.output.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    tasks = [(cell, mode, args.max_step_us, out_dir) for mode in args.modes for cell in args.cells]
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(_coupling_task, tasks))
    for cell, mode, code in results:
        print(f"{cell} {mode}: exit {code}")
    return 0 if all(code == 0 for _, _, code in results) else 1


def cmd_standalone(args: argparse.Namespace) -> int:
    out_dir = args.output.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    tasks = [(*combo, out_dir)
             for combo in itertools.product(args.cells, (False, True), ("hold", "sweep"), ("loop", "step"))]
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(_standalone_task, tasks))
    for cell, cand, mode, exp, code in results:
        print(f"{cell} {'cand' if cand else 'base'} {mode} {exp}: exit {code}")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    manifests = sorted({p for target in args.paths for p in
                        ([target / "run.json"] if (target / "run.json").is_file()
                         else target.rglob("run.json"))})
    if not manifests:
        print("No run.json files found.")
        return 1
    for run_json in manifests:
        _summarize_run(run_json)
    return 0


def cmd_probe(args: argparse.Namespace) -> int:
    """Replay a staged coupling deck with internal FET/gate/source/drain vectors."""
    source = args.run_dir.resolve()
    deck_path = source / "run.cir"
    if not deck_path.is_file():
        raise FileNotFoundError(f"missing run.cir in {source}")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source / "dependencies", out / "dependencies", dirs_exist_ok=True)
    role = args.role
    extra = {
        "gate": f"v(x{role}_dut.gate,shared_ground)",
        "source": f"v(x{role}_dut.x_channel.source_int,shared_ground)",
        "swsrc": f"v(x{role}_dut.source,shared_ground)",
        "vgs": f"v(x{role}_dut.gate,x{role}_dut.x_channel.source_int)",
        "idrain": f"i(v.x{role}_dut.x_channel.v_am)",
        "pos": f"v({role}_cell_p,shared_ground)",
        "neg": f"v({role}_cell_n,shared_ground)",
        "igate": f"(v({role}_probe_servo_b)-v(x{role}_dut.gate))/100",
        "gatedrive": f"v({role}_probe_servo_b,shared_ground)",
    }
    deck = deck_path.read_text(encoding="utf-8")
    extra_lets = "\n".join(f"let {k} = real({expr})" for k, expr in extra.items())
    patched, count = re.subn(
        r"^wrdata\s+(.*)$",
        lambda m: f"{extra_lets}\nwrdata {m.group(1)} " + " ".join(extra),
        deck,
        count=1,
        flags=re.M,
    )
    if count != 1:
        raise RuntimeError("could not locate wrdata line in run.cir")
    (out / "run.cir").write_text(patched, encoding="utf-8")
    ngspice = shutil.which("ngspice")
    if not ngspice:
        raise RuntimeError("ngspice executable was not found on PATH")
    proc = subprocess.run([ngspice, *NGSPICE_ARGS, "run.cir"], cwd=out,
                          capture_output=True, text=True, check=False)
    (out / "stdout.log").write_text(proc.stdout, encoding="utf-8")
    (out / "stderr.log").write_text(proc.stderr, encoding="utf-8")
    print(f"Probed waveform written to {out / 'waveform.dat'} (exit {proc.returncode})")
    return proc.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="run matched baseline and source-comp coupling suite")
    p_run.add_argument("--cells", nargs="+", choices=CHANNELS, default=list(CHANNELS))
    p_run.add_argument("--modes", nargs="+", choices=ALL_MODES, default=list(DEFAULT_MODES))
    p_run.add_argument("--max-step-us", type=float, default=5.0)
    p_run.add_argument("--jobs", type=int, default=4)
    p_run.add_argument("--output", type=Path, default=ROOT / "simulation/runs/coupling-path-replay")
    p_run.set_defaults(func=cmd_run)

    p_solo = sub.add_parser("standalone", help="run standalone loop/step checks for baseline and candidate")
    p_solo.add_argument("--cells", nargs="+", choices=CHANNELS, default=list(CHANNELS))
    p_solo.add_argument("--jobs", type=int, default=3)
    p_solo.add_argument("--output", type=Path, default=ROOT / "simulation/runs/coupling-path-standalone")
    p_solo.set_defaults(func=cmd_standalone)

    p_rep = sub.add_parser("report", help="print summary metrics from saved coupling run directories")
    p_rep.add_argument("paths", nargs="+", type=Path)
    p_rep.set_defaults(func=cmd_report)

    p_probe = sub.add_parser("probe", help="replay a staged coupling scenario with internal channel vectors")
    p_probe.add_argument("run_dir", type=Path, help="scenario directory containing run.cir and dependencies/")
    p_probe.add_argument("output", type=Path, help="fresh output directory for the replayed run")
    p_probe.add_argument("--role", choices=("victim", "aggressor"), default="victim")
    p_probe.set_defaults(func=cmd_probe)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
