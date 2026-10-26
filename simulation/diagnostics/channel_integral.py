"""Screen an unreleased integral-feedthrough candidate as an isolated run set.

The source channel, screening adapters, and decoder are never edited. Each run
uses a temporary simulation root containing the candidate channel and copied
model inputs; the existing screening engine archives the generated deck, trace,
and evaluated experiment result. These diagnostics are not qualification.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from typing import Any

from simulation.pvtracer_sim.measurements import _read_wrdata
from simulation.pvtracer_sim.screening.engine import run_experiment
from simulation.pvtracer_sim.screening.protocol import build_schedule


ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "simulation"
BASE_EXPERIMENT = SIM / "screening/experiments/perovskite_finite_transient.json"
CANDIDATE_CIRCUIT = SIM / "circuits/candidates/channel_integral.cir"
SNAPSHOT_INPUTS = (
    "models/OPAx333.LIB", "models/dmn2024.lib", "models/ina190a4.lib",
    "config/channels.json", "subcircuits/harness.cir",
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _candidate_root(parent: Path) -> Path:
    """Create a run-local simulation tree; circuit/channel.cir is the candidate."""
    root = parent / "simulation_inputs"
    for relative in SNAPSHOT_INPUTS:
        source = SIM / relative
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    channel = root / "circuits/channel.cir"
    channel.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(CANDIDATE_CIRCUIT, channel)
    return root


def _whole_trace(run: dict[str, Any], condition: dict[str, Any], experiment: dict[str, Any]) -> dict[str, Any]:
    entry = run["conditions"][0]
    if run.get("status") == "INVALID" or not entry.get("trace_file"):
        return {"status": "INVALID", "reason": "screening runner did not archive a valid trace"}
    trace = Path(run["run_dir"]) / entry["trace_file"]
    try:
        data, scale = _read_wrdata(trace)
    except Exception as exc:
        return {"status": "INVALID", "reason": f"cannot parse archived trace: {exc}"}
    if scale != "time":
        return {"status": "INVALID", "reason": f"expected time scale, found {scale!r}"}
    schedule = build_schedule(experiment, condition)
    times = data[scale]
    observation_start = schedule["points"][0]["step_at_s"]
    observation_end = schedule["stop_s"]
    observed = [i for i, t in enumerate(times) if observation_start <= t <= observation_end]
    if not observed:
        return {"status": "INVALID", "reason": "trace has no samples in the declared command window"}
    names = ("diag_vmeas", "diag_servo", "diag_gate", "diag_source", "diag_force_p")
    absent = [name for name in names if name not in data]
    if absent:
        return {"status": "INVALID", "reason": f"missing actual-node vectors: {absent}"}
    rails = {}
    for name in names:
        all_values = data[name]
        qualification_values = [data[name][i] for i in observed]
        all_time_ok = min(all_values) >= -0.05 and max(all_values) <= 3.35
        rails[name] = {"all_time_range_v": [min(all_values), max(all_values)],
                       "qualification_window_range_v": [min(qualification_values), max(qualification_values)],
                       "all_time_physical_range_check": "PASS" if all_time_ok else "FAIL"}
    truth, reported = data["truth_v"], data["reported_v"]
    current_truth, current_reported = data["truth_i"], data["reported_i"]
    first_command = schedule["points"][0]["command_v"]
    final_command = schedule["points"][-1]["command_v"]
    tail_start = max(observation_start, observation_end - 0.001)
    tail = [i for i in observed if times[i] >= tail_start]
    if not tail:
        return {"status": "INVALID", "reason": "no samples in the final 1 ms window"}
    terminal = [truth[i] for i in observed]
    v_error = [reported[i] - truth[i] for i in observed]
    i_error = [current_reported[i] - current_truth[i] for i in observed]
    tail_v = [truth[i] for i in tail]
    checks = {
        "coverage_s": [times[observed[0]], times[observed[-1]]],
        "observation_window_s": [observation_start, observation_end],
        "terminal_truth_range_v": [min(terminal), max(terminal)],
        "terminal_truth_envelope": {"limits_v": [experiment["limits"]["terminal_min_v"],
                                                    experiment["limits"]["terminal_max_v"]],
                                    "status": "PASS" if min(terminal) >= experiment["limits"]["terminal_min_v"]
                                    and max(terminal) <= experiment["limits"]["terminal_max_v"] else "FAIL"},
        "whole_window_readout": {"max_abs_voltage_error_v": max(map(abs, v_error)),
                                 "max_abs_current_error_a": max(map(abs, i_error))},
        "final_1ms_terminal": {"start_s": tail_start, "target_v": final_command,
                               "range_v": [min(tail_v), max(tail_v)],
                               "peak_to_peak_v": max(tail_v) - min(tail_v),
                               "max_abs_error_v": max(abs(value-final_command) for value in tail_v),
                               "status": "PASS" if max(abs(value-final_command) for value in tail_v) <= 0.001 else "FAIL"},
        "actual_rail_nodes": rails,
        "first_command_v": first_command,
        "qualification_status": "NOT_ASSESSED",
        "trace": str(trace),
    }
    all_status = [checks["terminal_truth_envelope"]["status"], checks["final_1ms_terminal"]["status"],
                  *(item["all_time_physical_range_check"] for item in rails.values())]
    checks["status"] = "FAIL" if "FAIL" in all_status else "PASS"
    return checks


def run(output: Path, timeout_s: float = 20.0) -> dict[str, Any]:
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    session = Path(tempfile.mkdtemp(prefix="candidate-", dir=output))
    candidate_root = _candidate_root(session)
    profile = json.loads((candidate_root / "config/channels.json").read_text())["profiles"]["perovskite"]["parameters"]
    base = json.loads(BASE_EXPERIMENT.read_text(encoding="utf-8"))
    results = []
    for cint, precondition in ((100e-9, 0.01), (1e-6, 0.05), (4.7e-6, 0.2)):
        experiment = json.loads(json.dumps(base))
        experiment["id"] = f"perovskite_integral_cint_{cint:g}"
        experiment["description"] = (
            "UNRELEASED candidate diagnostic: simulation_root circuits/channel.cir contains "
            "circuits/candidates/channel_integral.cir; adapter remains pvtracer-perovskite. "
            + experiment["description"]
        )
        condition = experiment["conditions"][0]
        condition["id"] = f"candidate_channel_integral_cint_{cint:g}"
        condition["parameters"]["CINT"] = cint
        experiment["protocol"]["precondition_s"] = precondition
        schedule = build_schedule(experiment, condition)
        source_json = session / f"{experiment['id']}.json"
        source_json.write_text(json.dumps(experiment, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        result = run_experiment(experiment, output_root=session / "runs",
                                simulation_root=candidate_root, timeout_s=timeout_s,
                                source_path=source_json)
        whole = _whole_trace(result, condition, experiment)
        results.append({"id": experiment["id"], "CINT_F": cint,
                        "CPLUS_F": cint * profile["RINT"] / profile["RMEAS_IN"],
                        "integrator_tau_s": cint * profile["RINT"],
                        "precondition_s": precondition,
                        "scheduled_stop_s": schedule["stop_s"],
                        "runner_status": result["status"], "runner_run_dir": result["run_dir"],
                        "screening_summary": result.get("summary", {}), "whole_trace": whole})
    report = {
        "schema_version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "INVALID" if any(r["runner_status"] == "INVALID" or r["whole_trace"].get("status") == "INVALID"
                                    for r in results)
                 else "FAIL" if any(r["runner_status"] == "FAIL" or r["whole_trace"].get("status") == "FAIL"
                                    for r in results)
                 else "PASS",
        "candidate": {"path": str(CANDIDATE_CIRCUIT), "sha256": _sha(CANDIDATE_CIRCUIT),
                      "status": "unreleased diagnostic topology",
                      "description": "Adds C_PLUS from CV_PLUS to quiet VBIAS with CPLUS=RINT*CINT/RMEAS_IN; no claim of a 600 Hz crossover."},
        "candidate_simulation_root": str(candidate_root), "session_dir": str(session),
        "source_experiment": str(BASE_EXPERIMENT), "timeout_s_per_run": timeout_s,
        "results": results,
        "limitations": [
            "No baseline circuit files, adapter, decoder, hardware, or vendor models were modified.",
            "Candidate has not been synchronized with the schematic or hardware configuration.",
            "Finite PASS/FAIL screens are diagnostic only; this does not establish stability, qualification, or release readiness.",
            "CPLUS equality cancels the ideal feedthrough term only; actual crossover depends on the cell, amplifier models, loading, and full loop.",
        ],
    }
    report_path = session / "channel_integral_report.json"
    report["report_path"] = str(report_path)
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=SIM / "runs/channel_integral")
    parser.add_argument("--timeout", type=float, default=20.0)
    args = parser.parse_args()
    report = run(args.out, args.timeout)
    print(json.dumps(report, indent=2))
    return {"PASS": 0, "FAIL": 1, "INVALID": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
