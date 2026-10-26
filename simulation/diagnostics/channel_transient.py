"""Run the finite perovskite transient screen and bounded CINT/CDIFF probes.

Every simulator invocation goes through the screening archive runner. The
additional whole-trace checks here are explicitly diagnostic and do not expand
the experiment's requirement credit.
"""
from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import json
from pathlib import Path

from simulation.pvtracer_sim.measurements import _read_wrdata
from simulation.pvtracer_sim.screening.engine import run_experiment


SIMULATION_ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT = SIMULATION_ROOT / "screening/experiments/perovskite_finite_transient.json"


def _whole_trace_checks(run: dict) -> dict:
    entry = run["conditions"][0]
    if run["status"] == "INVALID" or not entry.get("trace_file"):
        return {"status": "INVALID", "reason": "runner did not archive a valid trace"}
    trace_path = Path(run["run_dir"]) / entry["trace_file"]
    data, scale = _read_wrdata(trace_path)
    if scale != "time":
        return {"status": "INVALID", "reason": "trace scale is not time"}
    times = data["time"]
    experiment = json.loads((Path(run["run_dir"]) / "experiment.json").read_text())
    qualification_start = experiment["protocol"]["precondition_s"]
    final_command = 0.35
    tail_start = max(qualification_start, times[-1] - 0.001)
    truth = data["truth_v"]
    qualification = [value for time, value in zip(times, truth) if time >= qualification_start]
    startup = [value for time, value in zip(times, truth) if time < qualification_start]
    tail = [value for time, value in zip(times, truth) if time >= tail_start]
    rail_vectors = ("diag_vmeas", "diag_servo", "diag_gate", "diag_source", "diag_force_p")
    missing = [name for name in rail_vectors if name not in data]
    if missing:
        return {"status": "INVALID", "reason": f"missing actual-node diagnostic vectors: {missing}"}
    rails = {name: {"minimum_v": min(data[name]), "maximum_v": max(data[name]),
                    "status": "PASS" if min(data[name]) >= -0.05 and max(data[name]) <= 3.35 else "FAIL"}
             for name in rail_vectors}
    checks = {
        "qualification_window_terminal": {"start_s": qualification_start,
                                           "minimum_v": min(qualification), "maximum_v": max(qualification),
                                           "status": "PASS" if min(qualification) >= 0.33 and max(qualification) <= 0.42 else "FAIL"},
        "precondition_terminal_diagnostic": {"start_s": times[0], "end_s": qualification_start,
                                             "minimum_v": min(startup) if startup else None,
                                             "maximum_v": max(startup) if startup else None,
                                             "excluded_from_terminal_tracking_verdict": True},
        "late_1ms_command_band": {"start_s": tail_start, "target_v": final_command,
                                  "minimum_v": min(tail), "maximum_v": max(tail),
                                  "peak_to_peak_v": max(tail) - min(tail),
                                  "maximum_absolute_error_v": max(abs(v-final_command) for v in tail),
                                  "status": "PASS" if max(abs(v-final_command) for v in tail) <= 0.001 else "FAIL"},
        "physical_rail_nodes": rails,
        "excluded_from_rail_check": "diag_drain is the cell-side shunt node, not an OPA rail output",
    }
    statuses = [checks["qualification_window_terminal"]["status"], checks["late_1ms_command_band"]["status"],
                *(item["status"] for item in rails.values())]
    checks["status"] = "PASS" if all(value == "PASS" for value in statuses) else "FAIL"
    checks["trace_archive"] = str(trace_path)
    checks["late_window_samples"] = len(tail)
    return checks


def run(out: Path, timeout_s: float = 20.0) -> dict:
    base = json.loads(EXPERIMENT.read_text())
    out.mkdir(parents=True, exist_ok=True)
    runs = out / "runs"
    baseline = run_experiment(base, output_root=runs, simulation_root=SIMULATION_ROOT,
                              timeout_s=timeout_s, source_path=EXPERIMENT)
    baseline_checks = _whole_trace_checks(baseline)
    records = [{"id": "baseline", "runner_status": baseline["status"],
                "run_dir": baseline["run_dir"], "whole_trace": baseline_checks}]
    scans = []
    if baseline["status"] == "FAIL":
        # Explicit 2x2 compensation grid; separate one-factor setting retained
        # to distinguish a CDIFF-only change from its interactions.
        scans = [
            ("grid_cint_100n_cdiff_100p", {"CINT": 100e-9, "CDIFF": 100e-12}),
            ("grid_cint_100n_cdiff_1n", {"CINT": 100e-9, "CDIFF": 1e-9}),
            ("grid_cint_1u_cdiff_100p", {"CINT": 1e-6, "CDIFF": 100e-12}),
            ("grid_cint_1u_cdiff_1n", {"CINT": 1e-6, "CDIFF": 1e-9}),
            ("cdiff_1n_one_factor", {"CDIFF": 1e-9}),
        ]
    for label, overrides in scans:
        trial = copy.deepcopy(base)
        trial["id"] = f"perovskite_finite_transient_{label}"
        trial["conditions"][0]["id"] += f"_{label}"
        trial["conditions"][0]["parameters"].update(overrides)
        result = run_experiment(trial, output_root=runs, simulation_root=SIMULATION_ROOT,
                                timeout_s=timeout_s)
        records.append({"id": trial["id"], "override": overrides,
                        "runner_status": result["status"], "run_dir": result["run_dir"],
                        "whole_trace": _whole_trace_checks(result)})
    finite_candidate = [r for r in records[1:] if r["runner_status"] == "PASS"
                        and r["whole_trace"].get("status") == "PASS"]
    statuses = [status for record in records
                for status in (record["runner_status"], record["whole_trace"].get("status", "INVALID"))]
    if "INVALID" in statuses:
        overall_status = "INVALID"
    elif "FAIL" in statuses:
        overall_status = "FAIL"
    else:
        overall_status = "PASS"
    report = {"schema_version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
              "experiment": str(EXPERIMENT), "timeout_s": timeout_s,
              "overall_status": overall_status,
              "baseline_status": baseline["status"], "scans_run_only_after_finite_baseline_fail": bool(scans),
              "records": records,
              "candidate_only_conclusion": "candidate-only finite diagnostic found" if finite_candidate else "no passing candidate established",
              "qualification_status": "NOT_ASSESSED",
              "limitations": ["Does not claim complete ACC-07 budget or DYN-02 settled response.",
                              "Whole-trace command band is diagnostic; no loop stability or hardware validity inferred."]}
    target = out / ("channel_transient_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json")
    target.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    report["report_path"] = str(target)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path,
                        default=SIMULATION_ROOT / "runs/channel_transient")
    parser.add_argument("--timeout", type=float, default=20.0)
    args = parser.parse_args()
    report = run(args.out, args.timeout)
    print(json.dumps(report, indent=2))
    return {"PASS": 0, "FAIL": 1, "INVALID": 2}[report["overall_status"]]


if __name__ == "__main__":
    raise SystemExit(main())
