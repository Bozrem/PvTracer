"""Explore an isolated booster feedback topology without modifying the design.

Run from the repository root with ``python3 -m simulation.diagnostics.booster_feedback``.
All simulator inputs and outputs are archived by run_case under
``simulation/runs/booster_feedback_candidate``.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from simulation.pvtracer_sim.measurements import _read_wrdata, _unity_crossings
from simulation.pvtracer_sim.runner import run_case


ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "simulation"
OUTPUT_ROOT = SIM / "runs/booster_feedback_candidate"
OPA_MAX_INPUT_BIAS_A = 30e-12
BOARD_INJECTION_A = 1e-9


def _base_parameters() -> dict:
    config = json.loads((SIM / "config/channels.json").read_text(encoding="utf-8"))
    return dict(config["profiles"]["booster"]["parameters"])


def _case(rfb: float, c6: float, loop_mode: str) -> dict:
    parameters = _base_parameters()
    parameters.update({"RFB_VALUE": rfb, "C6_VALUE": c6,
                       "RELTOL": 1e-5, "ABSTOL": 1e-12, "VNTOL": 1e-8,
                       "OUTER_INJ": 1 if loop_mode == "outer" else 0,
                       "AMP_INJ": 1 if loop_mode == "combined" else 0})
    outputs = [
        "booster_feedback_bias_0ma.dat", "booster_feedback_bias_25ma.dat",
        "booster_feedback_combined_0ma.dat", "booster_feedback_outer_0ma.dat",
        "booster_feedback_combined_25ma.dat", "booster_feedback_outer_25ma.dat",
    ]
    checks = []
    for load in ("0ma", "25ma"):
        checks.extend([
            {"id": f"bias_{load}_minimum", "kind": "value", "file": f"booster_feedback_bias_{load}.dat",
             "vector": "v(vcomp)", "at": 3.3, "unit": "V", "operator": "ge", "limit": 0.24},
            {"id": f"bias_{load}_maximum", "kind": "value", "file": f"booster_feedback_bias_{load}.dat",
             "vector": "v(vcomp)", "at": 3.3, "unit": "V", "operator": "le", "limit": 0.26},
            {"id": f"base_{load}_minimum", "kind": "value", "file": f"booster_feedback_bias_{load}.dat",
             "vector": "v(x_candidate.q1_base)", "at": 3.3, "unit": "V", "operator": "ge", "limit": 0.0},
            {"id": f"base_{load}_maximum", "kind": "value", "file": f"booster_feedback_bias_{load}.dat",
             "vector": "v(x_candidate.q1_base)", "at": 3.3, "unit": "V", "operator": "le", "limit": 3.3},
            {"id": f"driver_{load}_minimum", "kind": "value", "file": f"booster_feedback_bias_{load}.dat",
             "vector": "v(x_candidate.vcomp_drv)", "at": 3.3, "unit": "V", "operator": "ge", "limit": 0.0},
            {"id": f"driver_{load}_maximum", "kind": "value", "file": f"booster_feedback_bias_{load}.dat",
             "vector": "v(x_candidate.vcomp_drv)", "at": 3.3, "unit": "V", "operator": "le", "limit": 3.3},
        ])
        for metric, operator, limit in (("phase_margin", "ge", 60.0), ("crossover", "le", 1000.0)):
            checks.append({"id": f"{loop_mode}_{metric}_{load}", "kind": metric,
                           "file": f"booster_feedback_{loop_mode}_{load}.dat",
                           "real_vector": f"{loop_mode}_real_{load}",
                           "imag_vector": f"{loop_mode}_imag_{load}",
                           "unit": "deg" if metric == "phase_margin" else "Hz",
                           "operator": operator, "limit": limit})
    return {
        "schema_version": 1,
        "id": f"booster_feedback_{loop_mode}_r{int(rfb/1000)}k_c{str(c6).replace('.', 'p')}",
        "description": "Exploratory candidate booster feedback topology; not a physical-design change.",
        "deck": "circuits/candidates/booster_feedback.cir",
        "parameters": parameters,
        "requirements": ["DYN-01", "ARCH-02"],
        "qualification": False,
        "limitations": [
            "Exploratory candidate topology only; no schematic or baseline circuit was changed.",
            "All unity crossings from both combined amp-minus and outer-loop injections are reported; the 1 kHz target is not claimed if crossings are ambiguous or any higher crossing exists.",
            "Datasheet OPA2310 input bias bound ±30 pA gives a conditional R_FB drop of 0.3 uV at 10 kΩ and 3 uV at 100 kΩ; full-temperature and 3.3 V applicability is unqualified, and the macromodel may already include bias current.",
            "Separate ±1 nA board-injection estimate is 10 uV at 10 kΩ and 100 uV at 100 kΩ; sign and interaction are not established here.",
            "Candidate parasitics, transistor spread, temperature, startup, and full production tolerance corners are not assessed.",
        ],
        "required_outputs": outputs,
        "checks": checks,
        "timeout_s": 60,
    }


def _crossings(run_dir: Path, loop: str, load: str) -> dict:
    path = run_dir / f"booster_feedback_{loop}_{load}.dat"
    data, scale = _read_wrdata(path)
    real, imag = data[f"{loop}_real_{load}"], data[f"{loop}_imag_{load}"]
    try:
        crossings = _unity_crossings(data[scale], real, imag)
    except ValueError as exc:
        message = str(exc)
        magnitudes = [math.hypot(r, i) for r, i in zip(real, imag)]
        if "no unity-gain crossing" in message or "frequency coverage must begin above and end below unity gain" in message:
            return {"file": path.name, "all_unity_crossings": [], "in_band_unity_crossing_count": 0,
                    "endpoint_magnitudes": [magnitudes[0], magnitudes[-1]],
                    "status": "NO_CROSSING_IN_SPAN", "target_status": "UNRESOLVED",
                    "reason": message}
        return {"file": path.name, "all_unity_crossings": [], "status": "INVALID",
                "target_status": "UNRESOLVED", "reason": message}
    rows = [{"frequency_hz": frequency, "phase_deg": phase, "phase_margin_deg": 180 + phase}
            for frequency, phase in crossings]
    highest = max(freq for freq, _ in crossings)
    minimum_pm = min(180 + phase for _, phase in crossings)
    target_status = ("UNRESOLVED_MULTIPLE_CROSSINGS" if len(crossings) > 1 else
                     "FAIL" if highest > 1000 or minimum_pm < 60 else "PASS")
    return {"file": path.name,
            "all_unity_crossings": rows,
            "in_band_unity_crossing_count": len(crossings),
            "highest_unity_crossing_hz": highest,
            "minimum_phase_margin_deg": minimum_pm,
            "phase_margin_requirement_deg": 60.0,
            "phase_margin_requirement_met_at_all_crossings": minimum_pm >= 60.0,
            "phase_margin_requirement_failed": minimum_pm < 60.0,
            "all_crossings_at_or_below_1khz": all(freq <= 1000 for freq, _ in crossings),
            "target_status": target_status, "status": "MEASURED"}


def _run_candidate(rfb: float, c6: float, loop_mode: str, output_root: Path,
                   timeout_s: float, executable: str | None) -> dict:
    case = _case(rfb, c6, loop_mode)
    result = run_case(case, simulation_root=SIM, output_root=output_root,
                      executable=executable, timeout_s=timeout_s)
    run_dir = Path(result.get("run_dir", output_root))
    payload = {"case_id": case["id"], "loop_mode": loop_mode, "R_FB_ohm": rfb, "C6_f": c6,
               "runner_status": result.get("status"), "run_dir": str(run_dir),
               "runner_reasons": result.get("reasons", []),
               "opa_input_bias_error_bound_v": OPA_MAX_INPUT_BIAS_A * rfb,
               "board_injection_error_estimate_v": BOARD_INJECTION_A * rfb,
               "loops": {}, "dc_bias_v": {}, "dc_headroom_v": {},
               "interpretation": "UNRESOLVED"}
    issues = []
    for load in ("0ma", "25ma"):
        bias_path = run_dir / f"booster_feedback_bias_{load}.dat"
        try:
            bias_data, bias_scale = _read_wrdata(bias_path)
            payload["dc_bias_v"][load] = bias_data["v(vcomp)"][0]
            payload["dc_headroom_v"][load] = {
                "q1_base": bias_data["v(x_candidate.q1_base)"][0],
                "opa_output": bias_data["v(x_candidate.vcomp_drv)"][0],
            }
        except Exception as exc:
            issues.append(f"{load} DC bias evidence invalid: {type(exc).__name__}: {exc}")
        try:
            payload["loops"][load] = _crossings(run_dir, loop_mode, load)
        except Exception as exc:
            payload["loops"][load] = {"status": "INVALID", "reason": f"{type(exc).__name__}: {exc}"}
            issues.append(f"{loop_mode} {load} crossing analysis invalid")
    loop_statuses = [item.get("status") for item in payload["loops"].values()]
    if result.get("status") == "INVALID" or issues or "INVALID" in loop_statuses:
        payload["status"] = "INVALID"
        payload["issues"] = issues + [
            item.get("reason", "crossing analysis returned INVALID")
            for item in payload["loops"].values() if item.get("status") == "INVALID"
        ]
    else:
        statuses = [item.get("target_status") for item in payload["loops"].values()]
        if "FAIL" in statuses or result.get("status") == "FAIL":
            payload["status"] = "FAIL"
        elif all(status == "PASS" for status in statuses) and result.get("status") == "PASS":
            payload["status"] = "PASS"
        else:
            payload["status"] = "UNRESOLVED"
        payload["interpretation"] = ("ALL_MEASURED_CROSSINGS_MEET_TARGET" if payload["status"] == "PASS"
                                     else "AT_LEAST_ONE_CROSSING_OR_PHASE_MARGIN_REQUIREMENT_FAILED" if payload["status"] == "FAIL"
                                     else "NO_CROSSING_OR_AMBIGUOUS_CROSSINGS")
    return payload


def run(output_root: Path = OUTPUT_ROOT, timeout_s: float = 60,
        executable: str | None = None) -> dict:
    candidates = []
    for rfb in (10_000.0, 100_000.0):
        for c6 in (0.1e-9, 1e-9, 10e-9):
            for loop_mode in ("combined", "outer"):
                candidates.append(_run_candidate(rfb, c6, loop_mode, output_root, timeout_s, executable))
    return {
        "schema_version": 1,
        "experiment": "booster_feedback_candidate",
        "status": "INVALID" if any(item["status"] == "INVALID" for item in candidates)
                  else "FAIL" if any(item["status"] == "FAIL" for item in candidates)
                  else "UNRESOLVED" if any(item["status"] == "UNRESOLVED" for item in candidates) else "PASS",
        "qualification": False,
        "frequency_span_hz": [1.0, 100e6],
        "target_highest_unity_crossing_hz": 1000.0,
        "candidates": candidates,
        "archived_runs_root": str(output_root.resolve()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", help="ngspice executable override")
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--output-root", type=Path, default=OUTPUT_ROOT)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    result = run(args.output_root, args.timeout, args.ngspice)
    text = json.dumps(result, indent=2, allow_nan=False) + "\n"
    if args.report:
        args.report.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
