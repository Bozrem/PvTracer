"""Fail-closed evaluation of a generalized screening transient.

The evaluator consumes the canonical harness columns in memory.  It keeps
paired acquisitions intact, then uses their means for the declared accuracy
requirements.  Optional raw limits can independently reject acquisition
errors that cancel in an averaged point.
"""

from __future__ import annotations

import math
from typing import Any

from ..measurements import MeasurementError, _interpolate


_REQUIRED_COLUMNS = ("time", "command_v", "truth_v", "truth_i", "reported_v", "reported_i")
_ERROR_METRICS = {
    "voltage_readout_v": ("reported_v", "truth_v", "V"),
    "current_readout_a": ("reported_i", "truth_i", "A"),
    "command_v": ("command_v", "truth_v", "V"),
    "raw_voltage_readout_v": ("reported_v", "truth_v", "V"),
    "raw_current_readout_a": ("reported_i", "truth_i", "A"),
}


def _finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MeasurementError(f"{label} must be numeric")
    value = float(value)
    if not math.isfinite(value):
        raise MeasurementError(f"{label} must be finite")
    return value


def _finite_series(data: dict[str, list[float]], name: str) -> list[float]:
    if name not in data:
        raise MeasurementError(f"required vector {name!r} is absent")
    values = data[name]
    if not isinstance(values, (list, tuple)):
        raise MeasurementError(f"vector {name!r} must be a list")
    return [_finite(v, f"{name}[{i}]") for i, v in enumerate(values)]


def _margin(value: float, reference: float, bound: dict[str, Any]) -> tuple[float, float]:
    if not isinstance(bound, dict) or set(bound) != {"absolute", "relative"}:
        raise MeasurementError("error limit must contain exactly absolute and relative")
    absolute = _finite(bound["absolute"], "absolute limit")
    relative = _finite(bound["relative"], "relative limit")
    if absolute < 0 or relative < 0:
        raise MeasurementError("error limits must be nonnegative")
    allowance = absolute + relative * abs(reference)
    margin = allowance - abs(value)
    if not math.isfinite(allowance) or not math.isfinite(margin):
        raise MeasurementError("computed limit or margin is nonfinite")
    return allowance, margin


def _metric(record_id: str, value: float | None, unit: str, limit: Any,
            margin: float | None, status: str, **extra: Any) -> dict[str, Any]:
    return {"id": record_id, "value": value, "unit": unit, "limit": limit,
            "margin": margin, "status": status, **extra}


def _interpolate_safe(times: list[float], values: list[float], at: float, label: str) -> float:
    return _finite(_interpolate(times, values, at, label), f"interpolated {label}")


def _unique_zero_value(xs: list[float], ys: list[float], label: str) -> float:
    """Find y at x=0 only from an exact zero or a unique strict bracket."""
    exact = [i for i, x in enumerate(xs) if x == 0.0]
    brackets = [i for i, (a, b) in enumerate(zip(xs, xs[1:])) if (a < 0 < b) or (b < 0 < a)]
    # A zero endpoint is the same crossing as its adjacent span; deduplicate it.
    candidates: list[float] = [ys[i] for i in exact]
    for i in brackets:
        scale = max(abs(xs[i]), abs(xs[i + 1]))
        left, right = xs[i] / scale, xs[i + 1] / scale
        fraction = -left / (right - left)
        candidates.append(ys[i] + fraction * (ys[i + 1] - ys[i]))
    if len(candidates) != 1:
        raise MeasurementError(f"{label} requires one exact zero or strict adjacent bracket; found {len(candidates)}")
    return _finite(candidates[0], f"{label} endpoint")


def _observed_error_metric(metric_id: str, readings: list[tuple[float, float, int, int]],
                           bound: dict[str, Any], unit: str) -> dict[str, Any]:
    """Build metric from (signed error, reference, point index, acquisition index)."""
    evaluated = []
    for error, reference, point_index, acquisition_index in readings:
        allowance, margin = _margin(error, reference, bound)
        evaluated.append((error, allowance, margin, point_index, acquisition_index))
    if not evaluated:
        raise MeasurementError(f"{metric_id} has no samples")
    worst = min(evaluated, key=lambda row: row[2])
    maximum_absolute = max(abs(row[0]) for row in evaluated)
    return _metric(metric_id, abs(worst[0]), unit, worst[1], worst[2],
                   "PASS" if worst[2] >= 0 else "FAIL",
                   maximum_absolute_error=maximum_absolute,
                   worst_error={"signed": worst[0], "point_index": worst[3],
                                "acquisition_index": worst[4] if worst[4] >= 0 else None})


def _settling(times: list[float], voltage: list[float], target: float, band: float,
              start: float, end: float, limit: float, point_index: int) -> tuple[dict[str, Any], str | None]:
    if band < 0 or limit < 0:
        raise MeasurementError("settling band and limit must be nonnegative")
    if end <= start or end - start <= limit:
        raise MeasurementError("settling observation horizon must extend beyond the settling limit")
    # Include interpolated boundaries so timing does not depend on an exact solver row.
    observations = [(start, _interpolate_safe(times, voltage, start, "settling start"))]
    observations.extend((t, y) for t, y in zip(times, voltage) if start < t < end)
    observations.append((end, _interpolate_safe(times, voltage, end, "settling end")))
    in_band = [abs(y - target) <= band for _, y in observations]
    # A single point at the final boundary cannot establish sustained settling.
    suffix = next((j for j in range(len(in_band) - 1) if all(in_band[j:])), None)
    if suffix is None:
        value = end - start
        margin = limit - value
        status = "FAIL"
        reason = f"settling_{point_index}: terminal did not remain in band through the observation horizon"
    else:
        if suffix == 0:
            settled_at = start
        else:
            t0, y0 = observations[suffix - 1]
            t1, y1 = observations[suffix]
            boundary = target + band if y0 > target + band else target - band
            settled_at = t1 if y1 == y0 else t0 + (boundary - y0) * (t1 - t0) / (y1 - y0)
        value = max(0.0, settled_at - start)
        margin = limit - value
        status = "PASS" if margin >= 0 else "FAIL"
        reason = None if status == "PASS" else f"settling_{point_index}: settling time {value:g}s exceeds {limit:g}s"
    if not math.isfinite(value) or not math.isfinite(margin):
        raise MeasurementError("computed settling result is nonfinite")
    return _metric("settling_s", value, "s", limit, margin, status,
                   point_index=point_index,
                   settled=(reason is None)), reason


def evaluate_trace(experiment: dict[str, Any], condition: dict[str, Any], schedule: dict[str, Any],
                   data: dict[str, list[float]]) -> dict[str, Any]:
    """Evaluate canonical in-memory trace columns against an experiment.

    Required columns are ``time``, ``command_v``, ``truth_v``, ``truth_i``,
    ``reported_v`` and ``reported_i``.  Status precedence is INVALID, then
    FAIL, then PASS; every independently calculable check is retained.
    """
    metrics: list[dict[str, Any]] = []
    samples: list[dict[str, Any]] = []
    reasons: list[str] = []
    coverage: dict[str, Any] = {"assessed": [], "not_assessed": [], "limitations": []}
    invalid = False
    limits = experiment.get("limits", {}) if isinstance(experiment, dict) else {}
    try:
        if not isinstance(data, dict):
            raise MeasurementError("trace data must be a mapping")
        if any(not isinstance(name, str) for name in data):
            raise MeasurementError("trace column names must be strings")
        columns = {name: _finite_series(data, name) for name in data}
        for name in _REQUIRED_COLUMNS:
            if name not in columns:
                raise MeasurementError(f"required vector {name!r} is absent")
        lengths = {len(values) for values in columns.values()}
        if len(lengths) != 1 or not lengths or next(iter(lengths)) < 2:
            raise MeasurementError("required trace columns must have equal length and at least two rows")
        times = columns["time"]
        if any(b <= a for a, b in zip(times, times[1:])):
            raise MeasurementError("time vector must be strictly increasing")
        max_dt = _finite(condition["max_timestep_s"], "max_timestep_s")
        if max_dt <= 0:
            raise MeasurementError("max_timestep_s must be positive")
        tolerance = max(1e-15, max_dt * 1e-9)
        if any((b - a) > max_dt + tolerance for a, b in zip(times, times[1:])):
            raise MeasurementError("trace spacing exceeds declared max_timestep_s")
        stop = _finite(schedule["stop_s"], "schedule stop_s")
        points = schedule["points"]
        if not isinstance(points, list) or not points:
            raise MeasurementError("schedule has no points")
        observation_start = _finite(points[0]["step_at_s"], "first command start")
        if times[0] > observation_start + tolerance or times[-1] < stop - tolerance:
            raise MeasurementError("trace does not cover every scheduled command observation horizon")
        coverage["observed_start_s"] = times[0]
        coverage["required_start_s"] = observation_start
        coverage["precondition_fully_observed"] = times[0] <= tolerance
        coverage["limitations"].append("Terminal extrema cover command observation horizons; startup/preconditioning is not qualified.")

        acquisition_groups: list[dict[str, list[float]]] = []
        for expected_index, point in enumerate(points):
            if not isinstance(point, dict) or point.get("index") != expected_index:
                raise MeasurementError("schedule point indexes must be consecutive from zero")
            command = _finite(point["command_v"], "scheduled command_v")
            step = _finite(point["step_at_s"], "scheduled step_at_s")
            end = _finite(point["observation_end_s"], "scheduled observation_end_s")
            sample_times = point["sample_times_s"]
            if not isinstance(sample_times, list) or not sample_times:
                raise MeasurementError(f"point {expected_index} has no sample times")
            group: dict[str, list[float]] = {k: [] for k in ("reported_v", "truth_v", "reported_i", "truth_i", "command_v")}
            for sample_time in sample_times:
                at = _finite(sample_time, "sample time")
                for name in group:
                    group[name].append(_interpolate_safe(times, columns[name], at, f"{name} at {at:g}"))
            acquisition_groups.append(group)
            n = len(sample_times)
            mean = {name: sum(values) / n for name, values in group.items()}
            if not all(math.isfinite(value) for value in mean.values()):
                raise MeasurementError(f"point {expected_index} averaged value is nonfinite")
            raw_voltage_errors = [_finite(r - t, "raw voltage error") for r, t in zip(group["reported_v"], group["truth_v"])]
            raw_current_errors = [_finite(r - t, "raw current error") for r, t in zip(group["reported_i"], group["truth_i"])]
            sample = {"point_index": expected_index, "scheduled_command_v": command,
                      "step_at_s": step, "sample_times_s": list(sample_times),
                      "reported_voltage_raw_v": group["reported_v"], "truth_voltage_raw_v": group["truth_v"],
                      "reported_current_raw_a": group["reported_i"], "truth_current_raw_a": group["truth_i"],
                      "command_raw_v": group["command_v"],
                      "reported_voltage_v": mean["reported_v"], "truth_voltage_v": mean["truth_v"],
                      "reported_current_a": mean["reported_i"], "truth_current_a": mean["truth_i"],
                      "command_voltage_v": mean["command_v"],
                      "raw_voltage_errors_v": raw_voltage_errors,
                      "raw_current_errors_a": raw_current_errors,
                      "maximum_absolute_raw_voltage_error_v": max(map(abs, raw_voltage_errors)),
                      "maximum_absolute_raw_current_error_a": max(map(abs, raw_current_errors)),
                      "voltage_error_v": mean["reported_v"] - mean["truth_v"],
                      "current_error_a": mean["reported_i"] - mean["truth_i"],
                      "command_error_v": _finite(mean["truth_v"] - command, "command error"),
                      "command_signal_error_v": _finite(mean["command_v"] - command, "command stimulus error")}
            samples.append(sample)

        for metric_id, (reported_key, truth_key, unit) in _ERROR_METRICS.items():
            is_raw = metric_id.startswith("raw_")
            declared = metric_id in limits
            if is_raw and not declared:
                coverage["not_assessed"].append(metric_id)
                continue
            if metric_id not in limits:
                invalid = True
                reasons.append(f"{metric_id}: required limit is absent")
                metrics.append(_metric(metric_id, None, unit, None, None, "INVALID"))
                continue
            bound = limits[metric_id]
            readings = []
            for i, (point, group) in enumerate(zip(points, acquisition_groups)):
                if is_raw:
                    for j, (reported, truth) in enumerate(zip(group[reported_key], group[truth_key])):
                        readings.append((reported - truth, truth, i, j))
                else:
                    readings.append((samples[i]["reported_voltage_v"] - samples[i]["truth_voltage_v"],
                                     samples[i]["truth_voltage_v"], i, -1) if metric_id == "voltage_readout_v" else
                                    (samples[i]["reported_current_a"] - samples[i]["truth_current_a"],
                                     samples[i]["truth_current_a"], i, -1) if metric_id == "current_readout_a" else
                                    (samples[i]["truth_voltage_v"] - point["command_v"],
                                     point["command_v"], i, -1))
            try:
                result = _observed_error_metric(metric_id, readings, bound, unit)
                metrics.append(result)
                coverage["assessed"].append(metric_id)
                if result["status"] == "FAIL":
                    reasons.append(f"{metric_id}: worst signed margin {result['margin']:g} {unit} at point {result['worst_error']['point_index']}")
            except (MeasurementError, KeyError, TypeError, OverflowError) as exc:
                invalid = True
                reasons.append(f"{metric_id}: {exc}")
                metrics.append(_metric(metric_id, None, unit, bound, None, "INVALID"))

        # Optional Isc: independently find zero terminal voltage and zero reported voltage.
        if "isc_a" in limits:
            try:
                if _finite(experiment["source"]["capacitance_f"], "capacitance_f") != 0:
                    raise MeasurementError("isc_a acceptance requires zero cell capacitance")
                measured_isc = _unique_zero_value([s["reported_voltage_v"] for s in samples],
                                                  [s["reported_current_a"] for s in samples], "measured Isc")
                true_isc = _unique_zero_value([s["truth_voltage_v"] for s in samples],
                                              [s["truth_current_a"] for s in samples], "truth Isc")
                oracle = _finite(experiment["source"]["isc_a"], "source isc_a")
                candidates = [(measured_isc - true_isc, true_isc, -1, -1),
                              (measured_isc - oracle, oracle, -1, -1)]
                result = _observed_error_metric("isc_a", candidates, limits["isc_a"], "A")
                result["measured_isc_a"], result["truth_isc_a"], result["analytic_isc_a"] = measured_isc, true_isc, oracle
                metrics.append(result)
                coverage["assessed"].append("isc_a")
                if result["status"] == "FAIL":
                    reasons.append(f"isc_a: endpoint error {result['value']:g} A exceeds its allowance")
            except (MeasurementError, KeyError, TypeError, OverflowError, ZeroDivisionError) as exc:
                invalid = True
                reasons.append(f"isc_a: {exc}")
                metrics.append(_metric("isc_a", None, "A", limits["isc_a"], None, "INVALID"))
        else:
            coverage["not_assessed"].append("isc_a")

        if "sampled_pmax_w" in limits:
            try:
                measured_products = [s["reported_voltage_v"] * s["reported_current_a"] for s in samples]
                truth_products = [s["truth_voltage_v"] * s["truth_current_a"] for s in samples]
                measured_pmax, truth_pmax = max(measured_products), max(truth_products)
                if not all(math.isfinite(x) for x in (*measured_products, *truth_products)):
                    raise MeasurementError("sampled power product is nonfinite")
                result = _observed_error_metric("sampled_pmax_w",
                    [(measured_pmax - truth_pmax, truth_pmax, measured_products.index(measured_pmax), -1)],
                    limits["sampled_pmax_w"], "W")
                result["measured_sampled_pmax_w"], result["truth_sampled_pmax_w"] = measured_pmax, truth_pmax
                result["analytic_continuous_pmax_w"] = _finite(
                    _finite(experiment["source"]["isc_a"], "source isc_a") ** 2
                    * _finite(experiment["source"]["resistance_ohm"], "source resistance_ohm") / 4,
                    "analytic continuous power")
                metrics.append(result)
                coverage["assessed"].append("sampled_pmax_w")
                if result["status"] == "FAIL":
                    reasons.append(f"sampled_pmax_w: sampled product error {result['value']:g} W exceeds its allowance")
            except (MeasurementError, KeyError, TypeError, OverflowError, ZeroDivisionError) as exc:
                invalid = True
                reasons.append(f"sampled_pmax_w: {exc}")
                metrics.append(_metric("sampled_pmax_w", None, "W", limits["sampled_pmax_w"], None, "INVALID"))
        else:
            coverage["not_assessed"].append("sampled_pmax_w")

        for metric_id, vector, unit, mode in (("terminal_min_v", columns["truth_v"], "V", "ge"),
                                               ("terminal_max_v", columns["truth_v"], "V", "le")):
            if metric_id not in limits:
                coverage["not_assessed"].append(metric_id)
                continue
            try:
                threshold = _finite(limits[metric_id], metric_id)
                observed = [_interpolate_safe(times, vector, observation_start, "extrema start")]
                observed.extend(y for t, y in zip(times, vector) if observation_start < t < stop)
                observed.append(_interpolate_safe(times, vector, stop, "extrema end"))
                value = min(observed) if mode == "ge" else max(observed)
                margin = value - threshold if mode == "ge" else threshold - value
                passed = margin >= 0
                metrics.append(_metric(metric_id, value, unit, threshold, margin, "PASS" if passed else "FAIL"))
                coverage["assessed"].append(metric_id)
                if not passed:
                    reasons.append(f"{metric_id}: observed terminal extremum {value:g} V violates bound {threshold:g} V")
            except (MeasurementError, TypeError, OverflowError) as exc:
                invalid = True
                reasons.append(f"{metric_id}: {exc}")
                metrics.append(_metric(metric_id, None, unit, limits[metric_id], None, "INVALID"))

        if "settling_band_v" in limits or "settling_limit_s" in limits:
            try:
                if "settling_band_v" not in limits or "settling_limit_s" not in limits:
                    raise MeasurementError("settling requires both settling_band_v and settling_limit_s")
                band = _finite(limits["settling_band_v"], "settling_band_v")
                settling_limit = _finite(limits["settling_limit_s"], "settling_limit_s")
                point_results = []
                for point in points:
                    result, reason = _settling(times, columns["truth_v"], _finite(point["command_v"], "command_v"),
                                               band, _finite(point["step_at_s"], "step_at_s"),
                                               _finite(point["observation_end_s"], "observation_end_s"),
                                               settling_limit, point["index"])
                    point_results.append(result)
                    if reason:
                        reasons.append(reason)
                worst = max(point_results, key=lambda row: row["value"])
                worst_value = worst["value"]
                worst_margin = settling_limit - worst_value
                settled_all = all(row["settled"] for row in point_results)
                metrics.append(_metric("settling_s", worst_value, "s", settling_limit,
                                       worst_margin, "PASS" if settled_all and worst_margin >= 0 else "FAIL",
                                       point_index=worst["point_index"],
                                       settled=settled_all,
                                       point_results=point_results))
                coverage["assessed"].append("settling_s")
            except (MeasurementError, KeyError, TypeError, OverflowError) as exc:
                invalid = True
                reasons.append(f"settling_s: {exc}")
                metrics.append(_metric("settling_s", None, "s", limits.get("settling_limit_s"), None, "INVALID"))
        else:
            coverage["not_assessed"].append("settling_s")

    except (MeasurementError, KeyError, TypeError, IndexError, OverflowError, ValueError) as exc:
        invalid = True
        reasons.append(f"trace: {exc}")

    if invalid or any(m["status"] == "INVALID" for m in metrics):
        status = "INVALID"
    elif reasons or any(m["status"] == "FAIL" for m in metrics):
        status = "FAIL"
    else:
        status = "PASS"
    return {"status": status, "metrics": metrics, "samples": samples,
            "reasons": reasons, "coverage": coverage}

