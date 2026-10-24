"""Isolated ngspice execution for PvTracer simulation cases."""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Mapping
from string import Template


_CASE_ID = re.compile(r"^[a-z0-9_.-]+$")
_COMPATIBILITY = "ngbehavior=psa"
_COMPATIBILITY_SHA256 = hashlib.sha256(_COMPATIBILITY.encode("ascii")).hexdigest()
_INCLUDE = re.compile(
    r"^(\s*\.(?:include|inc)\s+)(?:\"([^\"]+)\"|'([^']+)'|([^\s]+))(.*)$",
    re.IGNORECASE,
)
_LIB = re.compile(r"^(\s*\.lib\s+)(?:\"([^\"]+)\"|'([^']+)'|([^\s]+))(\s+[^\s]+.*)$", re.IGNORECASE)
_SOURCE = re.compile(r"^(\s*source\s+)(?:\"([^\"]+)\"|'([^']+)'|([^\s]+))(.*)$", re.IGNORECASE)
_DEPENDENCY_DIRECTIVE = re.compile(r"^\s*\.(?:include|inc)\b", re.IGNORECASE)
_SOURCE_DIRECTIVE = re.compile(r"^\s*source\b", re.IGNORECASE)
_CONTROL_CARD = re.compile(r"^\s*\.control\b", re.IGNORECASE | re.MULTILINE)
_CONTROL_DONE = re.compile(r"(?im)^\s*ngspice-\d+\s+done\s*$")
_SIMULATOR_ERRORS = re.compile(
    r"(?im)(?:^\s*Error:|^\s*Fatal error\b|^\s*doAnalyses:.*(?:failed|aborted)|"
    r"run simulation\(s\) aborted\b|transient solution failed\b|timestep too small\b|"
    r"singular matrix\b|no convergence\b|convergence failed\b|measure(?:ment)?\s+.{0,120}\bfailed\b|"
    r"no such vector\b|"
    r"cannot open\b|can't open\b|could not open\b|failed to open\b)"
)


class _InvalidCase(Exception):
    pass


def _jsonable(value: Any) -> Any:
    try:
        json.dumps(value, allow_nan=False)
        return value
    except (TypeError, ValueError):
        return repr(value)


def _write_json_atomic(path: Path, value: Mapping[str, Any]) -> None:
    temp = path.with_name(path.name + ".tmp")
    with temp.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def _safe_relative(value: Any, what: str) -> Path:
    if not isinstance(value, str) or not value:
        raise _InvalidCase(f"{what} must be a non-empty relative path")
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise _InvalidCase(f"{what} must stay inside its root: {value!r}")
    return path


def _format_parameter(value: Any, name: str) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _InvalidCase(f"parameter {name!r} must be numeric")
    if not math.isfinite(float(value)):
        raise _InvalidCase(f"parameter {name!r} must be finite")
    return str(value) if isinstance(value, int) else repr(float(value))


def _read_text(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise _InvalidCase(f"cannot read UTF-8 circuit file {path}: {exc}") from exc


def _include_ref(line: str) -> tuple[str, str, str] | None:
    match = _INCLUDE.match(line)
    if match:
        ref = next(part for part in match.groups()[1:4] if part is not None)
        return match.group(1), ref, match.group(5)
    # A .lib line with a filename and section is an include. A .lib line with
    # only a section name is a control block and is not a dependency.
    match = _LIB.match(line)
    if match:
        ref = next(part for part in match.groups()[1:4] if part is not None)
        return match.group(1), ref, match.group(5)
    match = _SOURCE.match(line)
    if match:
        ref = next(part for part in match.groups()[1:4] if part is not None)
        return match.group(1), ref, match.group(5)
    return None


def _resolve_dependency(ref: str, source: Path, sim_root: Path) -> Path:
    candidate = (source.parent / ref).resolve()
    if candidate.is_file():
        return candidate
    candidate = (sim_root / ref).resolve()
    if candidate.is_file():
        return candidate
    raise _InvalidCase(f"missing circuit dependency {ref!r} referenced by {source}")


def _source_signature(path: Path) -> tuple[int, int, int, int, int]:
    info = path.stat()
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _snapshot_tree(deck_source: Path, sim_root: Path, run_dir: Path, parameters: Mapping[str, Any]) -> tuple[Path, list[dict[str, Any]]]:
    original_root = run_dir / "inputs"
    executable_root = run_dir / "netlist"
    original_root.mkdir()
    executable_root.mkdir()
    captured: dict[Path, tuple[bytes, tuple[int, int, int, int, int]]] = {}
    mapping: dict[Path, Path] = {}
    visiting: set[Path] = set()

    def input_target(source: Path) -> Path:
        if source in mapping:
            return mapping[source]
        try:
            relative = source.relative_to(sim_root)
        except ValueError:
            digest = hashlib.sha256(str(source).encode("utf-8")).hexdigest()[:16]
            relative = Path("external") / digest / source.name
        mapping[source] = relative
        return relative

    def visit(source: Path) -> None:
        source = source.resolve()
        if source in captured:
            return
        if source in visiting:
            return
        visiting.add(source)
        try:
            signature_before = _source_signature(source)
            data = source.read_bytes()
            signature_after = _source_signature(source)
        except OSError as exc:
            raise _InvalidCase(f"cannot snapshot {source}: {exc}") from exc
        if signature_before != signature_after or len(data) != signature_after[2]:
            raise _InvalidCase(f"source changed while being snapshotted: {source}")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = None
        refs: list[tuple[int, str, str, str, Path]] = []
        if text is not None:
            for line_no, line in enumerate(text.splitlines(keepends=True)):
                line_body = line.rstrip("\r\n")
                parsed = _include_ref(line_body)
                if parsed:
                    prefix, ref, suffix = parsed
                    dep = _resolve_dependency(ref, source, sim_root)
                    visit(dep)
                    refs.append((line_no, prefix, ref, suffix, dep))
                elif _DEPENDENCY_DIRECTIVE.match(line_body) or _SOURCE_DIRECTIVE.match(line_body):
                    raise _InvalidCase(f"unsupported or malformed dependency directive in {source}:{line_no + 1}")
        rel = input_target(source)
        raw_path = original_root / rel
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_bytes(data)
        executable_path = executable_root / rel
        executable_path.parent.mkdir(parents=True, exist_ok=True)
        if text is None:
            executable_path.write_bytes(data)
        else:
            lines = text.splitlines(keepends=True)
            for line_no, prefix, ref, suffix, dep in refs:
                dep_exec = (executable_root / input_target(dep)).resolve()
                ending = "\n" if lines[line_no].endswith("\n") else ""
                if lines[line_no].endswith("\r\n"):
                    ending = "\r\n"
                lines[line_no] = f'{prefix}"{dep_exec}"{suffix}{ending}'
            runnable = "".join(lines)
            if source == deck_source:
                try:
                    runnable = Template(runnable).substitute(
                        {key: _format_parameter(value, key) for key, value in parameters.items()}
                    )
                except (KeyError, ValueError) as exc:
                    raise _InvalidCase(f"deck parameter substitution failed: {exc}") from exc
            executable_path.write_bytes(runnable.encode("utf-8"))
        captured[source] = (data, signature_after)
        visiting.remove(source)

    visit(deck_source)
    # Verify no unsubstituted template remains in the actual deck.
    deck_exec = executable_root / input_target(deck_source.resolve())
    if re.search(r"\$\{[^}]+\}|\$[A-Za-z_][A-Za-z0-9_]*", deck_exec.read_text(encoding="utf-8")):
        raise _InvalidCase("deck contains an unsubstituted parameter placeholder")
    entries = []
    for source, (data, signature) in sorted(captured.items(), key=lambda pair: str(pair[0])):
        try:
            if _source_signature(source) != signature:
                raise _InvalidCase(f"source changed during dependency snapshot: {source}")
        except OSError as exc:
            raise _InvalidCase(f"source disappeared during dependency snapshot: {source}: {exc}") from exc
        entries.append({
            "source": str(source),
            "snapshot": str((original_root / input_target(source)).relative_to(run_dir)),
            "sha256": hashlib.sha256(data).hexdigest(),
            "size_bytes": len(data),
        })
    return deck_exec, entries


def _base_report(case: Any) -> dict[str, Any]:
    if not isinstance(case, Mapping):
        case = {}
    return {
        "schema_version": _jsonable(case.get("schema_version")),
        "case_id": _jsonable(case.get("id")),
        "qualification": _jsonable(case.get("qualification")),
        "requirements": _jsonable(case.get("requirements", [])),
        "limitations": _jsonable(case.get("limitations", [])),
        "status": "INVALID",
        "metrics": [],
        "reasons": [],
    }


def _validate_case(case: Mapping[str, Any]) -> tuple[str, Path, dict[str, Any], list[str], list[str], list[str], str]:
    case_id = case.get("id")
    if not isinstance(case_id, str) or not _CASE_ID.fullmatch(case_id):
        raise _InvalidCase("case id must contain only lowercase letters, digits, _, . or -")
    if case.get("schema_version") != 1:
        raise _InvalidCase("schema_version must be 1")
    if not isinstance(case.get("description"), str):
        raise _InvalidCase("description must be a string")
    if not isinstance(case.get("qualification"), bool):
        raise _InvalidCase("qualification must be a boolean")
    expected_status = case.get("expected_status", "PASS")
    if expected_status not in ("PASS", "FAIL", "INVALID"):
        raise _InvalidCase(f"expected_status must be 'PASS', 'FAIL', or 'INVALID', got {expected_status!r}")
    deck = _safe_relative(case.get("deck"), "deck")
    params = case.get("parameters", {})
    if not isinstance(params, Mapping):
        raise _InvalidCase("parameters must be an object")
    for name in params:
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise _InvalidCase(f"invalid parameter name {name!r}")
    outputs = case.get("required_outputs", [])
    if not isinstance(outputs, list) or any(not isinstance(item, str) for item in outputs):
        raise _InvalidCase("required_outputs must be a list of relative paths")
    output_paths = [str(_safe_relative(item, "required output")) for item in outputs]
    reserved = {"case.json", "manifest.json", "stdout.log", "stderr.log", "result.json"}
    reserved_dirs = {"inputs", "netlist"}
    for output in map(Path, output_paths):
        if (output.as_posix() in reserved or output.parts[0] in reserved_dirs
                or any(part in reserved for part in output.parts[:-1])):
            raise _InvalidCase(f"required output collides with runner files: {str(output)!r}")
    checks = case.get("checks", [])
    if not isinstance(checks, list):
        raise _InvalidCase("checks must be a list")
    requirements = case.get("requirements", [])
    limitations = case.get("limitations", [])
    if not isinstance(requirements, list) or not all(isinstance(x, str) for x in requirements):
        raise _InvalidCase("requirements must be a list of strings")
    if not isinstance(limitations, list) or not all(isinstance(x, str) for x in limitations):
        raise _InvalidCase("limitations must be a list of strings")
    timeout = case.get("timeout_s", 60)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(float(timeout)) or timeout <= 0:
        raise _InvalidCase("timeout_s must be a positive finite number")
    return case_id, deck, dict(params), output_paths, checks, requirements, expected_status


def _check_output_files(run_dir: Path, names: list[str]) -> list[str]:
    missing: list[str] = []
    root = run_dir.resolve()
    for name in names:
        path = run_dir / name
        try:
            resolved = path.resolve(strict=True)
            resolved.relative_to(root)
        except (OSError, ValueError):
            missing.append(name)
            continue
        if not resolved.is_file() or resolved.stat().st_size == 0:
            missing.append(name)
    return missing


def _contains_control_card(run_dir: Path) -> bool:
    for path in (run_dir / "netlist").rglob("*"):
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if _CONTROL_CARD.search(text):
            return True
    return False


def _hash_runnable_files(run_dir: Path) -> list[dict[str, str]]:
    files = []
    for path in sorted((run_dir / "netlist").rglob("*")):
        if path.is_file():
            data = path.read_bytes()
            files.append({
                "path": str(path.relative_to(run_dir)),
                "sha256": hashlib.sha256(data).hexdigest(),
            })
    return files


def run_case(
    case: Mapping[str, Any],
    *,
    simulation_root: str | os.PathLike[str],
    output_root: str | os.PathLike[str],
    executable: str | os.PathLike[str] | None = None,
    timeout_s: float | None = None,
) -> dict[str, Any]:
    """Run a case in a unique directory and return its PASS/FAIL/INVALID report."""
    report = _base_report(case)
    started = time.time()
    run_dir: Path | None = None
    timeout = timeout_s
    try:
        raw_id = case.get("id") if isinstance(case, Mapping) else None
        prefix = raw_id if isinstance(raw_id, str) and _CASE_ID.fullmatch(raw_id) else "invalid"
        out_root = Path(output_root).resolve()
        out_root.mkdir(parents=True, exist_ok=True)
        run_dir = Path(tempfile.mkdtemp(prefix=f"{prefix}-", dir=out_root)).resolve()
        report["run_dir"] = str(run_dir)
        report["started_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started))
        saved_case = dict(case) if isinstance(case, Mapping) else case
        case_bytes = (json.dumps(_jsonable(saved_case), indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")
        (run_dir / "case.json").write_bytes(case_bytes)
        case_sha256 = hashlib.sha256(case_bytes).hexdigest()
        (run_dir / "manifest.json").write_text(json.dumps({
            "schema_version": 1, "case_id": prefix, "run_dir": str(run_dir),
            "case_sha256": case_sha256,
            "status": "preparing", "startup": {
                "mode": "-n", "compatibility": _COMPATIBILITY,
                "configuration_sha256": _COMPATIBILITY_SHA256,
            },
        }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (run_dir / "stdout.log").write_text("", encoding="utf-8")
        (run_dir / "stderr.log").write_text("", encoding="utf-8")
        if not isinstance(case, Mapping):
            raise _InvalidCase("case must be an object")
        case_id, deck_rel, parameters, required_outputs, checks, _, expected_status = _validate_case(case)
        case_timeout = case.get("timeout_s", 60)
        if timeout is None:
            timeout = float(case_timeout)
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(float(timeout)) or timeout <= 0:
            raise _InvalidCase("timeout_s override must be positive and finite")
        sim_root = Path(simulation_root).resolve()
        source_deck = (sim_root / deck_rel).resolve()
        if not source_deck.is_relative_to(sim_root):
            raise _InvalidCase("deck resolves outside simulation_root")
        if not source_deck.is_file():
            raise _InvalidCase(f"deck does not exist: {source_deck}")
        report["timeout_s"] = float(timeout)
        deck_exec, dependencies = _snapshot_tree(source_deck, sim_root, run_dir, parameters)
        report["dependencies"] = dependencies
        binary = os.fspath(executable) if executable is not None else "ngspice"
        resolved_binary = shutil.which(binary) if not os.path.isabs(binary) else binary
        if not resolved_binary or not Path(resolved_binary).is_file():
            for candidate in ("/opt/homebrew/bin/ngspice", "/usr/local/bin/ngspice"):
                if Path(candidate).is_file():
                    resolved_binary = candidate
                    break
        if not resolved_binary or not Path(resolved_binary).is_file():
            raise _InvalidCase(f"ngspice executable not found: {binary}")
        version_proc = subprocess.run(
            [resolved_binary, "-n", "--version"], cwd=run_dir, env=os.environ.copy(),
            capture_output=True, text=True, timeout=10.0, check=False,
        )
        version_text = (version_proc.stdout + "\n" + version_proc.stderr).strip()
        if version_proc.returncode != 0:
            raise _InvalidCase(f"could not determine ngspice version (exit {version_proc.returncode}): {version_text[-2000:]}")
        command = [str(Path(resolved_binary).resolve()), "-n", "-D", "ngbehavior=psa", "-b", str(deck_exec)]
        env = os.environ.copy()
        report["executable"] = str(Path(resolved_binary).resolve())
        report["version"] = version_text[-4000:]
        report["command"] = command
        report["cwd"] = str(run_dir)
        runnable_files = _hash_runnable_files(run_dir)
        framework_hashes = {
            name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
            for name in ("runner.py", "measurements.py")
        }
        (run_dir / "manifest.json").write_text(
            json.dumps({
                "schema_version": 1, "case_id": case_id, "run_dir": str(run_dir),
                "case_sha256": case_sha256,
                "executable": report["executable"], "version": report["version"],
                "command": command, "cwd": str(run_dir), "timeout_s": float(timeout),
                "runnable_deck": str(deck_exec.relative_to(run_dir)),
                "runnable_files": runnable_files, "launcher": None,
                "framework_sha256": framework_hashes, "python_version": sys.version,
                "startup": {"mode": "-n", "compatibility": _COMPATIBILITY,
                            "configuration_sha256": _COMPATIBILITY_SHA256},
                "dependencies": dependencies,
            }, indent=2, sort_keys=True) + "\n", encoding="utf-8",
        )
        try:
            proc = subprocess.run(command, cwd=run_dir, env=env, capture_output=True, text=True,
                                  timeout=float(timeout), check=False)
            stdout, stderr = proc.stdout, proc.stderr
            returncode = proc.returncode
            report["returncode"] = returncode
        except subprocess.TimeoutExpired as exc:
            stdout = _decode_output(exc.stdout)
            stderr = _decode_output(exc.stderr)
            (run_dir / "stdout.log").write_text(stdout[-200_000:], encoding="utf-8", errors="replace")
            (run_dir / "stderr.log").write_text(stderr[-200_000:], encoding="utf-8", errors="replace")
            report["reasons"] = [f"ngspice timed out after {float(timeout):g} seconds"]
            report["timed_out"] = True
            _finish_report(report, run_dir, started)
            return report
        (run_dir / "stdout.log").write_text(stdout, encoding="utf-8", errors="replace")
        (run_dir / "stderr.log").write_text(stderr, encoding="utf-8", errors="replace")
        combined = stdout + "\n" + stderr
        if returncode != 0:
            report["reasons"] = [f"ngspice exited with status {returncode}"]
        elif _SIMULATOR_ERRORS.search(combined):
            report["reasons"] = ["ngspice reported a simulator or convergence error"]
        elif _contains_control_card(run_dir) and not _CONTROL_DONE.search(combined):
            report["reasons"] = ["ngspice control-script run ended without its completion marker"]
        else:
            missing = _check_output_files(run_dir, required_outputs)
            if missing:
                report["reasons"] = [f"required output missing or empty: {name}" for name in missing]
            elif not checks:
                report["reasons"] = ["case has no checks"]
            else:
                try:
                    from .measurements import evaluate_case
                    evaluated = evaluate_case(case, run_dir)
                    if not isinstance(evaluated, Mapping):
                        raise TypeError("evaluate_case returned a non-object")
                    status = evaluated.get("status")
                    if status not in ("PASS", "FAIL", "INVALID"):
                        raise ValueError(f"evaluate_case returned invalid status {status!r}")
                    report.update({k: _jsonable(v) for k, v in evaluated.items() if k in ("metrics", "reasons")})
                    if status == "PASS" and not evaluated.get("metrics"):
                        status = "INVALID"
                        report["reasons"] = ["measurement evaluator returned PASS without metrics"]

                    if expected_status == "FAIL":
                        if status == "FAIL":
                            report["actual_status"] = "FAIL"
                            report["expected_status"] = "FAIL"
                            report["status"] = "PASS"
                        elif status == "PASS":
                            report["actual_status"] = "PASS"
                            report["expected_status"] = "FAIL"
                            report["status"] = "FAIL"
                            report["reasons"] = ["expected case to FAIL, but it passed all checks"]
                        else:
                            report["status"] = status
                    else:
                        report["status"] = status
                except Exception as exc:
                    report["status"] = "INVALID"
                    report["reasons"] = [f"measurement evaluation failed: {type(exc).__name__}: {exc}"]
        _finish_report(report, run_dir, started)
        return report
    except Exception as exc:
        report["status"] = "INVALID"
        report["reasons"] = [f"{type(exc).__name__}: {exc}"]
        if run_dir is not None:
            report["run_dir"] = str(run_dir)
            _finish_report(report, run_dir, started)
        return report


def _decode_output(value: bytes | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _finish_report(report: dict[str, Any], run_dir: Path, started: float) -> None:
    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    report["elapsed_s"] = round(time.time() - started, 6)
    try:
        _write_json_atomic(run_dir / "result.json", report)
    except Exception as exc:
        # Returning a result still matters if the disk becomes unwritable. The
        # run directory remains available with the logs for diagnosis.
        report["status"] = "INVALID"
        report["reasons"] = list(report.get("reasons", [])) + [f"could not write result.json atomically: {exc}"]
