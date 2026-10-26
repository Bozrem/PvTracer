"""Isolated execution, evidence preservation and error-envelope reporting.

The legacy runner establishes simulator completion and trace coverage only.
Its result is deliberately distinct from the behavioral screening verdict.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import tempfile
from typing import Any, Mapping

from ..measurements import _read_wrdata
from ..runner import run_case


DEFAULT_SIMULATION_ROOT = Path(__file__).resolve().parents[2]
_NOT_ASSESSED = [
    "multi-channel disturbance and multiplexing",
    "firmware protections and data-validity state machine",
    "internal device stress, safe operating area and thermal paths",
    "feedback-loop stability margins",
    "PCB/assembly correspondence and fabricated-board correlation",
    "production yield and unmodeled component effects",
]


def _write_json(path: Path, value: Any) -> None:
    """Replace a report atomically; nonfinite metrics must never be serialized."""
    data = json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n"
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(data, encoding="utf-8")
    temporary.replace(path)


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _code_hashes() -> dict[str, str]:
    package = Path(__file__).resolve().parent
    files = sorted(package.glob("*.py")) + [package.parent / "measurements.py", package.parent / "runner.py"]
    return {str(path.relative_to(package.parent)): _digest(path) for path in files}


def _status(results: list[dict]) -> str:
    statuses = [result.get("status") for result in results]
    if not statuses or any(status not in ("PASS", "FAIL") for status in statuses):
        return "INVALID"
    return "FAIL" if "FAIL" in statuses else "PASS"


def summarize_conditions(conditions: list[dict]) -> dict:
    """Keep maximum observed error and minimum signed margin independently."""
    summary: dict[str, dict] = {}
    for condition in conditions:
        for metric in condition.get("screening_result", {}).get("metrics", []):
            metric_id = metric["id"]
            item = summary.setdefault(metric_id, {
                "unit": metric.get("unit"), "assessed_conditions": 0,
                "invalid_conditions": [], "failed_conditions": [],
            })
            status = metric.get("status")
            if status == "INVALID":
                item["invalid_conditions"].append(condition["id"])
                continue
            value, margin = metric.get("value"), metric.get("margin")
            if not _isfinite(value) or not _isfinite(margin):
                item["invalid_conditions"].append(condition["id"])
                continue
            item["assessed_conditions"] += 1
            if status == "FAIL":
                item["failed_conditions"].append(condition["id"])
            if "minimum_margin" not in item or margin < item["minimum_margin"]:
                item.update(minimum_margin=margin, worst_margin_condition=condition["id"],
                            worst_margin_value=value, worst_margin_limit=metric.get("limit"))
            error = metric.get("maximum_absolute_error")
            if error is None and metric_id in (
                "voltage_readout_v", "current_readout_a", "command_v", "isc_a",
                "sampled_pmax_w", "raw_voltage_readout_v", "raw_current_readout_a",
            ):
                error = abs(value)
            if _isfinite(error) and ("maximum_observed_absolute_error" not in item
                                    or error > item["maximum_observed_absolute_error"]):
                item.update(maximum_observed_absolute_error=error,
                            maximum_error_condition=condition["id"])
            if "maximum_observed_value" not in item or value > item["maximum_observed_value"]:
                item["maximum_observed_value"] = value
                item["maximum_value_condition"] = condition["id"]
    return summary


def _isfinite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _adapter_metadata(adapter_id: str) -> dict:
    from . import adapters
    if hasattr(adapters, "adapter_metadata"):
        return adapters.adapter_metadata(adapter_id)
    spec = adapters.get_adapter(adapter_id)
    if isinstance(spec, dict):
        return spec
    if hasattr(spec, "to_dict"):
        return spec.to_dict()
    raise ValueError("adapter must expose serializable metadata")


def _new_directory(output_root: Path, experiment_id: str) -> Path:
    output_root = Path(output_root).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    safe_id = experiment_id if re.fullmatch(r"[a-z0-9_.-]{1,100}", experiment_id) else "invalid"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return Path(tempfile.mkdtemp(prefix=f"{stamp}-{safe_id}-", dir=output_root))


def _archive(root: Path) -> None:
    entries = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name == "evidence_manifest.json":
            continue
        if not path.resolve().is_relative_to(root):
            raise ValueError("evidence file escapes the archive")
        entries.append({"path": path.relative_to(root).as_posix(), "sha256": _digest(path)})
    _write_json(root / "evidence_manifest.json", {
        "schema_version": 1, "files": entries,
        "note": "Integrity manifest, not a signed attestation; keep this archive in place.",
    })


def _verify_archive(root: Path) -> set[str]:
    manifest = json.loads((root / "evidence_manifest.json").read_text())
    entries = manifest.get("files")
    if manifest.get("schema_version") != 1 or not isinstance(entries, list) or not entries:
        raise ValueError("missing or unsupported evidence manifest")
    seen = set()
    for entry in entries:
        relative = entry.get("path")
        if not isinstance(relative, str) or relative in seen:
            raise ValueError("invalid or duplicate evidence path")
        seen.add(relative)
        path = Path(relative)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("evidence path escapes the archive")
        target = (root / path).resolve(strict=True)
        if not target.is_relative_to(root) or _digest(target) != entry.get("sha256"):
            raise ValueError(f"evidence hash mismatch: {relative}")
    if not {"experiment.json", "submitted_experiment.json", "screening.json"}.issubset(seen):
        raise ValueError("archive omits required screening inputs")
    return seen


def _verified_path(root: Path, relative: str, verified: set[str]) -> Path:
    if not isinstance(relative, str) or relative not in verified:
        raise ValueError(f"required evidence is absent from integrity manifest: {relative!r}")
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("required evidence escapes archive")
    target = (root / path).resolve(strict=True)
    if not target.is_relative_to(root):
        raise ValueError("required evidence resolves outside archive")
    return target


def run_experiment(
    experiment: Mapping[str, Any], output_root: str | Path,
    simulation_root: str | Path = DEFAULT_SIMULATION_ROOT,
    executable: str | Path | None = None, timeout_s: float | None = None,
    *, source_path: str | Path | None = None,
) -> dict:
    """Run every explicit condition and persist a replayable screening archive.

    ``source_path`` optionally preserves original JSON bytes. Mapping-only callers
    get canonical submitted-mapping provenance, never a fictitious file hash.
    """
    from .contracts import normalize_experiment
    from .protocol import build_schedule
    from .adapters import render_deck
    from .metrics import evaluate_trace

    raw_id = experiment.get("id", "invalid") if isinstance(experiment, Mapping) else "invalid"
    root = _new_directory(Path(output_root), str(raw_id))
    result = {
        "schema_version": 1, "experiment_id": str(raw_id), "status": "INVALID",
        "qualification_status": "NOT_ASSESSED", "run_dir": str(root),
        "started_at": datetime.now(timezone.utc).isoformat(), "conditions": [],
        "summary": {}, "reasons": [], "coverage": {
            "scope": "selected-single-channel behavioral screening",
            "not_assessed": list(_NOT_ASSESSED),
        },
        "interpretation": "Maximum observed errors under declared models and conditions; not guaranteed worst cases or fabrication yield.",
        "relocation_supported": False,
    }
    try:
        code_hashes = _code_hashes()
        _write_json(root / "submitted_experiment.json", experiment)
        if source_path is not None:
            source = Path(source_path).resolve()
            original_bytes = source.read_bytes()
            (root / "submitted_source.json").write_bytes(original_bytes)
            result["source"] = {"path": str(source), "sha256": hashlib.sha256(original_bytes).hexdigest()}
        normalized = normalize_experiment(experiment)
        _write_json(root / "experiment.json", normalized)
        result["normalized_experiment_sha256"] = _digest(root / "experiment.json")
        result["submitted_mapping_sha256"] = _digest(root / "submitted_experiment.json")
        result["evaluator_sha256"] = code_hashes
        result["adapter"] = _adapter_metadata(normalized["adapter"])
        _write_json(root / "adapter.json", result["adapter"])
        simulation_root = Path(simulation_root).resolve()
        is_channel_adapter = normalized["adapter"] in {"pvtracer-perovskite", "pvtracer-tandem"}
        if is_channel_adapter or "channel_circuit" in experiment:
            from .adapters import resolve_channel_circuit
            channel_rel = normalized.get("channel_circuit", "circuits/channel.cir")
            circuit_path = resolve_channel_circuit(channel_rel, simulation_root)
            circuit_bytes = circuit_path.read_bytes()
            circuit_sha256 = hashlib.sha256(circuit_bytes).hexdigest()
            circuit_snapshot = root / "channel_circuit.cir"
            circuit_snapshot.write_bytes(circuit_bytes)
            result["channel_circuit"] = {
                "path": channel_rel,
                "sha256": circuit_sha256,
                "snapshot": circuit_snapshot.relative_to(root).as_posix(),
            }
        booster_rel = normalized.get("booster_circuit", "ideal")
        if booster_rel is not None and booster_rel != "ideal":
            from .adapters import resolve_booster_circuit
            booster_path = resolve_booster_circuit(booster_rel, simulation_root)
            booster_bytes = booster_path.read_bytes()
            booster_sha256 = hashlib.sha256(booster_bytes).hexdigest()
            booster_snapshot = root / "booster_circuit.cir"
            booster_snapshot.write_bytes(booster_bytes)
            result["booster_circuit"] = {
                "path": booster_rel,
                "sha256": booster_sha256,
                "snapshot": booster_snapshot.relative_to(root).as_posix(),
            }
        else:
            result["booster_circuit"] = {
                "type": "ideal",
                "voltage_v": 0.250,
            }
        for condition in normalized["conditions"]:
            condition_dir = root / "conditions" / condition["id"]
            condition_dir.mkdir(parents=True)
            entry = {"id": condition["id"], "condition": condition, "status": "INVALID"}
            result["conditions"].append(entry)
            try:
                schedule = build_schedule(normalized, condition)
                _write_json(condition_dir / "schedule.json", schedule)
                entry["schedule_file"] = (condition_dir / "schedule.json").relative_to(root).as_posix()
                generated = condition_dir / "generated"
                generated.mkdir()
                deck = generated / "screening.cir"
                deck.write_text(render_deck(normalized, condition, schedule, simulation_root), encoding="utf-8")
                case = {
                    "schema_version": 1, "id": "screening_trace", "description": "Simulator completion and trace horizon only; not behavioral acceptance",
                    "deck": "screening.cir", "parameters": {}, "requirements": [],
                    "qualification": False, "limitations": ["Trace sentinel establishes usable evidence only"],
                    "required_outputs": ["trace.dat"], "timeout_s": timeout_s if timeout_s is not None else 60,
                    "checks": [{"id": "trace_completion_only", "kind": "value", "file": "trace.dat",
                                "vector": "truth_v", "at": schedule["stop_s"], "unit": "V",
                                "operator": "abs_le", "limit": 1e100}],
                }
                raw = run_case(case, simulation_root=generated, output_root=condition_dir / "simulation",
                               executable=executable, timeout_s=timeout_s)
                entry["simulation_result"] = raw
                if raw["status"] != "PASS":
                    entry["screening_result"] = {"status": "INVALID", "metrics": [], "samples": [],
                        "reasons": ["Simulator/trace validation did not establish usable evidence", *raw.get("reasons", [])]}
                else:
                    trace = Path(raw["run_dir"]) / "trace.dat"
                    entry["trace_file"] = trace.relative_to(root).as_posix()
                    data, scale = _read_wrdata(trace)
                    if scale != "time":
                        raise ValueError("screening trace must use the time scale")
                    entry["screening_result"] = evaluate_trace(normalized, condition, schedule, data)
                entry["status"] = entry["screening_result"]["status"]
            except Exception as exc:
                entry["screening_result"] = {"status": "INVALID", "metrics": [], "samples": [],
                    "reasons": [f"{type(exc).__name__}: {exc}"]}
                entry["status"] = "INVALID"
            _write_json(condition_dir / "screening_result.json", entry)
        result["status"] = _status(result["conditions"])
        result["summary"] = summarize_conditions(result["conditions"])
        result["reasons"] = [f"{entry['id']}: {reason}" for entry in result["conditions"]
                             for reason in entry.get("screening_result", {}).get("reasons", [])]
        if _code_hashes() != code_hashes:
            result["status"] = "INVALID"
            result["reasons"].append("screening code changed during execution; rerun with fixed evaluator")
    except Exception as exc:
        result["status"] = "INVALID"
        result["reasons"].append(f"{type(exc).__name__}: {exc}")
    result["completed_at"] = datetime.now(timezone.utc).isoformat()
    result["evidence_manifest"] = "evidence_manifest.json"
    _write_json(root / "screening.json", result)
    _archive(root)
    return result


def reevaluate(run_dir: str | Path, output_root: str | Path | None = None) -> dict:
    """Verify archived evidence and evaluate it without live circuits or ngspice.

    This creates a separate result; it never overwrites the original archive and
    does not claim to rerun a simulator or restore an old Python environment.
    """
    from .contracts import normalize_experiment
    from .metrics import evaluate_trace

    source = Path(run_dir).resolve()
    destination = _new_directory(Path(output_root) if output_root is not None else source.parent,
                                 "reevaluation")
    report = {"schema_version": 1, "status": "INVALID", "qualification_status": "NOT_ASSESSED",
              "run_dir": str(destination), "source_run_dir": str(source), "mode": "archived-waveform-reevaluation",
              "conditions": [], "summary": {}, "reasons": [], "evaluator_sha256": _code_hashes()}
    try:
        verified = _verify_archive(source)
        original = json.loads((source / "screening.json").read_text())
        experiment = normalize_experiment(json.loads((source / "experiment.json").read_text()))
        report.update(experiment_id=experiment["id"], adapter=original["adapter"],
                      coverage=original["coverage"], original_evaluator_sha256=original["evaluator_sha256"])
        if "channel_circuit" in original:
            report["channel_circuit"] = original["channel_circuit"]
        if "booster_circuit" in original:
            report["booster_circuit"] = original["booster_circuit"]
        by_id = {entry["id"]: entry for entry in original["conditions"]}
        for condition in experiment["conditions"]:
            old = by_id[condition["id"]]
            entry = {"id": condition["id"], "condition": condition, "status": "INVALID"}
            report["conditions"].append(entry)
            if old.get("simulation_result", {}).get("status") != "PASS":
                entry["screening_result"] = {"status": "INVALID", "metrics": [], "samples": [],
                    "reasons": ["Original simulation did not establish usable evidence"]}
            else:
                schedule = json.loads(_verified_path(source, old["schedule_file"], verified).read_text())
                data, scale = _read_wrdata(_verified_path(source, old["trace_file"], verified))
                if scale != "time":
                    raise ValueError("screening trace must use the time scale")
                entry["screening_result"] = evaluate_trace(experiment, condition, schedule, data)
            entry["status"] = entry["screening_result"]["status"]
        report["status"] = _status(report["conditions"])
        report["summary"] = summarize_conditions(report["conditions"])
        report["reasons"] = [f"{entry['id']}: {reason}" for entry in report["conditions"]
                             for reason in entry["screening_result"].get("reasons", [])]
    except Exception as exc:
        report["status"] = "INVALID"
        report["reasons"].append(f"{type(exc).__name__}: {exc}")
    _write_json(destination / "screening.json", report)
    return report
