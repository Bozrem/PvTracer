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
    if times:
        tol = max(1e-12, abs(at) * 1e-9)
        if at < times[0] and (times[0] - at) <= tol:
            at = times[0]
        elif at > times[-1] and (at - times[-1]) <= tol:
            at = times[-1]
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


def _linear_extrapolate_zero(points: list[tuple[float, float]], label: str) -> dict[str, float]:
    """Fit points (x, y) with OLS and extrapolate linearly to x = 0."""
    n = len(points)
    if n < 2:
        raise MeasurementError(f"{label} requires at least 2 points for linear extrapolation; found {n}")
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    if not all(math.isfinite(x) and math.isfinite(y) for x, y in points):
        raise MeasurementError(f"{label} contains nonfinite points")
    x_bar = sum(xs) / n
    y_bar = sum(ys) / n
    s_xx = sum((x - x_bar) ** 2 for x in xs)
    s_xy = sum((x - x_bar) * (y - y_bar) for x, y in points)
    if s_xx <= 1e-24:
        raise MeasurementError(f"{label} points have identical or degenerate voltages (s_xx={s_xx:g})")
    slope = s_xy / s_xx
    intercept = y_bar - slope * x_bar
    residuals = [y - (slope * x + intercept) for x, y in points]
    ss_res = sum(r ** 2 for r in residuals)
    rmse = math.sqrt(ss_res / n)
    max_res = max(abs(r) for r in residuals)
    if n > 2:
        s_sq = ss_res / (n - 2)
        var_intercept = s_sq * (1.0 / n + (x_bar ** 2) / s_xx)
        se = math.sqrt(max(0.0, var_intercept))
    else:
        se = 0.0
    min_x = min(abs(x) for x in xs)
    return {
        "intercept": intercept,
        "slope": slope,
        "rmse": rmse,
        "max_residual": max_res,
        "uncertainty_se": se,
        "min_x": min_x,
    }


def _check_monotonic_iv_segment(samples: list[dict[str, Any]], label: str) -> None:
    """Validate that the fit segment has strictly monotonic voltages and monotonic IV."""
    n = len(samples)
    if n < 2:
        return

    # In schedule order, voltages must be strictly monotonic (either increasing or decreasing)
    v_rep = [s["reported_voltage_v"] for s in samples]
    diffs_rep = [b - a for a, b in zip(v_rep, v_rep[1:])]
    rep_increasing = all(d > 1e-12 for d in diffs_rep)
    rep_decreasing = all(d < -1e-12 for d in diffs_rep)
    if not (rep_increasing or rep_decreasing):
        raise MeasurementError(f"{label} reported voltage schedule segment is non-monotonic")

    v_tru = [s["truth_voltage_v"] for s in samples]
    diffs_tru = [b - a for a, b in zip(v_tru, v_tru[1:])]
    tru_increasing = all(d > 1e-12 for d in diffs_tru)
    tru_decreasing = all(d < -1e-12 for d in diffs_tru)
    if not (tru_increasing or tru_decreasing):
        raise MeasurementError(f"{label} truth voltage schedule segment is non-monotonic")

    # Physics of IV: as voltage increases, current must be monotonically non-increasing (dI/dV <= 0)
    sorted_rep = sorted(samples, key=lambda s: s["reported_voltage_v"])
    for s0, s1 in zip(sorted_rep, sorted_rep[1:]):
        if s1["reported_voltage_v"] - s0["reported_voltage_v"] <= 1e-12:
            raise MeasurementError(f"{label} contains non-distinct reported voltages")
        if s1["reported_current_a"] > s0["reported_current_a"] + 1e-12:
            raise MeasurementError(f"{label} reported current increases with voltage (non-monotonic IV)")

    sorted_tru = sorted(samples, key=lambda s: s["truth_voltage_v"])
    for s0, s1 in zip(sorted_tru, sorted_tru[1:]):
        if s1["truth_voltage_v"] - s0["truth_voltage_v"] <= 1e-12:
            raise MeasurementError(f"{label} contains non-distinct truth voltages")
        if s1["truth_current_a"] > s0["truth_current_a"] + 1e-12:
            raise MeasurementError(f"{label} truth current increases with voltage (non-monotonic IV)")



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


def _late_window_settled_value(times: list[float], values: list[float],
                               start: float, end: float, late_span: float) -> float:
    """Compute the time-weighted average over the late window [max(start, end - late_span), end]."""
    late_start = max(start, end - late_span)
    if late_start >= end:
        return _interpolate_safe(times, values, end, "late window value")
    obs = [(late_start, _interpolate_safe(times, values, late_start, "late window start"))]
    obs.extend((t, y) for t, y in zip(times, values) if late_start < t < end)
    obs.append((end, _interpolate_safe(times, values, end, "late window end")))
    area = sum((y0 + y1) * 0.5 * (t1 - t0) for (t0, y0), (t1, y1) in zip(obs, obs[1:]))
    dt = end - late_start
    if dt <= 0:
        return _interpolate_safe(times, values, end, "late window value")
    val = area / dt
    if not math.isfinite(val):
        raise MeasurementError("computed late-window settled value is nonfinite")
    return val


def _signal_settling(times: list[float], series: list[float], target: float, band: float,
                     start: float, end: float, limit: float, label: str) -> tuple[float, bool, str | None, bool]:
    """Evaluate settling for one series against target within band.

    Returns (settling_time_s, passed_limit, failure_reason, settled_by_end).
    """
    if band < 0 or limit < 0:
        raise MeasurementError("settling band and limit must be nonnegative")
    if end <= start or end - start <= limit:
        raise MeasurementError("settling observation horizon must extend beyond the settling limit")
    observations = [(start, _interpolate_safe(times, series, start, f"{label} start"))]
    observations.extend((t, y) for t, y in zip(times, series) if start < t < end)
    observations.append((end, _interpolate_safe(times, series, end, f"{label} end")))
    in_band = [abs(y - target) <= band for _, y in observations]
    suffix = next((j for j in range(len(in_band) - 1) if all(in_band[j:])), None)
    if suffix is None:
        value = end - start
        margin = limit - value
        reason = f"{label}: did not remain in band [{target - band:g}, {target + band:g}] through observation horizon"
        settled = False
        passed = False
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
        settled = True
        passed = margin >= 0
        reason = None if passed else f"{label}: settling time {value:g}s exceeds {limit:g}s"
    if not math.isfinite(value) or not math.isfinite(margin):
        raise MeasurementError("computed settling result is nonfinite")
    return value, passed, reason, settled


def _settling(times: list[float], voltage: list[float], target: float, band: float,
              start: float, end: float, limit: float, point_index: int) -> tuple[dict[str, Any], str | None]:
    value, passed, reason, settled = _signal_settling(
        times, voltage, target, band, start, end, limit, f"settling_{point_index}"
    )
    margin = limit - value
    return _metric("settling_s", value, "s", limit, margin, "PASS" if passed else "FAIL",
                   point_index=point_index, settled=settled), reason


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

        # Optional Isc: independently find zero terminal voltage and zero reported voltage,
        # or linearly extrapolate the lowest points to V = 0 when extrapolation is configured.
        if "isc_a" in limits:
            is_extrap = bool(limits.get("isc_extrapolation", experiment.get("isc_extrapolation", False))) or (
                "isc_fit_points_k" in limits or "isc_fit_points_k" in experiment or
                "isc_fit_voltage_max_v" in limits or "isc_fit_voltage_max_v" in experiment or
                limits.get("isc_mode") == "extrapolation" or experiment.get("isc_mode") == "extrapolation"
            )
            if limits.get("isc_extrapolation") is False or experiment.get("isc_extrapolation") is False:
                is_extrap = False

            try:
                if _finite(experiment["source"]["capacitance_f"], "capacitance_f") != 0:
                    raise MeasurementError("isc_a acceptance requires zero cell capacitance")

                if is_extrap:
                    if len(samples) < 2:
                        raise MeasurementError(f"isc extrapolation requires at least 2 trace samples, found {len(samples)}")

                    v_max_bound = limits.get("isc_fit_voltage_max_v", experiment.get("isc_fit_voltage_max_v"))
                    k_bound = limits.get("isc_fit_points_k", experiment.get("isc_fit_points_k"))

                    if v_max_bound is not None:
                        v_max_thresh = _finite(v_max_bound, "isc_fit_voltage_max_v")
                        fit_samples = [s for s in samples if s["reported_voltage_v"] <= v_max_thresh + 1e-12]
                        if k_bound is not None:
                            k_val = int(_finite(k_bound, "isc_fit_points_k"))
                            if k_val < 2:
                                raise MeasurementError(f"isc_fit_points_k must be an integer >= 2, got {k_val}")
                            fit_samples = fit_samples[-k_val:]
                    elif k_bound is not None:
                        k_val = int(_finite(k_bound, "isc_fit_points_k"))
                        if k_val < 2:
                            raise MeasurementError(f"isc_fit_points_k must be an integer >= 2, got {k_val}")
                        if len(samples) < k_val:
                            raise MeasurementError(f"isc extrapolation requested {k_val} points, but trace only has {len(samples)}")
                        fit_samples = samples[-k_val:]
                    else:
                        k_val = 3
                        if len(samples) < k_val:
                            raise MeasurementError(f"isc extrapolation default requires 3 points, but trace only has {len(samples)}")
                        fit_samples = samples[-k_val:]

                    if len(fit_samples) < 2:
                        raise MeasurementError(f"isc extrapolation requires at least 2 points, found {len(fit_samples)}")

                    _check_monotonic_iv_segment(fit_samples, "isc extrapolation")

                    rep_points = [(s["reported_voltage_v"], s["reported_current_a"]) for s in fit_samples]
                    tru_points = [(s["truth_voltage_v"], s["truth_current_a"]) for s in fit_samples]

                    rep_fit = _linear_extrapolate_zero(rep_points, "reported isc fit")
                    tru_fit = _linear_extrapolate_zero(tru_points, "truth isc fit")

                    max_dist = limits.get("isc_extrapolation_distance_max_v",
                                          experiment.get("isc_extrapolation_distance_max_v",
                                          limits.get("isc_max_extrapolation_distance_v",
                                          experiment.get("isc_max_extrapolation_distance_v"))))
                    if max_dist is not None:
                        max_dist_val = _finite(max_dist, "isc_extrapolation_distance_max_v")
                        if rep_fit["min_x"] > max_dist_val + 1e-12:
                            raise MeasurementError(f"isc extrapolation distance {rep_fit['min_x']:g} V exceeds declared maximum {max_dist_val:g} V")

                    measured_isc = rep_fit["intercept"]
                    true_isc = tru_fit["intercept"]
                    oracle = _finite(experiment["source"]["isc_a"], "source isc_a")

                    candidates = [(measured_isc - true_isc, true_isc, -1, -1),
                                  (measured_isc - oracle, oracle, -1, -1)]
                    result = _observed_error_metric("isc_a", candidates, limits["isc_a"], "A")
                    result["measured_isc_a"], result["truth_isc_a"], result["analytic_isc_a"] = measured_isc, true_isc, oracle
                    result["extrapolation_distance_v"] = rep_fit["min_x"]
                    result["fit_rmse_a"] = rep_fit["rmse"]
                    result["fit_max_residual_a"] = rep_fit["max_residual"]
                    result["uncertainty_se_a"] = rep_fit["uncertainty_se"]
                    result["fit_slope_a_per_v"] = rep_fit["slope"]
                    result["fit_intercept_a"] = rep_fit["intercept"]
                    result["truth_fit_rmse_a"] = tru_fit["rmse"]
                    result["truth_fit_max_residual_a"] = tru_fit["max_residual"]
                    result["truth_uncertainty_se_a"] = tru_fit["uncertainty_se"]
                    result["truth_fit_slope_a_per_v"] = tru_fit["slope"]
                    result["truth_extrapolation_distance_v"] = tru_fit["min_x"]
                    result["fit_point_count"] = len(fit_samples)
                    result["fit_point_indices"] = [s["point_index"] for s in fit_samples]

                    # Companion check: actual terminal voltage at final scheduled point
                    v_min = 0.0
                    v_max = 0.003
                    if "isc_final_voltage_v" in limits and isinstance(limits["isc_final_voltage_v"], dict):
                        v_min = limits["isc_final_voltage_v"].get("min", v_min)
                        v_max = limits["isc_final_voltage_v"].get("max", v_max)
                    if "isc_final_voltage_min_v" in limits:
                        v_min = limits["isc_final_voltage_min_v"]
                    elif "isc_final_voltage_min_v" in experiment:
                        v_min = experiment["isc_final_voltage_min_v"]
                    if "isc_final_voltage_max_v" in limits:
                        v_max = limits["isc_final_voltage_max_v"]
                    elif "isc_final_voltage_max_v" in experiment:
                        v_max = experiment["isc_final_voltage_max_v"]

                    v_min = _finite(v_min, "isc_final_voltage_min_v")
                    v_max = _finite(v_max, "isc_final_voltage_max_v")

                    v_final = samples[-1]["truth_voltage_v"]
                    result["final_terminal_voltage_v"] = v_final

                    if v_final < v_min:
                        companion_margin = v_final - v_min
                        companion_passed = False
                    elif v_final > v_max:
                        companion_margin = v_max - v_final
                        companion_passed = False
                    else:
                        companion_margin = min(v_final - v_min, v_max - v_final)
                        companion_passed = True

                    companion_metric = _metric(
                        "isc_final_voltage_v", v_final, "V",
                        {"min": v_min, "max": v_max}, companion_margin,
                        "PASS" if companion_passed else "FAIL",
                        point_index=samples[-1]["point_index"]
                    )
                    metrics.append(companion_metric)
                    coverage["assessed"].append("isc_final_voltage_v")

                    if not companion_passed:
                        reasons.append(f"isc_final_voltage_v: final point terminal voltage {v_final:g} V outside [{v_min:g}, {v_max:g}] V")
                        if result["status"] == "PASS":
                            result["status"] = "FAIL"
                            if result["margin"] is not None and result["margin"] >= 0:
                                result["margin"] = -abs(companion_margin) if companion_margin != 0 else -1e-6
                        reasons.append(f"isc_a: companion check failed: final point terminal voltage {v_final:g} V outside [{v_min:g}, {v_max:g}] V")

                    metrics.append(result)
                    coverage["assessed"].append("isc_a")
                    if result["status"] == "FAIL" and companion_passed:
                        reasons.append(f"isc_a: endpoint error {result['value']:g} A exceeds its allowance")

                else:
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
                if is_extrap and not any(m["id"] == "isc_final_voltage_v" for m in metrics):
                    metrics.append(_metric("isc_final_voltage_v", None, "V", {"min": 0.0, "max": 0.003}, None, "INVALID"))
                    coverage["assessed"].append("isc_final_voltage_v")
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

        if "settling_band_v" in limits or "settling_limit_s" in limits or "dyn02_settling_limit_s" in limits:
            try:
                settling_limit = _finite(limits.get("settling_limit_s", limits.get("dyn02_settling_limit_s", 0.001)), "settling_limit_s")
                if settling_limit <= 0:
                    raise MeasurementError("settling_limit_s must be positive")
                voltage_band = _finite(limits.get("settling_band_v", 0.0005), "settling_band_v")

                current_band: float | None = None
                if "settling_current_band_a" in limits:
                    if limits["settling_current_band_a"] is not None:
                        current_band = _finite(limits["settling_current_band_a"], "settling_current_band_a")
                elif "current_full_scale_a" in limits:
                    current_band = _finite(limits["current_full_scale_a"], "current_full_scale_a") * 0.0005
                elif "current_full_scale_a" in experiment:
                    current_band = _finite(experiment["current_full_scale_a"], "current_full_scale_a") * 0.0005
                else:
                    adapter_name = str(experiment.get("adapter", ""))
                    if "perovskite" in adapter_name:
                        current_band = 0.0035 * 0.0005
                    elif "tandem" in adapter_name:
                        current_band = 0.020 * 0.0005
                    elif "current_readout_a" in limits and isinstance(limits["current_readout_a"], dict) and "absolute" in limits["current_readout_a"]:
                        abs_i = _finite(limits["current_readout_a"]["absolute"], "current_readout_a absolute")
                        current_band = abs_i / 3.0 if abs_i > 0 else 1.75e-6
                    elif "source" in experiment and isinstance(experiment["source"], dict) and "isc_a" in experiment["source"]:
                        isc = _finite(experiment["source"]["isc_a"], "source isc_a")
                        current_band = isc * 0.0005 if isc > 0 else 1.75e-6
                    else:
                        current_band = 1.75e-6

                declared_late_span = _finite(limits["late_window_s"], "late_window_s") if "late_window_s" in limits else None
                point_results = []
                for point in points:
                    start = _finite(point["step_at_s"], "step_at_s")
                    end = _finite(point["observation_end_s"], "observation_end_s")
                    horizon = end - start
                    late_span = declared_late_span if declared_late_span is not None else max(1e-9, horizon * 0.1)

                    if limits.get("settling_target") == "command":
                        v_target = _finite(point["command_v"], "command_v")
                        i_target = None
                    else:
                        v_target = _late_window_settled_value(times, columns["truth_v"], start, end, late_span)
                        if current_band is not None:
                            i_target = _late_window_settled_value(times, columns["reported_i"], start, end, late_span)
                        else:
                            i_target = None

                    v_time, v_pass, v_reason, v_settled = _signal_settling(
                        times, columns["truth_v"], v_target, voltage_band,
                        start, end, settling_limit, f"settling_{point['index']}_terminal_v"
                    )

                    if current_band is not None and i_target is not None:
                        i_time, i_pass, i_reason, i_settled = _signal_settling(
                            times, columns["reported_i"], i_target, current_band,
                            start, end, settling_limit, f"settling_{point['index']}_reported_i"
                        )
                        point_value = max(v_time, i_time)
                        point_pass = v_pass and i_pass
                        point_settled = v_settled and i_settled
                        point_reason = (v_reason if not v_pass else i_reason) if not point_pass else None
                    else:
                        i_time = 0.0
                        i_pass = True
                        i_reason = None
                        i_settled = True
                        point_value = v_time
                        point_pass = v_pass
                        point_settled = v_settled
                        point_reason = v_reason

                    point_results.append({
                        "id": "settling_s",
                        "point_index": point["index"],
                        "value": point_value,
                        "unit": "s",
                        "limit": settling_limit,
                        "margin": settling_limit - point_value,
                        "status": "PASS" if point_pass else "FAIL",
                        "settled": point_settled,
                        "voltage_settling_s": v_time,
                        "voltage_settled": v_settled,
                        "voltage_settled_value_v": v_target,
                        "voltage_band_v": voltage_band,
                        "current_settling_s": i_time,
                        "current_settled": i_settled,
                        "current_settled_value_a": i_target,
                        "current_band_a": current_band,
                    })
                    if point_reason:
                        reasons.append(point_reason)

                worst = max(point_results, key=lambda row: row["value"])
                worst_value = worst["value"]
                worst_margin = settling_limit - worst_value
                settled_all = all(row["settled"] for row in point_results)
                passed_all = all(row["status"] == "PASS" for row in point_results)

                metrics.append(_metric("settling_s", worst_value, "s", settling_limit,
                                       worst_margin, "PASS" if passed_all and worst_margin >= 0 else "FAIL",
                                       point_index=worst["point_index"],
                                       settled=settled_all,
                                       voltage_settling_s=worst["voltage_settling_s"],
                                       current_settling_s=worst["current_settling_s"],
                                       voltage_settled_value_v=worst["voltage_settled_value_v"],
                                       current_settled_value_a=worst["current_settled_value_a"],
                                       voltage_band_v=voltage_band,
                                       current_band_a=current_band,
                                       requirement="DYN-02",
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

