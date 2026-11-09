"""Plot verified archived screening evidence without importing Matplotlib eagerly.

Preparing the plotting data is standard-library only. Rendering is an optional
extra so that the screening evaluator remains usable in minimal environments.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import tempfile
from typing import Any

from . import engine
from .contracts import normalize_experiment
from .source import single_diode_current_a


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number")
    return float(value)


def _time_label(seconds: float) -> str:
    if seconds == 0:
        return "0 s"
    for scale, unit in ((1, "s"), (1e-3, "ms"), (1e-6, "µs"), (1e-9, "ns")):
        if abs(seconds) >= scale or scale == 1e-9:
            return f"{seconds / scale:.5g} {unit}"
    return "0 s"


def norton_current_a(source: dict, voltage_v: float) -> float:
    """Analytical static source current, an equilibrium reference for C > 0."""
    current = _finite(source["isc_a"], "source isc_a") - _finite(voltage_v, "voltage") / _finite(source["resistance_ohm"], "source resistance_ohm")
    return _finite(current, "analytical Norton current")


def prepare_plot_data(run_dir: str | Path, condition_ids: list[str] | None = None) -> dict:
    """Load and verify archived paired samples without reevaluating their verdict.

    Accepts the original archive directory or its ``screening.json`` path.
    No current circuit, simulator, or Matplotlib dependency is consulted.
    """
    given = Path(run_dir).expanduser().resolve()
    root = given.parent if given.is_file() and given.name == "screening.json" else given
    if not root.is_dir():
        raise ValueError(f"screening archive directory does not exist: {root}")
    if given.is_file() and given.name != "screening.json":
        raise ValueError("run path must be an archive directory or screening.json")
    verified = engine._verify_archive(root)
    report_path = engine._verified_path(root, "screening.json", verified)
    exp_path = engine._verified_path(root, "experiment.json", verified)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    experiment = normalize_experiment(json.loads(exp_path.read_text(encoding="utf-8")))
    if report.get("experiment_id") != experiment.get("id"):
        raise ValueError("screening report and archived experiment IDs do not match")
    by_report = {entry.get("id"): entry for entry in report.get("conditions", []) if isinstance(entry, dict)}
    if len(by_report) != len(report.get("conditions", [])):
        raise ValueError("screening report has missing or duplicate condition IDs")
    requested = set(condition_ids) if condition_ids is not None else None
    if requested is not None:
        if any(not isinstance(item, str) for item in condition_ids):
            raise ValueError("condition IDs must be strings")
        unknown = requested - {item["id"] for item in experiment["conditions"]}
        if unknown:
            raise ValueError(f"unknown condition IDs: {sorted(unknown)}")
    conditions = []
    skipped = []
    for condition in experiment["conditions"]:
        cid = condition["id"]
        if requested is not None and cid not in requested:
            continue
        old = by_report.get(cid)
        if old is None or old.get("condition") != condition:
            raise ValueError(f"archived condition/report mismatch for {cid}")
        entry = {"id": cid, "status": old.get("status", "INVALID"), "condition": condition}
        result = old.get("screening_result")
        if not isinstance(result, dict):
            raise ValueError(f"condition {cid} has no screening result")
        if old.get("simulation_result", {}).get("status") != "PASS":
            entry.update(usable=False, reason="original simulation did not establish usable trace evidence")
            skipped.append({"id": cid, "status": entry["status"], "reasons": entry["reason"]})
            conditions.append(entry)
            continue
        schedule_rel, trace_rel = old.get("schedule_file"), old.get("trace_file")
        schedule = json.loads(engine._verified_path(root, schedule_rel, verified).read_text(encoding="utf-8"))
        # Resolve the archived trace through the integrity helper even though
        # plotting uses the saved simultaneous means rather than re-running an
        # evaluator against the waveform.
        engine._verified_path(root, trace_rel, verified)
        archived_samples = result.get("samples", [])
        scheduled_points = schedule.get("points")
        if not isinstance(archived_samples, list) or not isinstance(scheduled_points, list):
            raise ValueError(f"condition {cid} has malformed saved sample or schedule data")
        if len(archived_samples) != len(scheduled_points):
            if result.get("status") == "INVALID":
                reason = "; ".join(result.get("reasons", [])) or "invalid result has incomplete sampled evidence"
                entry.update(usable=False, reason=reason)
                skipped.append({"id": cid, "status": entry["status"], "reasons": reason})
                conditions.append(entry)
                continue
            raise ValueError(f"condition {cid} saved sample count does not match its schedule")
        # Every plotted point is a simultaneous paired terminal/readout mean.
        samples = []
        for i, sample in enumerate(archived_samples):
            if not isinstance(sample, dict) or sample.get("point_index") != i:
                raise ValueError(f"condition {cid} sample indexes do not follow acquisition order")
            scheduled = scheduled_points[i]
            if scheduled.get("index") != i or len(scheduled.get("sample_times_s", [])) < 1:
                raise ValueError(f"condition {cid} saved schedule has an invalid point {i}")
            if sample.get("sample_times_s") != scheduled["sample_times_s"]:
                raise ValueError(f"condition {cid} point {i} sample times do not match the saved schedule")
            raw_columns = (("truth_voltage_raw_v", "truth_voltage_v"),
                           ("reported_voltage_raw_v", "reported_voltage_v"),
                           ("truth_current_raw_a", "truth_current_a"),
                           ("reported_current_raw_a", "reported_current_a"))
            for raw_name, mean_name in raw_columns:
                raw = sample.get(raw_name)
                if not isinstance(raw, list) or len(raw) != len(scheduled["sample_times_s"]):
                    raise ValueError(f"condition {cid} point {i} lacks complete paired raw {raw_name}")
                raw_mean = sum(_finite(value, f"{cid} point {i} {raw_name}") for value in raw) / len(raw)
                stored_mean = _finite(sample.get(mean_name), f"{cid} point {i} {mean_name}")
                if not math.isclose(raw_mean, stored_mean, rel_tol=1e-12, abs_tol=1e-15):
                    raise ValueError(f"condition {cid} point {i} {mean_name} does not match its archived raw readings")
            vals = {name: _finite(sample.get(key), f"{cid} sample {i} {key}")
                    for name, key in (("truth_voltage_v", "truth_voltage_v"),
                                      ("truth_current_a", "truth_current_a"),
                                      ("reported_voltage_v", "reported_voltage_v"),
                                      ("reported_current_a", "reported_current_a"),
                                      ("voltage_error_v", "voltage_error_v"),
                                      ("current_error_a", "current_error_a"))}
            paired_voltage_error = vals["reported_voltage_v"] - vals["truth_voltage_v"]
            paired_current_error = vals["reported_current_a"] - vals["truth_current_a"]
            if not math.isclose(vals["voltage_error_v"], paired_voltage_error, rel_tol=1e-12, abs_tol=1e-15):
                raise ValueError(f"condition {cid} point {i} saved voltage residual contradicts its paired means")
            if not math.isclose(vals["current_error_a"], paired_current_error, rel_tol=1e-12, abs_tol=1e-15):
                raise ValueError(f"condition {cid} point {i} saved current residual contradicts its paired means")
            vals["voltage_error_v"] = paired_voltage_error
            vals["current_error_a"] = paired_current_error
            vals["point_index"] = int(sample["point_index"])
            vals["sample_count"] = len(scheduled["sample_times_s"])
            samples.append(vals)
        if not samples:
            reason = "; ".join(result.get("reasons", [])) or "no usable sampled evidence"
            entry.update(usable=False, reason=reason)
            skipped.append({"id": cid, "status": entry["status"], "reasons": reason})
        else:
            entry.update(usable=True, samples=samples)
        conditions.append(entry)
    if not conditions:
        raise ValueError("no conditions selected")
    if not any(item.get("usable") for item in conditions):
        details = "; ".join(f"{item['id']}: {item.get('reason', 'no usable evidence')}" for item in conditions)
        raise ValueError(f"selected conditions contain no plottable evidence ({details})")
    return {"source_archive": str(root), "source_archive_sha256": _digest(report_path),
            "evidence_manifest_sha256": _digest(root / "evidence_manifest.json"),
            "experiment": experiment, "report": report,
            "adapter": report.get("adapter", {}), "conditions": conditions, "skipped": skipped}


def _fresh_output(parent: Path, experiment_id: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_.-]+", "-", experiment_id).strip("-.")[:60] or "screening"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return Path(tempfile.mkdtemp(prefix=f"{stamp}-{safe}-plots-", dir=parent))


def _render_condition(data: dict, entry: dict, path: Path, file_format: str) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise RuntimeError("plot rendering requires Matplotlib; install simulation/requirements-plotting.txt") from exc

    exp = data["experiment"]
    condition = entry["condition"]
    samples = entry["samples"]
    source = exp["source"]
    kind = source.get("kind", "norton")
    capacitance = _finite(source.get("capacitance_f", 0), "source capacitance_f")
    vs = [sample["truth_voltage_v"] for sample in samples]
    vr = [sample["reported_voltage_v"] for sample in samples]
    vmin, vmax = min(vs + vr), max(vs + vr)
    span = vmax - vmin
    pad = max(span * .05, abs(vmax) * .02, .01)
    curve_v = [vmin - pad + (span + 2 * pad) * i / 250 for i in range(251)]
    if kind == "single_diode":
        temp_c = _finite(condition.get("temperature_c", 27.0), "temperature_c")
        curve_i = [single_diode_current_a(source, v, temperature_c=temp_c) for v in curve_v]
        cap_label = "equilibrium reference only" if capacitance > 0 else "single-diode source"
        curve_label = f"Analytical {cap_label}"
        iph = _finite(source.get("iph_a", 0), "source iph_a")
        rsh = _finite(source.get("rsh_ohm", 0), "source rsh_ohm")
        source_desc = f"Iph={iph*1000:g} mA, Rsh={rsh:g} Ω, C={capacitance:g} F"
    else:
        i0 = _finite(source["isc_a"], "source isc_a")
        resistance = _finite(source["resistance_ohm"], "source resistance_ohm")
        curve_i = [norton_current_a(source, v) for v in curve_v]
        cap_label = "equilibrium reference only" if capacitance > 0 else "Norton source"
        curve_label = f"Analytical {cap_label}: I₀ − V/R"
        source_desc = f"I₀={i0*1000:g} mA, R={resistance:g} Ω, C={capacitance:g} F"
    n = len(samples)
    x = [sample["point_index"] for sample in samples]
    truth_i_ma = [sample["truth_current_a"] * 1000 for sample in samples]
    report_i_ma = [sample["reported_current_a"] * 1000 for sample in samples]
    status = entry["status"]
    fig, (ax, rv, ri) = plt.subplots(3, 1, figsize=(11.5, 9), gridspec_kw={"height_ratios": [2.2, 1, 1]}, constrained_layout=True)
    ax.plot(curve_v, [value * 1000 for value in curve_i], "--", color="#666666", linewidth=1.6,
            label=curve_label)
    ax.plot(vs, truth_i_ma, marker="o", markersize=3.6, linewidth=1.1, color="#1769aa", label="Terminal truth (sample means)")
    ax.plot(vr, report_i_ma, marker="x", markersize=4, linestyle=":", linewidth=1.0, color="#d95f02", label="DUT reported (sample means)")
    ax.set_xlabel("Terminal voltage (V)")
    ax.set_ylabel("Delivered current (mA)")
    ax.grid(True, alpha=.25)
    ax.legend(loc="best", fontsize=8)
    for axes, key, title, unit, factor, reference_key, metric_id in (
            (rv, "voltage_error_v", "Reported − truth voltage", "mV", 1000, "truth_voltage_v", "voltage_readout_v"),
            (ri, "current_error_a", "Reported − truth current", "µA", 1e6, "truth_current_a", "current_readout_a")):
        errors = [sample[key] * factor for sample in samples]
        axes.axhline(0, color="#444444", linewidth=.8)
        axes.plot(x, errors, marker="o", markersize=2.8, linewidth=.9, color="#7b3294")
        axes.set_ylabel(f"Δ {unit}")
        axes.set_title(title, loc="left", fontsize=9)
        axes.set_xlim(-.5, max(n - .5, .5))
        axes.grid(True, alpha=.25)
        bound = exp.get("limits", {}).get(metric_id)
        if isinstance(bound, dict):
            absolute = float(bound.get("absolute", 0))
            relative = float(bound.get("relative", 0))
            allowances = [(absolute + relative * abs(sample[reference_key])) * factor for sample in samples]
            if any(value > 0 for value in allowances):
                axes.fill_between(x, [-value for value in allowances], allowances,
                                  color="#4daf4a", alpha=.12, label="declared accuracy allowance")
                axes.legend(loc="best", fontsize=7)
    ri.set_xlabel("Acquisition point (original schedule order)")
    adapter = data.get("adapter", {}).get("id", "unknown adapter")
    condition_overrides = condition.get("parameters") or {}
    adapter_overrides = exp.get("adapter_parameters") or {}
    override_parts = []
    for label, parameters in (("DUT parameters", adapter_overrides), ("condition overrides", condition_overrides)):
        if parameters:
            override_parts.append(label + ": " + ", ".join(f"{key}={value:g}" for key, value in sorted(parameters.items())))
    override_text = (" | " + " | ".join(override_parts)) if override_parts else ""
    protocol = exp["protocol"]
    offsets = ", ".join(_time_label(value) for value in protocol.get("sample_offsets_s", [0]))
    subtitle = (f"T={condition['temperature_c']:g} °C | supply={condition['supply_v']:g} V | settle={_time_label(condition['settle_s'])} | "
                f"precondition={_time_label(protocol.get('precondition_s', 0))} | sample offsets=[{offsets}] | "
                f"n={n} points × {samples[0]['sample_count'] if samples else 0} samples | "
                f"dt≤{_time_label(condition['max_timestep_s'])} | {source_desc}{override_text}")
    # Wrap long source/condition annotation to keep the title within the page.
    import textwrap
    title = f"{exp['id']} — {condition['id']} — {status} — {adapter}"
    fig.suptitle(title + "\n" + "\n".join(textwrap.wrap(subtitle, width=130)), fontsize=11)
    fig.savefig(path, format=file_format, dpi=160)
    plt.close(fig)


def plot_archive(run_dir: str | Path, output_root: str | Path | None = None,
                 condition_ids: list[str] | None = None, format: str = "both") -> dict:
    """Render selected verified archive conditions into a fresh output directory."""
    if format not in ("png", "svg", "both"):
        raise ValueError("format must be png, svg, or both")
    data = prepare_plot_data(run_dir, condition_ids)
    source = Path(data["source_archive"])
    if output_root is None:
        output_dir = _fresh_output(source.parent, data["experiment"]["id"])
    else:
        target = Path(output_root).expanduser().resolve()
        if target == source or target.is_relative_to(source):
            raise ValueError("plot output cannot be inside the evidence archive")
        if target.exists():
            raise ValueError(f"plot output directory already exists: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.mkdir()
        output_dir = target
    extensions = ("png", "svg") if format == "both" else (format,)
    outputs = []
    try:
        for entry in data["conditions"]:
            if not entry.get("usable"):
                continue
            stem = re.sub(r"[^a-zA-Z0-9_.-]+", "-", entry["id"]).strip("-.") or "condition"
            for ext in extensions:
                filename = f"{stem}.{ext}"
                _render_condition(data, entry, output_dir / filename, ext)
                outputs.append(filename)
        index = {"schema_version": 1, "source_archive": data["source_archive"],
                 "source_archive_sha256": data["source_archive_sha256"],
                 "evidence_manifest_sha256": data["evidence_manifest_sha256"],
                 "experiment_id": data["experiment"]["id"],
                 "conditions": [{"id": entry["id"], "status": entry["status"], "files":
                                 [f"{re.sub(r'[^a-zA-Z0-9_.-]+', '-', entry['id']).strip('-.') or 'condition'}.{ext}" for ext in extensions]}
                                for entry in data["conditions"] if entry.get("usable")],
                 "skipped_conditions": data["skipped"], "files": outputs}
        (output_dir / "index.json").write_text(json.dumps(index, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        return {"output_dir": str(output_dir), "index": str(output_dir / "index.json"), "files": outputs, "skipped": data["skipped"]}
    except Exception:
        # Preserve a partial rendering for diagnosis, but never touch source archive.
        raise
