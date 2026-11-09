"""Strict parsing and evaluation of simulation measurement files.

The files consumed here are ngspice ``wrdata`` ASCII tables produced with
``wr_vecnames`` and ``wr_singlescale``.  The first named column is the scale.
"""

from __future__ import annotations

import math
from pathlib import Path


class MeasurementError(ValueError):
    """A dataset or check is unusable, so it cannot support a verdict."""


def _finite_number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MeasurementError(f"{label} must be numeric")
    value = float(value)
    if not math.isfinite(value):
        raise MeasurementError(f"{label} must be finite")
    return value


def _read_wrdata(path):
    path = Path(path)
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise MeasurementError(f"cannot read evidence file {path}: {exc}") from exc
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        raise MeasurementError(f"evidence file {path} is empty")
    names = lines[0].split()
    if len(names) < 2:
        raise MeasurementError(f"evidence file {path} has no named data vectors")
    if len(set(names)) != len(names):
        raise MeasurementError(f"evidence file {path} has duplicate column names")
    columns = [[] for _ in names]
    for line_number, line in enumerate(lines[1:], start=2):
        if not line.strip():
            raise MeasurementError(f"evidence file {path} row {line_number} is blank")
        fields = line.split()
        if len(fields) != len(names):
            raise MeasurementError(
                f"evidence file {path} row {line_number} has {len(fields)} fields; expected {len(names)}"
            )
        for index, (name, field) in enumerate(zip(names, fields)):
            try:
                value = float(field)
            except ValueError as exc:
                raise MeasurementError(
                    f"evidence file {path} row {line_number} has malformed {name} value {field!r}"
                ) from exc
            if not math.isfinite(value):
                raise MeasurementError(
                    f"evidence file {path} row {line_number} has nonfinite {name} value"
                )
            columns[index].append(value)
    if not columns[0]:
        raise MeasurementError(f"evidence file {path} has no data rows")
    scale = columns[0]
    if len(scale) > 1 and any(b <= a for a, b in zip(scale, scale[1:])):
        raise MeasurementError(f"evidence file {path} scale is not strictly increasing")
    return {name: columns[i] for i, name in enumerate(names)}, names[0]


def _series(data, name):
    if name not in data:
        raise MeasurementError(f"required vector {name!r} is absent")
    return data[name]


def _scale_series(data, name):
    values = _series(data, name)
    if len(values) > 1 and any(b <= a for a, b in zip(values, values[1:])):
        raise MeasurementError(f"scale vector {name!r} is not strictly increasing")
    return values


def _interpolation_fraction(left, right, point):
    span = right - left
    offset = point - left
    if math.isfinite(span) and math.isfinite(offset):
        return offset / span
    # Finite endpoints can still overflow when subtracted (for example,
    # -1e308 to +1e308). Scaling all terms preserves the ratio.
    return (point * 0.5 - left * 0.5) / (right * 0.5 - left * 0.5)


def _interpolate(xs, ys, x, label="requested point"):
    x = _finite_number(x, label)
    if xs:
        tol = max(1e-12, abs(x) * 1e-9)
        if x < xs[0] and (xs[0] - x) <= tol:
            x = xs[0]
        elif x > xs[-1] and (x - xs[-1]) <= tol:
            x = xs[-1]
    if x < xs[0] or x > xs[-1]:
        raise MeasurementError(
            f"{label} {x:g} is outside scale coverage [{xs[0]:g}, {xs[-1]:g}]"
        )
    if len(xs) == 1:
        if x == xs[0]:
            return ys[0]
        raise MeasurementError(f"{label} requires coverage beyond the single operating-point row")
    lo, hi = 0, len(xs) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if xs[mid] == x:
            return ys[mid]
        if xs[mid] < x:
            lo = mid + 1
        else:
            hi = mid - 1
    left, right = hi, lo
    fraction = _interpolation_fraction(xs[left], xs[right], x)
    return (1.0 - fraction) * ys[left] + fraction * ys[right]


def _range_values(xs, ys, start, end):
    start = _finite_number(start, "start")
    end = _finite_number(end, "end")
    if start > end:
        raise MeasurementError("start must be less than or equal to end")
    # Interpolating the endpoints makes the requested inclusive interval
    # independent of whether the simulator happened to sample its boundaries.
    points = [_interpolate(xs, ys, start, "start")]
    points.extend(y for x, y in zip(xs, ys) if start < x < end)
    if end != start:
        points.append(_interpolate(xs, ys, end, "end"))
    return points


def _unity_crossings(freq, real, imag):
    if len(freq) < 2:
        raise MeasurementError("unity crossing requires at least two frequency samples")
    if any(f <= 0 for f in freq):
        raise MeasurementError("phase and crossover checks require positive frequencies")
    mags = [math.hypot(r, i) for r, i in zip(real, imag)]
    if any(not math.isfinite(magnitude) for magnitude in mags):
        raise MeasurementError("computed loop-gain magnitude is nonfinite")
    phases = []
    previous = None
    for r, i in zip(real, imag):
        phase = math.degrees(math.atan2(i, r))
        if previous is not None:
            phase += 360.0 * round((previous - phase) / 360.0)
        phases.append(phase)
        previous = phase
    initial_phase = phases[0]
    if not (-180.0 < initial_phase <= 0.0):
        raise MeasurementError(
            "initial loop phase must be in (-180, 0] degrees for the supported lag/integrating-loop convention"
        )
    if mags[0] <= 1.0 or mags[-1] >= 1.0:
        raise MeasurementError("frequency coverage must begin above and end below unity gain")

    crossings = []
    for i in range(len(freq) - 1):
        a, b = mags[i] - 1.0, mags[i + 1] - 1.0
        if a == 0.0:
            crossings.append((freq[i], phases[i]))
        elif (a < 0 < b) or (b < 0 < a):
            # AC sweeps are logarithmic; interpolate log magnitude and phase on log(f).
            if mags[i] <= 0 or mags[i + 1] <= 0:
                raise MeasurementError("cannot interpolate a unity crossing from zero loop gain")
            t = -math.log(mags[i]) / (math.log(mags[i + 1]) - math.log(mags[i]))
            logf = math.log(freq[i]) + t * (math.log(freq[i + 1]) - math.log(freq[i]))
            phase = phases[i] + t * (phases[i + 1] - phases[i])
            crossings.append((math.exp(logf), phase))
    if mags[-1] == 1.0:
        crossings.append((freq[-1], phases[-1]))
    # A sampled unity point can be discovered from either neighboring span.
    unique = []
    for crossing in crossings:
        if not unique or not math.isclose(crossing[0], unique[-1][0], rel_tol=1e-12, abs_tol=0.0):
            unique.append(crossing)
    if not unique:
        raise MeasurementError("no unity-gain crossing is present in frequency coverage")
    if any(phase >= 0.0 or phase < -360.0 for _, phase in unique):
        raise MeasurementError("unity crossing phase must represent negative loop lag in [-360, 0) degrees")
    return unique


def _calculate(check, data, scale_name):
    kind = check.get("kind")
    scale = _scale_series(data, check.get("scale", scale_name))
    if kind in ("value", "delta", "minimum", "maximum", "iv_isc", "iv_voc", "settling"):
        vector = _series(data, check.get("vector"))
    if kind == "value":
        return _interpolate(scale, vector, check.get("at"), "at")
    if kind == "delta":
        return _interpolate(scale, vector, check.get("at"), "at") - _interpolate(
            scale, vector, check.get("baseline_at"), "baseline_at"
        )
    if kind in ("minimum", "maximum"):
        values = _range_values(scale, vector, check.get("start"), check.get("end"))
        return min(values) if kind == "minimum" else max(values)
    if kind == "iv_isc":
        return _interpolate(scale, vector, 0.0, "zero-scale short-circuit point")
    if kind == "iv_voc":
        crossings = []
        for i, (left, right) in enumerate(zip(vector, vector[1:])):
            if left > 0 and right < 0:
                right_magnitude = abs(right)
                magnitude_scale = max(left, right_magnitude)
                fraction = (left / magnitude_scale) / (left / magnitude_scale + right_magnitude / magnitude_scale)
                crossings.append((1.0 - fraction) * scale[i] + fraction * scale[i + 1])
            elif left > 0 and right == 0:
                crossings.append(scale[i + 1])
            elif left == 0 and right < 0:
                crossings.append(scale[i])
        # Collapse a crossing represented by two adjacent zero-valued samples.
        crossings = list(dict.fromkeys(crossings))
        if len(crossings) != 1:
            raise MeasurementError(f"expected one positive-to-negative current crossing; found {len(crossings)}")
        return crossings[0]
    if kind in ("phase_margin", "crossover"):
        real = _series(data, check.get("real_vector"))
        imag = _series(data, check.get("imag_vector"))
        crossings = _unity_crossings(scale, real, imag)
        if kind == "crossover":
            return max(frequency for frequency, _ in crossings)
        # For the supported lag/integrating-loop convention, the initial phase
        # lies in (-180, 0]. The phase margin is 180 degrees + unwrapped arg(T).
        return min(180.0 + phase for _, phase in crossings)
    if kind == "settling":
        target = _finite_number(check.get("target"), "target")
        band = _finite_number(check.get("band"), "band")
        step = _finite_number(check.get("step_at"), "step_at")
        end = _finite_number(check.get("end"), "end")
        if band < 0:
            raise MeasurementError("settling band must be nonnegative")
        if end <= step:
            raise MeasurementError("settling end must be after step_at")
        _interpolate(scale, vector, step, "step_at")
        _interpolate(scale, vector, end, "end")
        indexes = [i for i, t in enumerate(scale) if step <= t <= end]
        if end - step < _finite_number(check.get("limit"), "limit"):
            raise MeasurementError("settling observation horizon is shorter than its acceptance limit")
        if len(indexes) < 2:
            raise MeasurementError("settling window has insufficient sampled coverage")
        observations = [(step, _interpolate(scale, vector, step, "step_at"))]
        observations.extend((scale[i], vector[i]) for i in indexes if step < scale[i] < end)
        observations.append((end, _interpolate(scale, vector, end, "end")))
        in_band = [abs(y - target) <= band for _, y in observations]
        suffix_start = next((j for j in range(len(in_band)) if all(in_band[j:])), None)
        if suffix_start is None:
            return end - step, False
        if suffix_start == 0:
            return 0.0, True
        t0, y0 = observations[suffix_start - 1]
        t1, y1 = observations[suffix_start]
        boundary = target + band if y0 > target + band else target - band
        if y1 == y0:
            settle_at = t1
        else:
            settle_at = t0 + (boundary - y0) * (t1 - t0) / (y1 - y0)
        return max(0.0, settle_at - step), True
    raise MeasurementError(f"unsupported measurement kind {kind!r}")


def evaluate_case(case, run_dir):
    """Evaluate checks and return ``{status, metrics, reasons}``.

    Invalid evidence or an unsupported/malformed check makes the case INVALID;
    otherwise failed limits make it FAIL.
    """
    checks = case.get("checks")
    if not isinstance(checks, list) or not checks:
        return {"status": "INVALID", "metrics": [], "reasons": ["case has no measurement checks"]}
    datasets = {}
    metrics, reasons = [], []
    seen_ids = set()
    for index, check in enumerate(checks):
        if not isinstance(check, dict):
            return {"status": "INVALID", "metrics": [], "reasons": [f"check_{index + 1}: check definition must be an object"]}
        check_id = check.get("id")
        if not isinstance(check_id, str) or not check_id.strip():
            return {"status": "INVALID", "metrics": [], "reasons": [f"check_{index + 1}: check id must be a nonempty string"]}
        if check_id in seen_ids:
            return {"status": "INVALID", "metrics": [], "reasons": [f"{check_id}: duplicate check id"]}
        seen_ids.add(check_id)
    invalid = False
    prior_statuses = {}
    for index, check in enumerate(checks):
        check_id = check["id"]
        try:
            if not isinstance(check, dict):
                raise MeasurementError("check definition must be an object")
            prerequisites = check.get("prerequisites", [])
            if (not isinstance(prerequisites, list)
                    or not all(isinstance(item, str) and item.strip() for item in prerequisites)
                    or len(set(prerequisites)) != len(prerequisites)):
                raise MeasurementError("prerequisites must be a list of unique nonempty check IDs")
            for prerequisite in prerequisites:
                if prerequisite not in prior_statuses:
                    raise MeasurementError(f"prerequisite {prerequisite!r} must reference an earlier check")
                if prior_statuses[prerequisite] != "PASS":
                    raise MeasurementError(
                        f"prerequisite {prerequisite!r} is {prior_statuses[prerequisite]}, not PASS"
                    )
            file_name = check.get("file")
            if not isinstance(file_name, str) or not file_name:
                raise MeasurementError("check file must be a nonempty relative path")
            relative = Path(file_name)
            if relative.is_absolute() or ".." in relative.parts:
                raise MeasurementError("check file must stay inside the run directory")
            if file_name not in datasets:
                root = Path(run_dir).resolve()
                evidence_path = (root / relative).resolve()
                try:
                    evidence_path.relative_to(root)
                except ValueError as exc:
                    raise MeasurementError("check file resolves outside the run directory") from exc
                datasets[file_name] = _read_wrdata(evidence_path)
            data, scale_name = datasets[file_name]
            value = _calculate(check, data, scale_name)
            if isinstance(value, tuple):
                value, did_settle = value
            else:
                did_settle = True
            limit = _finite_number(check.get("limit"), "limit")
            value = _finite_number(value, "computed metric value")
            operator = check.get("operator")
            units = check.get("unit")
            if operator not in ("le", "ge", "abs_le"):
                raise MeasurementError(f"unsupported operator {operator!r}")
            if not isinstance(units, str) or not units:
                raise MeasurementError("unit must be a nonempty string")
            passed = did_settle and {
                "le": value <= limit,
                "ge": value >= limit,
                "abs_le": abs(value) <= limit,
            }[operator]
            margin = {
                "le": limit - value,
                "ge": value - limit,
                "abs_le": limit - abs(value),
            }[operator]
            margin = _finite_number(margin, "computed metric margin")
            metric = {
                "id": check_id,
                "value": value,
                "limit": limit,
                "operator": operator,
                "unit": units,
                "margin": margin,
                "status": "PASS" if passed else "FAIL",
                "file": file_name,
            }
            metrics.append(metric)
            prior_statuses[check_id] = metric["status"]
            if not passed:
                reasons.append(f"{check_id}: measured {value:g} {units}, requires {operator} {limit:g}")
                if not did_settle:
                    reasons.append(f"{check_id}: output did not settle by the end of the measured window")
        except (MeasurementError, TypeError, KeyError, IndexError, OverflowError, ValueError) as exc:
            invalid = True
            reasons.append(f"{check_id}: {exc}")
            metrics.append({"id": check_id, "value": None, "limit": check.get("limit") if isinstance(check, dict) else None,
                            "operator": check.get("operator") if isinstance(check, dict) else None,
                            "unit": check.get("unit") if isinstance(check, dict) else None,
                            "margin": None, "status": "INVALID",
                            "file": check.get("file") if isinstance(check, dict) else None})
            prior_statuses[check_id] = "INVALID"
    status = "INVALID" if invalid else "FAIL" if reasons else "PASS"
    return {"status": status, "metrics": metrics, "reasons": reasons}
