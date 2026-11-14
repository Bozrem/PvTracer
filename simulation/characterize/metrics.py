"""Pure, descriptive measurements for SPICE characterization traces."""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Mapping, Sequence


SIGNALS = ("command_v", "terminal_v", "terminal_i", "readout_v", "readout_i", "return_v", "supply_w", "return_supply_w")
ERRORS = ("tracking_error_v", "voltage_error_v", "current_error_a")


def _validated(time: Sequence[float], values: Sequence[float]) -> tuple[list[float], list[float]]:
    t, v = [float(x) for x in time], [float(x) for x in values]
    if len(t) != len(v) or len(t) < 2:
        raise ValueError("time and values must have equal length of at least two")
    if any(not math.isfinite(x) for x in t + v):
        raise ValueError("time and values must be finite")
    if any(b <= a for a, b in zip(t, t[1:])):
        raise ValueError("time must be strictly increasing")
    return t, v


def interpolate(time: Sequence[float], values: Sequence[float], at: float) -> float:
    """Linearly interpolate one value; extrapolation is deliberately rejected."""
    t, v = _validated(time, values)
    at = float(at)
    if not math.isfinite(at) or at < t[0] or at > t[-1]:
        raise ValueError("sample time is outside the available trace")
    return _interp_unchecked(t, v, at)


def _interp_unchecked(time: Sequence[float], values: Sequence[float], at: float) -> float:
    hi = bisect_left(time, at)
    if hi < len(time) and time[hi] == at:
        return values[hi]
    lo = hi - 1
    fraction = (at - time[lo]) / (time[hi] - time[lo])
    return values[lo] + fraction * (values[hi] - values[lo])


def _trace(trace: Mapping) -> tuple[list[float], dict[str, list[float]]]:
    if "time" not in trace:
        raise ValueError("trace is missing time")
    time = [float(x) for x in trace["time"]]
    if len(time) < 2 or any(not math.isfinite(x) for x in time) or any(b <= a for a, b in zip(time, time[1:])):
        raise ValueError("time must contain at least two finite, strictly increasing samples")
    data = {}
    for name in SIGNALS:
        if name in trace:
            data[name] = _validated(time, trace[name])[1]
    return time, data


def _signals_at(time: Sequence[float], data: Mapping[str, Sequence[float]], at: float) -> dict[str, float]:
    if not math.isfinite(float(at)) or at < time[0] or at > time[-1]:
        raise ValueError("sample time is outside the available trace")
    return {name: _interp_unchecked(time, values, at) for name, values in data.items()}


def _errors(signals: Mapping[str, float]) -> dict[str, float]:
    out = {}
    if "terminal_v" in signals and "command_v" in signals:
        out["tracking_error_v"] = signals["terminal_v"] - signals["command_v"]
    if "readout_v" in signals and "terminal_v" in signals:
        out["voltage_error_v"] = signals["readout_v"] - signals["terminal_v"]
    if "readout_i" in signals and "terminal_i" in signals:
        out["current_error_a"] = signals["readout_i"] - signals["terminal_i"]
    return out


def sample_points(trace: Mapping, windows: Sequence[Sequence[float]]) -> list[dict]:
    """Average measured signals over each explicit set of sample timestamps."""
    time, data = _trace(trace)
    points = []
    for idx, window in enumerate(windows):
        times = [float(x) for x in window]
        if not times or any(not math.isfinite(x) for x in times):
            raise ValueError("each sample window must contain finite timestamps")
        rows = [_signals_at(time, data, at) for at in times]
        means = {name: sum(row[name] for row in rows) / len(rows) for name in data}
        points.append({"point_index": idx, "sample_times_s": times, **means, **_errors(means)})
    return points


def sweep_settling(trace: Mapping, points: Sequence[Mapping], updates_s: Sequence[float],
                   acquisition_end_s: float, *, current_full_scale_a: float) -> dict:
    """Estimate per-command settling against the observed final-dwell reference.

    The final 5 ms of each nominal dwell defines its reference. This is a
    descriptive measurement; a quiet tail is evidence, not proof, of equilibrium.
    """
    time, data = _trace(trace)
    updates = [float(x) for x in updates_s]
    end = float(acquisition_end_s)
    fs = float(current_full_scale_a)
    reference_window_duration_s = 0.005
    minimum_dwell_s = 0.010
    stability_fraction_of_half_width = 0.25
    if (not updates or len(points) != len(updates) or
            any(not math.isfinite(x) for x in updates + [end, fs]) or fs <= 0 or
            any(b <= a for a, b in zip(updates, updates[1:])) or end <= updates[-1]):
        raise ValueError("sweep points, updates, acquisition end, and current full scale are invalid")
    required_signals = ("terminal_v", "readout_i")
    if any(name not in data for name in required_signals):
        raise ValueError("sweep settling requires terminal_v and readout_i in the saved trace")
    required_data = {name: data[name] for name in required_signals}
    bands = {"terminal_v": 0.0005, "readout_i": 0.0005 * fs}
    rows = []
    previous_command = None
    for i, (point, update) in enumerate(zip(points, updates)):
        idx = int(point["point_index"])
        command = float(point["command_v"])
        if not math.isfinite(command):
            raise ValueError("sweep command values must be finite")
        samples = [float(x) for x in point["sample_times_s"]]
        if not samples or any(not math.isfinite(x) for x in samples):
            raise ValueError("sweep sample times must be finite and nonempty")
        last_sample = max(samples)
        dwell_end = updates[i + 1] if i + 1 < len(updates) else end
        dwell_s = dwell_end - update
        dwell_is_long = dwell_s >= minimum_dwell_s or math.isclose(
            dwell_s, minimum_dwell_s, rel_tol=1e-11, abs_tol=1e-15)
        if not update < last_sample < dwell_end:
            raise ValueError("each sweep point's last sample must fall inside its actual dwell")
        # Validate actual raw-sample coverage even when the nominal dwell is too short
        # to define a reference window.
        check_grid, check_data = _window_grid(time, required_data, update, last_sample)
        is_transition = i > 0 and command != previous_command
        row = {"point_index": idx, "from_command_v": previous_command if i else None,
               "command_v": command, "update_s": update, "last_sample_s": last_sample,
               "dwell_end_s": dwell_end, "status": "no_transition", "settle_s": None,
               "limiting_signal": None, "reference_window_s": None,
               "signals": {}}
        previous_command = command
        if not is_transition:
            for name in bands:
                row["signals"][name] = {"status": "no_transition", "settle_s": None,
                                        "reference": None, "tail_peak_to_peak": None}
            rows.append(row)
            continue

        ref_start = dwell_end - reference_window_duration_s
        ref_grid = ref_data = None
        if dwell_is_long:
            ref_grid, ref_data = _window_grid(time, required_data, ref_start, dwell_end)
            row["reference_window_s"] = [ref_start, dwell_end]
        signal_results = {}
        for name, band in bands.items():
            result = {"status": "reference_uncertain", "settle_s": None,
                      "reference": None, "tail_peak_to_peak": None}
            if dwell_is_long:
                reference, ripple = _time_weighted_stats(ref_grid, ref_data[name])
                result["reference"] = reference
                result["tail_peak_to_peak"] = ripple
                if ripple <= band * stability_fraction_of_half_width:
                    settling = _last_band_entry(check_grid, check_data[name], reference, band, update)
                    if settling is None:
                        result["status"] = "not_settled"
                    else:
                        result.update(status="settled", settle_s=settling)
            signal_results[name] = result
        row["signals"] = signal_results
        statuses = [v["status"] for v in signal_results.values()]
        if "reference_uncertain" in statuses:
            row["status"] = "reference_uncertain"
        elif "not_settled" in statuses:
            row["status"] = "not_settled"
        else:
            row["status"] = "settled"
            limit = max(signal_results, key=lambda n: signal_results[n]["settle_s"])
            row["settle_s"] = signal_results[limit]["settle_s"]
            row["limiting_signal"] = limit
        rows.append(row)
    return {"method": "final_dwell_reference_and_last_in_band_crossing",
            "reference_window_rule": "time-weighted mean over final 5 ms of nominal dwell; dwell must be at least 10 ms",
            "reference_stability_rule": "tail peak-to-peak must be no more than one quarter of the tolerance half-width; this is not proof of equilibrium",
            "tolerance_half_width_by_signal": bands,
            "reference_window_duration_s": reference_window_duration_s,
            "minimum_dwell_s": minimum_dwell_s,
            "stability_max_peak_to_peak_fraction_of_half_width": stability_fraction_of_half_width,
            "current_full_scale_a": fs,
            "points": rows}


def error_summary(points: Sequence[Mapping]) -> dict[str, dict]:
    """Summarize signed errors; max_abs includes its point index and signed value."""
    result = {}
    for key in ERRORS:
        entries = [(i, float(point[key])) for i, point in enumerate(points) if key in point]
        if not entries:
            continue
        peak_i, peak = max(entries, key=lambda item: abs(item[1]))
        vals = [value for _, value in entries]
        result[key] = {
            "max_abs": {"value": abs(peak), "signed_value": peak, "point_index": peak_i},
            "rms": math.sqrt(sum(x * x for x in vals) / len(vals)),
            "mean": sum(vals) / len(vals),
            "count": len(vals),
        }
    return result


def _window_grid(time: Sequence[float], data: Mapping[str, Sequence[float]], start: float, end: float) -> tuple[list[float], dict[str, list[float]]]:
    left, right = float(start), float(end)
    if not math.isfinite(left) or not math.isfinite(right) or right <= left:
        raise ValueError("requested interval must have finite positive duration")
    # SPICE deck times are serialized before execution.
    if left < time[0] and math.isclose(left, time[0], rel_tol=1e-11, abs_tol=1e-15):
        left = time[0]
    if right > time[-1] and math.isclose(right, time[-1], rel_tol=1e-11, abs_tol=1e-15):
        right = time[-1]
    if left < time[0] or right > time[-1]:
        raise ValueError("requested interval extends beyond the observed trace")
    if right <= left:
        raise ValueError("requested interval contains no observed duration")
    first, after = bisect_right(time, left), bisect_left(time, right)
    grid = [left, *time[first:after], right]
    return grid, {name: [_interp_unchecked(time, values, left), *values[first:after],
                         _interp_unchecked(time, values, right)]
                  for name, values in data.items()}


def _time_weighted_stats(t: Sequence[float], y: Sequence[float]) -> tuple[float, float]:
    duration = t[-1] - t[0]
    mean = sum((b - a) * (x + z) / 2 for a, b, x, z in zip(t, t[1:], y, y[1:])) / duration
    peak_to_peak = max(y) - min(y)
    return mean, peak_to_peak


def _last_band_entry(grid: Sequence[float], values: Sequence[float], reference: float,
                     band: float, start: float) -> float | None:
    """Return time from start to the final interpolated entry into the band."""
    error = [value - reference for value in values]
    outside = [i for i, value in enumerate(error) if abs(value) > band]
    if not outside:
        return 0.0
    j = outside[-1]
    if j == len(error) - 1:
        return None
    boundary = math.copysign(band, error[j])
    fraction = (boundary - error[j]) / (error[j + 1] - error[j])
    crossing = grid[j] + fraction * (grid[j + 1] - grid[j])
    return max(0.0, crossing - start)


def power_summary(trace: Mapping, start_s: float, end_s: float) -> dict:
    """Integrate observed supply and return power, and their sum when both exist."""
    time, data = _trace(trace)
    grid, vals = _window_grid(time, data, start_s, end_s)
    sources = [name for name in ("supply_w", "return_supply_w") if name in vals]
    if not sources:
        raise ValueError("trace has no supply_w or return_supply_w")
    result = {"window_s": [grid[0], grid[-1]], "sources": {}}
    for name in sources:
        values = vals[name]
        energy = sum((b - a) * (x + y) / 2 for a, b, x, y in zip(grid, grid[1:], values, values[1:]))
        result["sources"][name] = {"energy_j": energy, "average_w": energy / (grid[-1] - grid[0]), "peak_w": max(values)}
    if len(sources) == 2:
        combined = [sum(vals[name][i] for name in sources) for i in range(len(grid))]
        energy = sum((b - a) * (x + y) / 2 for a, b, x, y in zip(grid, grid[1:], combined, combined[1:]))
        result["combined"] = {"energy_j": energy, "average_w": energy / (grid[-1] - grid[0]), "peak_w": max(combined)}
    return result


def transient_summary(trace: Mapping, start_s: float, end_s: float, late_start_s: float, delays_s: Sequence[float]) -> dict:
    """Measure a fully observed step-response interval without assuming settling."""
    time, data = _trace(trace)
    grid, vals = _window_grid(time, data, start_s, end_s)
    late_grid, late_vals = _window_grid(time, data, late_start_s, end_s)
    pairs = (("tracking_error_v", "terminal_v", "command_v"),
             ("voltage_error_v", "readout_v", "terminal_v"),
             ("current_error_a", "readout_i", "terminal_i"))
    late_errors = {name: [x - y for x, y in zip(late_vals[a], late_vals[b])]
                   for name, a, b in pairs if a in late_vals and b in late_vals}
    signals = {name: {"start": values[0], "end": values[-1], "min": min(values), "max": max(values)}
               for name, values in vals.items()}
    for name, a, b in pairs:
        if a not in vals or b not in vals:
            continue
        values = [x - y for x, y in zip(vals[a], vals[b])]
        late_mean, late_pp = _time_weighted_stats(late_grid, late_errors[name])
        signals[name] = {"start": values[0], "end": values[-1], "min": min(values), "max": max(values),
                         "max_abs": max(map(abs, values)), "late_mean": late_mean, "late_peak_to_peak": late_pp,
                         "late_max_deviation_from_mean": max(abs(x - late_mean) for x in late_errors[name])}
    result = {"window_s": [grid[0], grid[-1]], "late_window_s": [late_grid[0], late_grid[-1]], "signals": signals,
              "delay_errors": {}}
    late_means = {name: _time_weighted_stats(late_grid, values)[0] for name, values in late_errors.items()}
    for delay in delays_s:
        delay = float(delay)
        if not math.isfinite(delay) or delay < 0:
            raise ValueError("delays must be finite and nonnegative")
        at = start_s + delay
        if at > end_s:
            result["delay_errors"][delay] = {}
            continue
        if at < end_s:
            _, dv = _window_grid(time, data, at, end_s)
        else:
            dv = {k: [_interp_unchecked(time, v, grid[-1])] for k, v in data.items()}
        row = {}
        for name, a, b in pairs:
            if a not in dv or b not in dv:
                continue
            err = [x - y for x, y in zip(dv[a], dv[b])]
            row[name] = {"signed_at_delay": err[0], "max_abs": max(map(abs, err)),
                         "max_deviation_from_late_mean": max(abs(x - late_means[name]) for x in err)}
        result["delay_errors"][delay] = row
    result["power"] = power_summary(trace, start_s, end_s) if any(k in vals for k in ("supply_w", "return_supply_w")) else None
    return result


def fit_affine(nominal_x: Sequence[float], reference_y: Sequence[float]) -> dict[str, float]:
    """Fit y = gain*x + offset by least squares; calibration samples are caller-owned."""
    x, y = [float(v) for v in nominal_x], [float(v) for v in reference_y]
    if len(x) != len(y) or len(x) < 2 or any(not math.isfinite(v) for v in x + y):
        raise ValueError("calibration needs at least two paired finite samples")
    mx, my = sum(x) / len(x), sum(y) / len(y)
    variance = sum((v - mx) ** 2 for v in x)
    if variance == 0:
        raise ValueError("calibration input samples must span a range")
    gain = sum((a - mx) * (b - my) for a, b in zip(x, y)) / variance
    return {"gain": gain, "offset": my - gain * mx}


def apply_affine(values: Sequence[float], calibration: Mapping[str, float]) -> list[float]:
    gain, offset = float(calibration["gain"]), float(calibration["offset"])
    if not math.isfinite(gain) or not math.isfinite(offset):
        raise ValueError("calibration coefficients must be finite")
    vals = [float(v) for v in values]
    if any(not math.isfinite(v) for v in vals):
        raise ValueError("values must be finite")
    return [gain * v + offset for v in vals]
