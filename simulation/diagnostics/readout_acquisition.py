"""Run archived readout acquisition cases and compare numerical settings.

Run from the repository root with ``python3 -m simulation.diagnostics.readout_acquisition``.
Each simulator run is retained under ``simulation/runs/readout_acquisition``.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
import math
from pathlib import Path

from simulation.pvtracer_sim.measurements import _interpolate, _read_wrdata
from simulation.pvtracer_sim.runner import run_case


ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "simulation"
CASE_PATH = SIM / "cases/analog_readout_settling.json"
OUTPUT_ROOT = SIM / "runs/readout_acquisition"
LIMIT_V = 9.765625e-6
COMPARISON_LIMIT_V = LIMIT_V * 0.05


def _run_variants(output_root: Path, timeout_s: float, executable: str | None) -> dict[str, dict]:
    base_case = json.loads(CASE_PATH.read_text(encoding="utf-8"))
    base_parameters = base_case["parameters"]
    variants = {
        "baseline": {},
        "half_timestep": {"MAX_STEP": base_parameters["MAX_STEP"] / 2},
        "tenfold_tighter_tolerances": {
            "RELTOL": base_parameters["RELTOL"] / 10,
            "ABSTOL": base_parameters["ABSTOL"] / 10,
            "VNTOL": base_parameters["VNTOL"] / 10,
        },
        "combined": {
            "MAX_STEP": base_parameters["MAX_STEP"] / 2,
            "RELTOL": base_parameters["RELTOL"] / 10,
            "ABSTOL": base_parameters["ABSTOL"] / 10,
            "VNTOL": base_parameters["VNTOL"] / 10,
        },
    }
    reports = {}
    for name, overrides in variants.items():
        case = deepcopy(base_case)
        case["parameters"] = {**base_parameters, **overrides}
        case["diagnostic_run"] = name
        result = run_case(case, simulation_root=SIM, output_root=output_root,
                          executable=executable, timeout_s=timeout_s)
        result_path = Path(result["run_dir"]) / "result.json"
        if not result_path.is_file():
            result["diagnostic_error"] = "runner did not archive result.json"
            reports[name] = result
            continue
        result = json.loads(result_path.read_text(encoding="utf-8"))
        trace_path = Path(result["run_dir"]) / "readout_settling.dat"
        try:
            data, scale = _read_wrdata(trace_path)
            result["diagnostic_data"] = (data, scale)
        except Exception as exc:
            result["diagnostic_error"] = f"strict measurement parsing failed: {type(exc).__name__}: {exc}"
        reports[name] = result
    return reports


def _metric(result: dict, metric_id: str) -> float | None:
    matches = [item for item in result.get("metrics", []) if item.get("id") == metric_id]
    if len(matches) != 1 or not isinstance(matches[0].get("value"), (int, float)):
        return None
    value = float(matches[0]["value"])
    return value if math.isfinite(value) else None


def _report_variant(name: str, result: dict) -> dict:
    parsed = result.get("diagnostic_data")
    if parsed is None:
        return {"name": name, "status": "INVALID", "run_dir": result.get("run_dir"),
                "reasons": result.get("reasons", []) + [result.get("diagnostic_error", "trace unavailable")],
                "metrics": []}
    data, scale = parsed
    rows = []
    for direction, check_id, aperture, offset_vector in (
        ("low_to_high", "held_sample_error_high_after_settle", 12.100348484848e-6, "high_offset"),
        ("high_to_low", "held_sample_error_low_after_settle", 57.100348484848e-6, "low_offset"),
    ):
        residual = _metric(result, check_id)
        check_time = 18e-6 if direction == "low_to_high" else 59e-6
        rows.append({
            "transition": direction,
            "acquisition_aperture_s": aperture,
            "residual_check_time_s": check_time,
            "held_sample_residual_v": residual,
            "held_sample_residual_abs_v": abs(residual) if residual is not None else None,
            "within_acquisition_budget": abs(residual) <= LIMIT_V if residual is not None else False,
            "settled_transfer_offset_v": _interpolate(data[scale], data[offset_vector],
                                                       18e-6 if direction == "low_to_high" else 45e-6,
                                                       "settled transfer reference"),
            "sampling_cap_before_acquisition_v": _interpolate(
                data[scale], data["v(SAMPLE_NODE)"],
                4.9995e-6 if direction == "low_to_high" else 49.9995e-6,
                "retained prior conversion"),
            "sample_node_before_open_v": _interpolate(
                data[scale], data["v(SAMPLE_NODE)"], aperture - 1e-12, "sample node before opening"),
            "adc_in_before_open_v": _interpolate(
                data[scale], data["v(ADC_IN)"], aperture - 1e-12, "ADC input before opening"),
            "adc_in_after_open_v": _interpolate(
                data[scale], data["v(ADC_IN)"], aperture + 1e-9, "ADC input after opening"),
        })
    return {"name": name, "status": result["status"], "run_dir": result["run_dir"],
            "reasons": result.get("reasons", []), "metrics": rows}


def run(output_root: Path = OUTPUT_ROOT, timeout_s: float = 60,
        executable: str | None = None) -> dict:
    raw = _run_variants(output_root, timeout_s, executable)
    variants = {name: _report_variant(name, result) for name, result in raw.items()}
    checks = []
    failed = False
    invalid = False
    for direction_index, direction in enumerate(("low_to_high", "high_to_low")):
        residuals = {name: (variant["metrics"][direction_index]["held_sample_residual_abs_v"]
                            if len(variant["metrics"]) > direction_index else None)
                     for name, variant in variants.items()}
        for name, value in residuals.items():
            if value is None:
                invalid = True
            else:
                failed |= value > LIMIT_V
        comparisons = {}
        for name in ("half_timestep", "tenfold_tighter_tolerances", "combined"):
            if residuals[name] is None or residuals["baseline"] is None:
                comparisons[name] = {"absolute_difference_v": None,
                                     "maximum_difference_v": COMPARISON_LIMIT_V,
                                     "pass": False}
                invalid = True
                continue
            delta = abs(residuals[name] - residuals["baseline"])
            ok = delta < COMPARISON_LIMIT_V
            failed |= not ok
            comparisons[name] = {"absolute_difference_v": delta,
                                 "maximum_difference_v": COMPARISON_LIMIT_V,
                                 "pass": ok}
        checks.append({"transition": direction, "residuals_abs_v": residuals,
                       "within_acquisition_budget": all(value is not None and value <= LIMIT_V for value in residuals.values()),
                       "numerical_comparisons": comparisons})
    invalid |= any(variant["status"] == "INVALID" for variant in variants.values())
    failed |= any(variant["status"] == "FAIL" for variant in variants.values())
    return {
        "schema_version": 1,
        "case_id": "analog_readout_settling",
        "status": "INVALID" if invalid else "FAIL" if failed else "PASS",
        "qualification": False,
        "acquisition_limit_v": LIMIT_V,
        "comparison_limit_v": COMPARISON_LIMIT_V,
        "variants": list(variants.values()),
        "comparisons": checks,
        "archived_runs_root": str(output_root.resolve()),
        "limitations": json.loads(CASE_PATH.read_text(encoding="utf-8"))["limitations"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", help="ngspice executable override")
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--output-root", type=Path, default=OUTPUT_ROOT)
    parser.add_argument("--report", type=Path, help="optional JSON report output")
    args = parser.parse_args()
    result = run(args.output_root, args.timeout, args.ngspice)
    text = json.dumps(result, indent=2, allow_nan=False) + "\n"
    if args.report:
        args.report.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
