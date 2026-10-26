"""Reproducible VCOMP booster bias, load/release, and loop diagnosis.

Run from the repository root with ``python3 -m simulation.diagnostics.booster_response``.
This is diagnostic-only; it does not edit the shared circuit or claim compliance.
Generated decks, traces, logs, hashes, and results are written under /tmp by default.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import shutil
import tempfile
import re
from typing import Any

from simulation.pvtracer_sim.measurements import _read_wrdata, _unity_crossings
from simulation.pvtracer_sim.runner import run_case


ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "simulation"
VENDOR = SIM / "models/OPA2310.lib"
SOURCE_FILES = (VENDOR, SIM / "circuits/booster.cir")
SUPPLY_V = 3.3
VBIAS_V = 0.25
TARGET_V = 0.25
LOADS_A = (0.017, 0.020, 0.025)
PERIOD_S = 0.010
EDGE_RISE_S = 1e-6


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_loop_measurement_convention() -> dict[str, Any]:
    """Check the supported negative-feedback convention on an analytic loop."""
    frequencies = [10 ** (i / 10) for i in range(61)]
    real, imag = [], []
    for frequency in frequencies:
        a, b = frequency / 10.0, frequency / 1000.0
        denominator_real, denominator_imag = 1.0 - a * b, a + b
        den = denominator_real**2 + denominator_imag**2
        real.append(100.0 * denominator_real / den)
        imag.append(-100.0 * denominator_imag / den)
    crossings = _unity_crossings(frequencies, real, imag)
    if len(crossings) != 1:
        raise ValueError("analytic negative-feedback reference did not have one unity crossing")
    margin = 180.0 + crossings[0][1]
    if not (0.0 < margin < 180.0):
        raise ValueError("analytic negative-feedback reference produced invalid phase margin")
    try:
        _unity_crossings(frequencies, [-x for x in real], [-x for x in imag])
    except ValueError:
        wrong_sign_rejected = True
    else:
        wrong_sign_rejected = False
    if not wrong_sign_rejected:
        raise ValueError("measurement convention accepted the wrong return sign")
    return {"status": "PASS", "reference": "100/((1+jf/10)(1+jf/1000))",
            "phase_margin_deg": margin, "crossover_hz": crossings[0][0],
            "wrong_return_sign_rejected": wrong_sign_rejected}


def _spice_params(c6_f: float, max_step_s: float, reltol: float, method: str) -> str:
    return (f".options method={method} reltol={reltol:.12g} abstol=1e-12 vntol=1e-8\n"
            f".param R9_VALUE=100 C6_VALUE={c6_f:.12g} RBLEED=1k R2_VALUE=1m\n"
            ".param C3_VALUE=47u R_ESR3_VALUE=5m C7_VALUE=10u R_ESR7_VALUE=10m\n"
            ".param C8_VALUE=100n R_ESR8_VALUE=50m")


def _common_deck(c6_f: float, max_step_s: float, reltol: float, method: str,
                 *, injection: float) -> str:
    return f'''* Generated booster diagnostic: R9=100 ohm, R12=1 kohm, C6={c6_f:.12g} F
.include "{VENDOR}"
.include "{SIM / 'circuits/booster.cir'}"
{_spice_params(c6_f, max_step_s, reltol, method)}
V_3V3 VIN 0 DC {SUPPLY_V}
V_REF VBIAS 0 DC {VBIAS_V}
X_BOOST VIN VBIAS VCOMP VCOMP_BOOSTER RBLEED={{RBLEED}} R9_VALUE={{R9_VALUE}} C6_VALUE={{C6_VALUE}} R2_VALUE={{R2_VALUE}} C3_VALUE={{C3_VALUE}} R_ESR3_VALUE={{R_ESR3_VALUE}} C7_VALUE={{C7_VALUE}} R_ESR7_VALUE={{R_ESR7_VALUE}} C8_VALUE={{C8_VALUE}} R_ESR8_VALUE={{R_ESR8_VALUE}} VAC_INJ={injection}
'''


def _transient_deck(c6_f: float, max_step_s: float, reltol: float, method: str) -> str:
    points = [(0.0, 0.0), (0.010, 0.0)]
    t = 0.010
    for load in LOADS_A:
        points.extend(((t + EDGE_RISE_S, load), (t + PERIOD_S, load),
                       (t + PERIOD_S + EDGE_RISE_S, 0.0),
                       (t + 2 * PERIOD_S, 0.0)))
        t += 2 * PERIOD_S
    pwl = " ".join(f"{time:.12g} {current:.12g}" for time, current in points)
    stop = t + PERIOD_S
    return _common_deck(c6_f, max_step_s, reltol, method, injection=0.0) + f'''V_LOAD load_cmd 0 PWL({pwl})
B_LOAD VCOMP 0 I={{V(load_cmd)}}
.control
set numdgt=15
set wr_vecnames
set wr_singlescale
tran {max_step_s:.12g} {stop:.12g} 0 {max_step_s:.12g}
let p_supply = -v(VIN)*i(V_3V3)
let i_load = v(load_cmd)
wrdata transient.dat v(VCOMP) i_load p_supply v(x_boost.vcomp_drv) v(x_boost.q1_base) v(x_boost.vcomp_fb)
quit
.endc
.end
'''


def _ac_deck(c6_f: float, max_step_s: float, reltol: float, method: str) -> str:
    return _common_deck(c6_f, max_step_s, reltol, method, injection=1.0) + '''
V_LOAD load_cmd 0 DC 0
B_LOAD VCOMP 0 I={V(load_cmd)}
.control
set numdgt=15
set noaskquit
set wr_vecnames
set wr_singlescale
* Establish and export actual zero-load operating-point bias before AC.
op
echo BIAS_0MA
print v(VIN) v(VBIAS) v(VCOMP) v(x_boost.vcomp_drv) v(x_boost.q1_base) v(x_boost.vcomp_fb) v(x_boost.fb_inj)
ac dec 60 1 1MEG
let t_0 = -v(x_boost.vcomp_fb)/v(x_boost.fb_inj)
let real_t_0 = real(t_0)
let imag_t_0 = imag(t_0)
wrdata loop_0ma.dat real_t_0 imag_t_0
* Establish and export actual 25 mA operating-point bias before AC.
alter @v_load[dc] = 25m
op
echo BIAS_25MA
print v(VIN) v(VBIAS) v(VCOMP) v(x_boost.vcomp_drv) v(x_boost.q1_base) v(x_boost.vcomp_fb) v(x_boost.fb_inj)
ac dec 60 1 1MEG
let t_25 = -v(x_boost.vcomp_fb)/v(x_boost.fb_inj)
let real_t_25 = real(t_25)
let imag_t_25 = imag(t_25)
wrdata loop_25ma.dat real_t_25 imag_t_25
quit
.endc
.end
'''


def _execute_case(run_id: str, deck: str, checks: list[dict[str, Any]], outputs: list[str],
                  output_dir: Path, binary: str, timeout_s: float) -> dict[str, Any]:
    """Run generated diagnostics through the shared hashed, strict case runner."""
    deck_root = output_dir / "generated_decks"
    deck_root.mkdir(parents=True, exist_ok=True)
    deck_path = deck_root / f"{run_id}.cir"
    deck_path.write_text(deck, encoding="utf-8")
    case = {"schema_version": 1, "id": run_id, "description": "Generated booster diagnostic; qualification false.",
            "deck": deck_path.name, "qualification": False,
            "requirements": ["DYN-01"] if "loop_" in " ".join(outputs) else [],
            "limitations": ["Isolated booster diagnostic; no circuit edits or qualification claim."],
            "required_outputs": outputs, "checks": checks, "timeout_s": timeout_s}
    return run_case(case, simulation_root=deck_root, output_root=output_dir / "runs",
                    executable=binary, timeout_s=timeout_s)


def _sample(xs: list[float], ys: list[float], target: float) -> float:
    if not xs or target < xs[0] or target > xs[-1]:
        raise ValueError(f"sample time {target:g} outside trace coverage")
    lo, hi = 0, len(xs) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if xs[mid] < target:
            lo = mid + 1
        else:
            hi = mid
    if xs[lo] == target or lo == 0:
        return ys[lo]
    left = lo - 1
    f = (target - xs[left]) / (xs[lo] - xs[left])
    return ys[left] + f * (ys[lo] - ys[left])


def analyze_transient(data: dict[str, list[float]]) -> dict[str, Any]:
    times = data["time"]
    voltage = data["v(vcomp)"]
    loads = data["i_load"]
    power = data["p_supply"]
    if not all(len(data[key]) == len(times) for key in ("v(vcomp)", "i_load", "p_supply")):
        raise ValueError("transient vectors have unequal lengths")
    if not all(math.isfinite(v) for vector in (times, voltage, loads, power) for v in vector):
        raise ValueError("transient contains nonfinite samples")
    edges = []
    t = 0.010
    for load in LOADS_A:
        for direction, edge, level in (("load", t, load), ("release", t + PERIOD_S, 0.0)):
            stop = edge + PERIOD_S
            indexes = [i for i, x in enumerate(times) if edge <= x <= stop]
            if len(indexes) < 2:
                raise ValueError(f"insufficient samples after {direction} edge at {edge:g}s")
            peak = max(abs(voltage[i] - TARGET_V) for i in indexes)
            residual_1ms = abs(_sample(times, voltage, edge + 0.001) - TARGET_V)
            residual_10ms = abs(_sample(times, voltage, edge + PERIOD_S) - TARGET_V)
            power_1ms = _sample(times, power, edge + 0.001)
            power_10ms = _sample(times, power, edge + PERIOD_S)
            edges.append({"load_a": load if direction == "load" else LOADS_A[(len(edges) // 2)],
                          "direction": direction, "edge_time_s": edge,
                          "max_abs_deviation_v_10ms": peak,
                          "residual_abs_v_1ms": residual_1ms,
                          "residual_abs_v_10ms": residual_10ms,
                          "supply_power_1ms_w": power_1ms,
                          "supply_power_10ms_w": power_10ms})
        t += 2 * PERIOD_S
    max_index = max(range(len(power)), key=lambda i: power[i])
    return {"edges": edges, "supply_power_max_w": power[max_index],
            "supply_power_min_w": min(power), "supply_power_at_max_time_s": times[max_index],
            "vcomp_min_v": min(voltage), "vcomp_max_v": max(voltage),
            "sample_count": len(times), "horizon_s": times[-1]}


def _parse_biases(stdout: str) -> dict[str, list[float]]:
    import re
    biases: dict[str, list[float]] = {}
    lines = stdout.splitlines()
    for label in ("BIAS_0MA", "BIAS_25MA"):
        positions = [i for i, line in enumerate(lines) if label in line]
        if not positions:
            raise ValueError(f"missing {label} operating-point marker")
        values = []
        for line in lines[positions[-1] + 1:positions[-1] + 9]:
            values.extend(float(x) for x in re.findall(r"(?<![A-Za-z])[-+]?(?:\d+\.?\d*|\.\d+)(?:[Ee][-+]?\d+)?", line))
            if len(values) >= 7:
                break
        if len(values) < 7:
            raise ValueError(f"could not parse {label} DC bias quantities")
        biases[label.lower()] = values[:7]
    return biases


def analyze_loop(data: dict[str, list[float]], real_name: str, imag_name: str) -> dict[str, float]:
    freq = data["frequency"]
    crossings = _unity_crossings(freq, data[real_name], data[imag_name])
    return {"phase_margin_deg": min(180.0 + phase for _, phase in crossings),
            "crossover_hz": max(frequency for frequency, _ in crossings),
            "unity_crossings": [{"frequency_hz": f, "phase_deg": p} for f, p in crossings]}


def _bias_record(values: list[float]) -> dict[str, float]:
    names = ("supply_v", "vbias_v", "vcomp_v", "vcomp_drv_v", "q1_base_v", "vcomp_fb_v", "fb_inj_v")
    return dict(zip(names, values))


def _bias_valid(bias: dict[str, float]) -> tuple[bool, list[str]]:
    reasons = []
    for name, value in bias.items():
        if not math.isfinite(value):
            reasons.append(f"nonfinite {name}")
    if not 0.0 <= bias["vcomp_v"] <= SUPPLY_V:
        reasons.append("VCOMP is outside physical supply rails")
    if not 0.0 <= bias["vcomp_drv_v"] <= SUPPLY_V:
        reasons.append("OPA2310 output is outside physical supply rails")
    if not 0.0 <= bias["q1_base_v"] <= SUPPLY_V:
        reasons.append("Q1 base is outside physical supply rails")
    if not 0.0 <= bias["vcomp_fb_v"] <= SUPPLY_V or not 0.0 <= bias["fb_inj_v"] <= SUPPLY_V:
        reasons.append("booster feedback nodes are outside physical supply rails")
    if abs(bias["vbias_v"] - VBIAS_V) > 1e-6:
        reasons.append("VBIAS differs from its 0.25 V reference")
    if abs(bias["supply_v"] - SUPPLY_V) > 1e-6:
        reasons.append("booster supply differs from 3.3 V")
    if abs(bias["vcomp_v"] - VBIAS_V) > 0.010:
        reasons.append("VCOMP operating point is not regulated within 10 mV of VBIAS")
    return not reasons, reasons


def _run_ac_bias(name: str, c6: float, setting_name: str, cfg: dict[str, Any],
                 output_dir: Path, binary: str, timeout_s: float,
                 reference: dict[str, Any]) -> dict[str, Any]:
    run_id = f"{name}_ac_{setting_name}"
    deck = _ac_deck(c6, **cfg)
    check_specs = []
    for load, file, real, imag in (("0ma", "loop_0ma.dat", "real_t_0", "imag_t_0"),
                                   ("25ma", "loop_25ma.dat", "real_t_25", "imag_t_25")):
        check_specs.extend((
            {"id": f"phase_margin_{load}", "kind": "phase_margin", "file": file,
             "real_vector": real, "imag_vector": imag, "unit": "deg", "operator": "ge", "limit": 60.0},
            {"id": f"crossover_{load}", "kind": "crossover", "file": file,
             "real_vector": real, "imag_vector": imag, "unit": "Hz", "operator": "le", "limit": 1000.0},
        ))
    run = _execute_case(run_id, deck, check_specs,
                        ["loop_0ma.dat", "loop_25ma.dat"], output_dir, binary, timeout_s)
    work = Path(run["run_dir"])
    try:
        stdout = (work / "stdout.log").read_text(encoding="utf-8")
        stderr = (work / "stderr.log").read_text(encoding="utf-8")
    except OSError:
        stdout, stderr = "", ""
    record: dict[str, Any] = {"id": run_id, "R9_ohm": 100,
                              "R12_ohm": 1000, "C6_f": c6, "method": cfg["method"],
                              "max_timestep_s": cfg["max_step_s"], "reltol": cfg["reltol"],
                              "run_dir": str(work), "status": run["status"],
                              "runner_result": run,
                              "loop_sign_reference": reference}
    try:
        if run["status"] == "INVALID":
            raise ValueError("shared runner rejected AC evidence: " + "; ".join(run.get("reasons", [])))
        biases = {label: _bias_record(values) for label, values in _parse_biases(stdout).items()}
        validities = {label: _bias_valid(bias) for label, bias in biases.items()}
        traces = {}
        for fname in ("loop_0ma.dat", "loop_25ma.dat"):
            trace, _ = _read_wrdata(work / fname)
            traces[fname] = trace
        invalid_biases = [(label, errors) for label, (valid, errors) in validities.items() if not valid]
        if invalid_biases:
            raise ValueError("invalid DC bias: " + "; ".join(f"{label}: {', '.join(errors)}" for label, errors in invalid_biases))
        if set(biases) != {"bias_0ma", "bias_25ma"}:
            raise ValueError("both 0 mA and 25 mA DC bias checks are required")
        record["dc_bias"] = biases
        record["loops"] = {
            "0ma": analyze_loop(traces["loop_0ma.dat"], "real_t_0", "imag_t_0"),
            "25ma": analyze_loop(traces["loop_25ma.dat"], "real_t_25", "imag_t_25"),
        }
        record["checks"] = run.get("metrics", [])
        record["coverage"] = {"assessed": ["phase_margin", "unity_crossover"],
                               "not_assessed": ["gain_margin", "other booster operating points"]}
        if run["status"] == "FAIL":
            record["reasons"] = run.get("reasons", [])
    except Exception as exc:
        record["status"] = "INVALID"
        record["reason"] = f"{type(exc).__name__}: {exc}"
        record["stdout_tail"] = stdout[-3000:]
        record["stderr_tail"] = stderr[-2000:]
    return record


def _convergence_summary(name: str, transient_by_setting: dict[tuple[str, str], dict[str, Any]],
                         ac_by_setting: dict[tuple[str, str], dict[str, Any]]) -> dict[str, Any]:
    transient_comparisons = {}
    base_t = transient_by_setting.get((name, "base_gear"))
    for variant in ("refined_gear", "alternate_trap"):
        alt_t = transient_by_setting.get((name, variant))
        if base_t is None or alt_t is None:
            transient_comparisons[variant] = {"status": "INVALID", "reason": "missing usable transient data"}
            continue
        edge_deltas = []
        for base_edge, alt_edge in zip(base_t["edges"], alt_t["edges"]):
            fields = ("max_abs_deviation_v_10ms", "residual_abs_v_1ms", "residual_abs_v_10ms",
                      "supply_power_1ms_w", "supply_power_10ms_w")
            edge_deltas.append({"direction": base_edge["direction"], "load_a": base_edge["load_a"],
                                "absolute_deltas": {field: abs(base_edge[field] - alt_edge[field])
                                                    for field in fields}})
        transient_comparisons[variant] = {
            "status": "NOT_ASSESSED",
            "reason": "No booster transient acceptance limit is defined; numerical deltas are evidence only.",
            "edge_metric_deltas": edge_deltas,
            "supply_power_peak_delta_w": abs(base_t["supply_power_max_w"] - alt_t["supply_power_max_w"]),
        }
    stability_comparisons = {}
    base_ac = ac_by_setting.get((name, "base_gear"))
    for variant in ("refined_gear", "alternate_trap"):
        alt_ac = ac_by_setting.get((name, variant))
        if base_ac is None or alt_ac is None or not alt_ac.get("loops"):
            stability_comparisons[variant] = {"status": "INVALID", "reason": "missing usable AC metrics"}
            continue
        metrics = []
        for load in ("0ma", "25ma"):
            base_loop, alt_loop = base_ac["loops"][load], alt_ac["loops"][load]
            pm_delta = abs(base_loop["phase_margin_deg"] - alt_loop["phase_margin_deg"])
            fc_delta = abs(base_loop["crossover_hz"] - alt_loop["crossover_hz"])
            metrics.append({"load": load, "phase_margin_delta_deg": pm_delta,
                            "phase_margin_delta_limit_deg": 3.0,
                            "crossover_delta_hz": fc_delta, "crossover_delta_limit_hz": 50.0,
                            "base_classification": base_ac["status"], "variant_classification": alt_ac["status"]})
        numeric_pass = all(item["phase_margin_delta_deg"] < 3.0 and item["crossover_delta_hz"] < 50.0
                           for item in metrics)
        classification_pass = all(
            ((base_ac["loops"][load]["phase_margin_deg"] >= 60.0)
             == (alt_ac["loops"][load]["phase_margin_deg"] >= 60.0))
            and ((base_ac["loops"][load]["crossover_hz"] <= 1000.0)
                 == (alt_ac["loops"][load]["crossover_hz"] <= 1000.0))
            for load in ("0ma", "25ma"))
        stability_comparisons[variant] = {"status": "PASS" if numeric_pass and classification_pass else "FAIL",
                                          "sim06_metric_change_checks": metrics,
                                          "classification_unchanged": classification_pass}
    statuses = [row["status"] for row in stability_comparisons.values()]
    return {"transient": transient_comparisons, "stability": stability_comparisons,
            "stability_sim06_status": "INVALID" if "INVALID" in statuses else ("FAIL" if "FAIL" in statuses else "PASS")}


def run_matrix(output_dir: Path, *, timeout_s: float = 60.0, ngspice: str = "ngspice") -> dict[str, Any]:
    binary = shutil.which(ngspice) or ngspice
    if not Path(binary).is_file():
        raise FileNotFoundError(f"ngspice not found: {ngspice}")
    before_hashes = {str(path.relative_to(ROOT)): _sha256(path) for path in SOURCE_FILES}
    output_dir = output_dir.resolve()
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"diagnostic output directory must be new or empty: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    snapshot_dir = output_dir / "source_snapshot"
    for path in SOURCE_FILES:
        target = snapshot_dir / path.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())
    reference = validate_loop_measurement_convention()
    settings = {
        "base_gear": {"method": "gear", "max_step_s": 10e-6, "reltol": 1e-3},
        "refined_gear": {"method": "gear", "max_step_s": 5e-6, "reltol": 1e-4},
        "alternate_trap": {"method": "trap", "max_step_s": 10e-6, "reltol": 1e-3},
    }
    records = []
    transient_by_setting: dict[tuple[str, str], dict[str, Any]] = {}
    ac_by_setting: dict[tuple[str, str], dict[str, Any]] = {}
    for name, c6 in (("baseline_1n", 1e-9), ("candidate_100p", 100e-12)):
        for setting_name, cfg in settings.items():
            run_id = f"{name}_{setting_name}"
            deck = _transient_deck(c6, **cfg)
            checks = [
                {"id": "vcomp_min_rail", "kind": "minimum", "file": "transient.dat",
                 "vector": "v(VCOMP)", "start": 0.0, "end": 0.08,
                 "unit": "V", "operator": "ge", "limit": 0.0},
                {"id": "vcomp_max_rail", "kind": "maximum", "file": "transient.dat",
                 "vector": "v(VCOMP)", "start": 0.0, "end": 0.08,
                 "unit": "V", "operator": "le", "limit": SUPPLY_V},
            ]
            run = _execute_case(run_id, deck, checks, ["transient.dat"], output_dir, binary, timeout_s)
            work = Path(run["run_dir"])
            record: dict[str, Any] = {"id": run_id, "R9_ohm": 100, "R12_ohm": 1000,
                                      "C6_f": c6, "method": cfg["method"],
                                      "max_timestep_s": cfg["max_step_s"], "reltol": cfg["reltol"],
                                      "run_dir": str(work), "runner_result": run,
                                      "status": "NOT_ASSESSED" if run["status"] == "PASS" else run["status"]}
            try:
                if run["status"] == "INVALID":
                    raise ValueError("shared runner rejected transient evidence: " + "; ".join(run.get("reasons", [])))
                if run["status"] == "FAIL":
                    record["reasons"] = run.get("reasons", [])
                else:
                    data, _ = _read_wrdata(work / "transient.dat")
                    data = {key.lower(): value for key, value in data.items()}
                    record["transient"] = analyze_transient(data)
                    transient_by_setting[(name, setting_name)] = record["transient"]
            except Exception as exc:
                record["status"] = "INVALID"
                record["reason"] = f"{type(exc).__name__}: {exc}"
            records.append(record)
            ac_record = _run_ac_bias(name, c6, setting_name, cfg, output_dir, binary, timeout_s, reference)
            if ac_record.get("loops"):
                ac_by_setting[(name, setting_name)] = ac_record
            records.append(ac_record)
    after_hashes = {str(path.relative_to(ROOT)): _sha256(path) for path in SOURCE_FILES}
    snapshot_hashes = {str(path.relative_to(ROOT)): _sha256(snapshot_dir / path.relative_to(ROOT))
                       for path in SOURCE_FILES}
    if before_hashes != after_hashes or before_hashes != snapshot_hashes:
        raise RuntimeError("vendor or source circuit hash changed during booster diagnosis")
    convergence = {name: _convergence_summary(name, transient_by_setting, ac_by_setting)
                   for name in ("baseline_1n", "candidate_100p")}
    all_statuses = [record["status"] for record in records]
    if "INVALID" in all_statuses or any(item["stability_sim06_status"] == "INVALID" for item in convergence.values()):
        overall_status = "INVALID"
    elif "FAIL" in all_statuses or any(item["stability_sim06_status"] == "FAIL" for item in convergence.values()):
        overall_status = "FAIL"
    else:
        overall_status = "NOT_ASSESSED"
    result = {"schema_version": 1, "qualification": False, "status": overall_status,
              "limitations": ["Isolated booster only; not integrated two-channel evidence.",
                              "Gain margin is not assessed by the existing measurement evaluator; DYN-01 coverage here is phase margin and crossover.",
                              "The 100 pF C6 value is a candidate pending remaining operating-point and corner checks.",
                              "Power is instantaneous ideal-source input power and excludes thermal/layout effects."],
              "simulator": binary,
              "simulator_version": next((record.get("runner_result", {}).get("version")
                                          for record in records if record.get("runner_result", {}).get("version")), None),
              "compatibility": "ngbehavior=psa", "source_hashes_before": before_hashes,
              "source_hashes_after": after_hashes, "source_snapshot_hashes": snapshot_hashes,
              "loop_sign_validation": reference, "sim06_comparison": convergence,
              "records": records}
    (output_dir / "results.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path(tempfile.gettempdir()) / "pvbooster-diagnostic")
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--ngspice", default="ngspice")
    args = parser.parse_args()
    result = run_matrix(args.out, timeout_s=args.timeout, ngspice=args.ngspice)
    print(json.dumps({"results": str(args.out / "results.json"), "status": result["status"],
                      "records": [{"id": r["id"], "status": r["status"], "reason": r.get("reason"),
                                  "transient_peak_power_w": r.get("transient", {}).get("supply_power_max_w"),
                                  "loops": r.get("loops")}
                                 for r in result["records"]]}, indent=2))
    return 0 if result["status"] == "NOT_ASSESSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
