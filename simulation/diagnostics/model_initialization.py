"""Reproduce model-startup behavior without modifying vendor model files.

Run from the repository root with ``python3 -m simulation.diagnostics.model_initialization``.
This is a numerical/model diagnostic, not a PvTracer qualification test.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any

from simulation.pvtracer_sim.screening.adapters import render_deck
from simulation.pvtracer_sim.screening.protocol import build_schedule
from simulation.pvtracer_sim.measurements import MeasurementError, _read_wrdata


ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "simulation"
MODEL_FILES = (
    SIM / "models/ina190a4.lib", SIM / "models/OPAx333.LIB",
    SIM / "models/dmn2024.lib", SIM / "circuits/channel.cir",
    SIM / "subcircuits/harness.cir",
)
SNAPSHOT_FILES = MODEL_FILES + (
    SIM / "config/channels.json",
    SIM / "screening/experiments/pvtracer_perovskite.json",
    SIM / "pvtracer_sim/screening/adapters.py",
    SIM / "pvtracer_sim/screening/protocol.py",
    SIM / "pvtracer_sim/measurements.py",
    SIM / "pvtracer_sim/runner.py",
)
ERROR_RE = re.compile(r"timestep too small|simulation\(s\) aborted|no convergence|singular matrix|error:", re.I)
DONE_RE = re.compile(r"(?im)^\s*ngspice-\d+\s+done\s*$")


def _hashes() -> dict[str, str]:
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in MODEL_FILES}


def _session_directory(output_root: Path | None) -> Path:
    """Keep each session's snapshot immutable when an output root is reused."""
    if output_root is None:
        return Path(tempfile.mkdtemp(prefix="pvtracer-model-init-"))
    output_root = output_root.resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="session-", dir=output_root))


def _point_includes_to_snapshot(deck: str, snapshot_root: Path) -> str:
    """Make saved decks consume the exact model bytes archived with the report."""
    for source in SNAPSHOT_FILES:
        original = str(source.resolve())
        snap = str((snapshot_root / source.relative_to(ROOT)).resolve())
        deck = deck.replace(original, snap)
    return deck


def _captured_text(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _run_case(name: str, deck: str, out_dir: Path, ngspice: str, timeout: float,
              expected_stop_s: float, max_timestep_s: float, expected_uic: bool) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_dir = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=out_dir))
    deck_path = case_dir / "diagnostic.cir"
    deck_path.write_text(deck, encoding="utf-8")
    binary = shutil.which(ngspice) or ngspice
    command = [binary, "-n", "-D", "ngbehavior=psa", "-b", str(deck_path)]
    try:
        proc = subprocess.run(command,
                              cwd=case_dir, capture_output=True, text=True,
                              timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        stdout = _captured_text(exc.stdout)
        stderr = _captured_text(exc.stderr)
        (case_dir / "stdout.log").write_text(stdout, encoding="utf-8", errors="replace")
        (case_dir / "stderr.log").write_text(stderr, encoding="utf-8", errors="replace")
        return {"id": name, "status": "INVALID", "reason": f"simulator timeout ({timeout:g}s)",
                "run_dir": str(case_dir),
                "command": command, "expected_stop_s": expected_stop_s,
                "maximum_timestep_s": max_timestep_s, "uic": expected_uic,
                "stdout_tail": stdout[-1200:], "stderr_tail": stderr[-1200:]}
    except OSError as exc:
        stderr = f"could not execute ngspice: {exc}"
        (case_dir / "stdout.log").write_text("", encoding="utf-8")
        (case_dir / "stderr.log").write_text(stderr + "\n", encoding="utf-8")
        return {"id": name, "status": "INVALID", "reason": stderr,
                "run_dir": str(case_dir), "command": command,
                "expected_stop_s": expected_stop_s, "maximum_timestep_s": max_timestep_s,
                "uic": expected_uic}
    (case_dir / "stdout.log").write_text(proc.stdout, encoding="utf-8", errors="replace")
    (case_dir / "stderr.log").write_text(proc.stderr, encoding="utf-8", errors="replace")
    combined = proc.stdout + "\n" + proc.stderr
    parse_error = None
    data: dict[str, list[float]] = {}
    scale_name = None
    try:
        data, scale_name = _read_wrdata(case_dir / "trace.dat")
    except MeasurementError as exc:
        parse_error = str(exc)
    failed = (proc.returncode != 0 or ERROR_RE.search(combined) or
              not DONE_RE.search(combined) or parse_error)
    if failed:
        return {"id": name, "status": "INVALID", "reason": parse_error or "ngspice aborted or reported a convergence error",
                "run_dir": str(case_dir),
                "returncode": proc.returncode, "command": command, "expected_stop_s": expected_stop_s,
                "maximum_timestep_s": max_timestep_s, "uic": expected_uic,
                "stdout_tail": proc.stdout[-1200:], "stderr_tail": proc.stderr[-1200:]}
    times = data[scale_name]
    coverage_tolerance = max(2 * max_timestep_s, 1e-9)
    coverage_ok = times[0] <= coverage_tolerance and times[-1] >= expected_stop_s - coverage_tolerance
    observed_max_step = max(b-a for a,b in zip(times, times[1:])) if len(times) > 1 else math.inf
    step_ok = observed_max_step <= max_timestep_s * (1 + 1e-6) + 1e-12
    if scale_name.lower() != "time":
        return {"id": name, "status": "INVALID", "reason": f"transient scale must be named time, found {scale_name!r}",
                "run_dir": str(case_dir),
                "returncode": proc.returncode, "command": command, "scale_name": scale_name,
                "observed_interval_s": [times[0], times[-1]], "expected_interval_s": [0.0, expected_stop_s],
                "maximum_timestep_s": max_timestep_s, "uic": expected_uic}
    if not coverage_ok or not step_ok:
        return {"id": name, "status": "INVALID", "run_dir": str(case_dir),
                "reason": "transient time scale does not cover the declared interval" if not coverage_ok
                          else "transient output exceeded the declared maximum timestep",
                "returncode": proc.returncode, "command": command, "scale_name": scale_name,
                "observed_interval_s": [times[0], times[-1]], "expected_interval_s": [0.0, expected_stop_s],
                "observed_maximum_step_s": observed_max_step, "maximum_timestep_s": max_timestep_s,
                "maximum_step_check": "PASS" if step_ok else "FAIL",
                "coverage_check": "PASS" if coverage_ok else "FAIL", "uic": expected_uic}
    analysis_line = next((line.strip() for line in deck.splitlines()
                          if re.match(r"\s*tran\b", line, re.I)), None)
    spice_options = [line.strip() for line in deck.splitlines()
                     if re.match(r"\s*\.options\b", line, re.I)]
    result: dict[str, Any] = {"id": name, "status": "PASS", "run_dir": str(case_dir), "samples": len(times),
                              "command": command, "scale_name": scale_name,
                              "observed_interval_s": [times[0], times[-1]],
                              "maximum_observed_step_s": observed_max_step,
                              "maximum_step_check": "PASS", "coverage_check": "PASS",
                              "expected_stop_s": expected_stop_s,
                              "maximum_timestep_s": max_timestep_s, "uic": expected_uic,
                              "spice_options": spice_options, "analysis_line": analysis_line}
    result["finite"] = True
    if {"truth_v", "reported_v", "truth_i", "reported_i"} <= data.keys():
        tv, rv = data["truth_v"], data["reported_v"]
        ti, ri = data["truth_i"], data["reported_i"]
        idx = max(range(len(tv)), key=lambda i: abs(rv[i] - tv[i]))
        idy = max(range(len(ti)), key=lambda i: abs(ri[i] - ti[i]))
        result["independent_truth_and_ina_readout"] = {
            "truth_v_range_v": [min(tv), max(tv)], "reported_voltage_range_v": [min(rv), max(rv)],
            "max_abs_voltage_error_v": abs(rv[idx] - tv[idx]),
            "truth_current_range_a": [min(ti), max(ti)], "ina_derived_current_range_a": [min(ri), max(ri)],
            "max_abs_current_error_a": abs(ri[idy] - ti[idy]),
        }
        physical = (min(tv) >= -0.05 and max(tv) <= 1.25 and
                    min(rv) >= -0.05 and max(rv) <= 1.25 and
                    min(ri) >= -0.02 and max(ri) <= 0.02)
        result["physical_range_check"] = "PASS" if physical else "FAIL"
        if not physical:
            result["status"] = "FAIL"
            result["reason"] = "finite simulation contains voltage/current outside broad fixture bounds"
    elif {"truth_i", "reported_i", "ina_output_v"} <= data.keys():
        ti, ri, vo = data["truth_i"], data["reported_i"], data["ina_output_v"]
        idx = max(range(len(ti)), key=lambda i: abs(ri[i] - ti[i]))
        result["independent_truth_and_ina_readout"] = {
            "ina_output_range_v": [min(vo), max(vo)],
            "truth_current_range_a": [min(ti), max(ti)],
            "ina_derived_current_range_a": [min(ri), max(ri)],
            "max_abs_current_error_a": abs(ri[idx] - ti[idx]),
        }
        supply_v = float(re.search(r"(?m)^VCC VS 0 ([0-9.]+)", deck).group(1))
        physical = min(vo) >= 0.20 and max(vo) <= supply_v + 0.1 and min(ri) >= -0.02 and max(ri) <= 0.02
        result["physical_range_check"] = "PASS" if physical else "FAIL"
        if not physical:
            result["status"] = "FAIL"
            result["reason"] = "finite isolated INA simulation is outside broad output/current bounds"
            if expected_uic:
                result["interpretation"] = (
                    "Finite startup transient behavior in this diagnostic only; this is not a device-quality or silicon verdict."
                )
    elif {"truth_v", "reported_v"} <= data.keys() and "opax333_follower" in name:
        truth, reported = data["truth_v"], data["reported_v"]
        settle_start_s = 0.8e-3
        settled = [abs(actual - target) for time_s, target, actual in zip(times, truth, reported)
                   if time_s >= settle_start_s]
        final_error_v = abs(reported[-1] - truth[-1])
        within_rails = min(reported) >= -0.05 and max(reported) <= 3.35
        tracking_ok = final_error_v <= 0.005 and settled and max(settled) <= 0.01
        result["opa_follower_check"] = {
            "output_range_v": [min(reported), max(reported)],
            "supply_rails_check": "PASS" if within_rails else "FAIL",
            "settle_start_s": settle_start_s,
            "final_tracking_error_v": final_error_v,
            "max_tracking_error_after_settle_v": max(settled) if settled else None,
            "settled_tracking_check": "PASS" if tracking_ok else "FAIL",
        }
        if not within_rails or not tracking_ok:
            result["status"] = "FAIL"
            result["reason"] = "finite OPA follower violates rail or settled tracking checks"
    return result


def _channel_decks() -> list[tuple[str, str, float, float, bool]]:
    experiment = json.loads((SIM / "screening/experiments/pvtracer_perovskite.json").read_text())
    condition = experiment["conditions"][0]
    schedule = build_schedule(experiment, condition)
    base = render_deck(experiment, condition, schedule, SIM)
    # A/B only changes the analysis initialization or the electrical supply ramp.
    no_uic = re.sub(r"(tran\s+[^\n]+?)\s+uic(\s*(?:\*.*)?)$", r"\1\2", base,
                    flags=re.I | re.M)
    ramp = base.replace("V_3V3 3V3 0 DC 3.3", "V_3V3 3V3 0 PWL (0 0 1m 3.3)")
    step = float(condition["max_timestep_s"])
    stop = float(schedule["stop_s"])
    return [("channel_uic", base, stop, step, True),
            ("channel_no_uic", no_uic, stop, step, False),
            ("channel_supply_ramp_uic", ramp, stop, step, True)]


def _standalone_ina(supply: float, uic: bool) -> str:
    suffix = " uic" if uic else ""
    return f'''* Isolated vendor INA190A4 at a defined 0.25 V common mode and 1 mV shunt drop.
.options numdgt=15 method=gear reltol=1e-3
.include "{SIM / 'models/ina190a4.lib'}"
VCC VS 0 {supply}
VREF REF 0 0.250
VEN ENABLE 0 {supply}
VIP INP 0 0.251
VIN INM 0 0.250
XINA INP INM OUT REF ENABLE VS 0 INA190A4
RLOAD OUT 0 100k
.control
set wr_vecnames
set wr_singlescale
tran 1u 1m 0 1u{suffix}
let truth_v = v(INP)-v(INM)
let truth_i = truth_v/3.01
let reported_i = ((v(OUT)-0.250)/200)/3.01
let ina_output_v = v(OUT)
wrdata trace.dat truth_i reported_i ina_output_v
quit
.endc
.end
'''


def _standalone_opa() -> str:
    return f'''* Minimal OPAx333 unity-gain follower startup reference.
.options numdgt=15 method=gear reltol=1e-3
.include "{SIM / 'models/OPAx333.LIB'}"
VCC vcc 0 3.3
VIN in 0 0.5
X1 in out vcc 0 out OPAx333
RLOAD out 0 100k
.control
set wr_vecnames
set wr_singlescale
tran 10u 1m 0 10u uic
let truth_v = v(in)
let reported_v = v(out)
wrdata trace.dat truth_v reported_v
quit
.endc
.end
'''


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="root for a unique session containing decks, snapshots, traces, and report JSON")
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args()
    if args.timeout <= 0 or not math.isfinite(args.timeout):
        parser.error("--timeout must be finite and positive")
    output = _session_directory(args.output)
    binary = shutil.which(args.ngspice) or args.ngspice
    version_command = [binary, "-n", "--version"]
    try:
        version_proc = subprocess.run(version_command, capture_output=True, text=True,
                                      timeout=10, check=False)
        version_text = (version_proc.stdout + "\n" + version_proc.stderr).strip()
        if version_proc.returncode != 0:
            version_text = f"version command exited {version_proc.returncode}: {version_text}"
    except (OSError, subprocess.TimeoutExpired) as exc:
        version_text = f"version unavailable: {exc}"
    snapshot_root = output / "input_snapshot"
    snapshot_root.mkdir(exist_ok=True)
    snapshot_hashes = {}
    for source in SNAPSHOT_FILES:
        rel = source.relative_to(ROOT)
        destination = snapshot_root / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        content = source.read_bytes()
        destination.write_bytes(content)
        snapshot_hashes[rel.as_posix()] = hashlib.sha256(content).hexdigest()
    report: dict[str, Any] = {
        "schema_version": 1,
        "scope": "model initialization diagnostic only; not qualification evidence or a device-quality verdict",
        "model_input_sha256": _hashes(),
        "ngspice": {"executable": binary, "version_command": version_command,
                    "version": version_text, "version_exit_code": version_proc.returncode if "version_proc" in locals() else None,
                    "run_options": ["-n", "-D", "ngbehavior=psa", "-b"]},
        "input_snapshot": {"directory": str(snapshot_root), "sha256": snapshot_hashes},
        "vendor_models_modified": False,
        "runs": [],
        "limits": {"fixture_truth_voltage_v": [-0.05, 1.25], "reported_voltage_v": [-0.05, 1.25],
                   "reported_current_a": [-0.02, 0.02]},
    }
    decks = _channel_decks()
    decks.extend((f"ina190_{supply:g}v_{'uic' if uic else 'op'}", _standalone_ina(supply, uic),
                  1e-3, 1e-6, uic) for supply in (3.3, 5.0) for uic in (False, True))
    decks.append(("opax333_follower_uic", _standalone_opa(), 1e-3, 10e-6, True))
    for name, deck, stop, step, uic in decks:
        deck = _point_includes_to_snapshot(deck, snapshot_root)
        report["runs"].append(_run_case(name, deck, output, binary, args.timeout, stop, step, uic))
    statuses = {item["status"] for item in report["runs"]}
    overall = "INVALID" if "INVALID" in statuses else "FAIL" if "FAIL" in statuses else "PASS"
    report["status"] = overall
    report["interpretation"] = (
        "PASS means only that every diagnostic deck ran and stayed within broad physical bounds; "
        "it does not establish channel accuracy. INVALID means at least one run did not produce usable evidence. "
        "A finite physical-range FAIL is retained as a startup/circuit diagnostic observation, not a device-quality verdict. "
        "Each deck includes models from input_snapshot so the captured run can be replayed while that snapshot is retained."
    )
    report_path = output / "report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"status": overall, "report": str(report_path),
                      "runs": [{"id": r["id"], "status": r["status"], "reason": r.get("reason"),
                                "checks": r.get("independent_truth_and_ina_readout")} for r in report["runs"]]},
                     indent=2, allow_nan=False))
    return 0 if overall == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
