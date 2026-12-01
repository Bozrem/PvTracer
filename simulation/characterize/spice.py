"""Small isolated ngspice runner for circuit characterization."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar, copy_context
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import time

from .provenance import NGSPICE_ARGS, NGSPICE_TIMEOUT_S, sha256_file, simulator_identity


# Per-invocation numerical controls; fixture/measurement definitions are unchanged.
NUMERICS = ContextVar("spice_numerics", default={})


def numerical_settings():
    return {"timeout_s": NGSPICE_TIMEOUT_S, **NUMERICS.get()}


def run_parallel(fn, items, max_workers: int = 1):
    """Run ``fn(item)`` across up to ``max_workers`` threads, preserving context and order."""
    batch = list(items)
    if max_workers <= 1 or len(batch) <= 1:
        return [fn(item) for item in batch]
    with ThreadPoolExecutor(max_workers=min(max_workers, len(batch))) as pool:
        futures = [pool.submit(copy_context().run, fn, item) for item in batch]
        return [future.result() for future in futures]


class SpiceError(RuntimeError):
    """SPICE process failure or invalid numeric output."""


_REF = re.compile(r"^(\s*\.(?:include|inc|lib)\s+)(?:\"([^\"]+)\"|'([^']+)'|([^\s]+))(.*)$", re.I)
_SOURCE = re.compile(r"^(\s*source\s+)(?:\"([^\"]+)\"|'([^']+)'|([^\s]+))(.*)$", re.I)
_VALID_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def initial_conditions_card(voltages):
    """Validate and serialize explicit transient initial node voltages."""
    if not isinstance(voltages, dict) or not voltages:
        raise ValueError("initial conditions must be a nonempty JSON object")
    lines = []
    seen = set()
    for node, voltage in voltages.items():
        if (not isinstance(node, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.+-]*", node)
                or node.lower() in {"0", "gnd"}):
            raise ValueError(f"invalid initial-condition node name: {node!r}")
        key = node.lower()
        if key in seen:
            raise ValueError(f"duplicate initial-condition node: {node!r}")
        seen.add(key)
        try:
            valid = type(voltage) in (int, float) and math.isfinite(voltage)
        except OverflowError:
            valid = False
        if not valid:
            raise ValueError(f"initial-condition voltage for {node!r} must be a finite number")
        lines.append(f".ic v({node})={voltage:.12g}")
    return "\n".join(lines)


def _resolve_include_ref(content: str, base_dir: Path) -> tuple[str, str, str, Path] | None:
    match = _REF.match(content) or _SOURCE.match(content)
    if not match:
        return None
    groups = match.groups()
    prefix = groups[0]
    ref = next(g for g in groups[1:4] if g is not None)
    suffix = groups[4]
    candidate = Path(ref)
    if not candidate.is_absolute():
        candidate = base_dir / candidate
    candidate = candidate.resolve()
    if not candidate.is_file():
        raise SpiceError(f"missing circuit dependency {ref!r} referenced from {base_dir}")
    return prefix, ref, suffix, candidate


def _rewrite_includes(text: str, source_dir: Path, work: Path, cache: dict[Path, Path], stack: set[Path],
                      inputs: dict[Path, str] | None = None,
                      global_includes: set[Path] | None = None) -> str:
    """Copy include trees and rewrite references, preserving all source bytes otherwise."""
    result: list[str] = []
    depth = 0
    for line in text.splitlines(keepends=True):
        ending = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else "\r" if line.endswith("\r") else ""
        content = line[:-len(ending)] if ending else line
        directive = content.lstrip().split(maxsplit=1)[0].casefold() if content.strip() else ""
        if directive in {".subckt", ".control"}:
            depth += 1
        elif directive in {".ends", ".endc"}:
            depth = max(0, depth - 1)
        parsed = _resolve_include_ref(content, source_dir)
        if not parsed:
            result.append(line)
            continue
        prefix, _, suffix, candidate = parsed
        if candidate in stack:
            raise SpiceError(f"cyclic circuit dependency: {candidate}")
        # Multiple adapters can include the same global model definitions.
        # Local includes and .lib section selections have their own scope.
        shared = global_includes if depth == 0 and directive in {".include", ".inc"} else None
        if shared is not None:
            if candidate in shared:
                continue
            shared.add(candidate)
        copied = cache.get(candidate)
        if copied is None:
            try:
                data = candidate.read_bytes()
            except OSError as exc:
                raise SpiceError(f"cannot read circuit dependency {candidate}: {exc}") from exc
            if inputs is not None:
                inputs[candidate] = hashlib.sha256(data).hexdigest()
            key = f"{len(cache) + 1:04d}"
            copied = work / "dependencies" / key / candidate.name
            copied.parent.mkdir(parents=True, exist_ok=True)
            cache[candidate] = copied
            if candidate not in stack:
                stack.add(candidate)
                try:
                    decoded = data.decode("utf-8")
                    data = _rewrite_includes(decoded, candidate.parent, work, cache, stack,
                                             inputs, shared).encode("utf-8")
                except UnicodeDecodeError:
                    pass
                finally:
                    stack.remove(candidate)
            copied.write_bytes(data)
        # ngspice runs from the deck directory. Keep its staged inputs portable.
        reference = copied.relative_to(work).as_posix()
        result.append(f'{prefix}"{reference}"{suffix}{ending}')
    return "".join(result)


def collect_dependencies(entry_file: Path) -> dict[Path, str]:
    """Return ``{resolved_path: sha256}`` for ``entry_file`` and its transitive includes."""
    entry = Path(entry_file).expanduser().resolve()
    if not entry.is_file():
        raise SpiceError(f"missing circuit file: {entry}")
    collected: dict[Path, str] = {}
    stack: set[Path] = set()

    def walk(path: Path) -> None:
        if path in stack:
            raise SpiceError(f"cyclic circuit dependency: {path}")
        if path in collected:
            return
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise SpiceError(f"cannot read circuit dependency {path}: {exc}") from exc
        collected[path] = hashlib.sha256(data).hexdigest()
        stack.add(path)
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            stack.remove(path)
            return
        try:
            for line in text.splitlines():
                parsed = _resolve_include_ref(line, path.parent)
                if parsed:
                    walk(parsed[3])
        finally:
            stack.remove(path)

    walk(entry)
    return collected


def check_ngspice_logs(returncode: int, stdout: str, stderr: str) -> str | None:
    """Return a diagnostic message if ngspice exited nonzero or logged a solver/deck error."""
    log = stdout + "\n" + stderr
    ignored_ic_nodes = re.findall(
        r"^\s*warning\s*:\s*IC on non-existent node\s*-\s*([^,\r\n]+),\s*ignored\b",
        log, flags=re.I | re.M,
    )
    if ignored_ic_nodes:
        return ("ngspice ignored initial conditions for missing nodes: "
                + ", ".join(node.strip() for node in ignored_ic_nodes))
    if returncode != 0:
        return f"ngspice exited with status {returncode}; see stdout.log and stderr.log"
    if re.search(r"(?im)(?:^\s*(?:Error:|Fatal error|doAnalyses:.*(?:failed|aborted)|run simulation\(s\) aborted)|"
                 r"transient solution failed|timestep too small|no such vector|cannot open|can't open|failed to open)", log):
        return "ngspice reported a simulation error; see logs"
    return None


def _parse_wrdata(path: Path, names: list[str] | None, scale_name: str | None) -> dict[str, list[float]]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise SpiceError(f"ngspice did not produce {path.name}: {exc}") from exc
    if len(lines) < 2:
        raise SpiceError(f"ngspice output {path.name} is empty or truncated")
    headers = lines[0].split()
    if len(headers) < 2 or len(set(headers)) != len(headers):
        raise SpiceError(f"malformed {path.name} header: {lines[0]!r}")
    if names is not None:
        if len(headers) != len(names) + 1:
            raise SpiceError(f"malformed {path.name} header: {lines[0]!r}")
        if headers[1:] != names:
            raise SpiceError(f"unexpected {path.name} columns: {headers[1:]!r}, expected {names!r}")
    columns: list[list[float]] = [[] for _ in headers]
    for rowno, line in enumerate(lines[1:], start=2):
        cells = line.split()
        if len(cells) != len(headers):
            raise SpiceError(f"malformed {path.name} row {rowno}: expected {len(headers)} values")
        try:
            values = [float(cell) for cell in cells]
        except ValueError as exc:
            raise SpiceError(f"non-numeric value in {path.name} row {rowno}") from exc
        if not all(math.isfinite(v) for v in values):
            raise SpiceError(f"non-finite value in {path.name} row {rowno}")
        for col, value in zip(columns, values):
            col.append(value)
    if not columns[0]:
        raise SpiceError(f"ngspice output {path.name} contains no data rows")
    if len(columns[0]) > 1 and any(b <= a for a, b in zip(columns[0], columns[0][1:])):
        raise SpiceError(f"{path.name} scale is not strictly increasing")
    col_names = names if names is not None else headers[1:]
    result = {name: columns[i + 1] for i, name in enumerate(col_names)}
    if scale_name:
        result[scale_name] = columns[0]
    elif names is None:
        result[headers[0]] = columns[0]
    return result


def read_wrdata(path: Path, *, scale_name: str | None = None) -> dict[str, list[float]]:
    """Parse an arbitrary ngspice ``wrdata`` file into validated real-valued vectors."""
    return _parse_wrdata(Path(path), None, scale_name)


def run_spice(body: str, analysis: str, vectors: dict[str, str], directory: Path, *,
              timeout_s: float | None = None,
              deduplicate_includes: bool = False) -> dict[str, list[float]]:
    """Run a control-mode analysis and return named real-valued vectors.

    ``body`` contains ordinary deck statements (including .include/.subckt as
    needed), ``analysis`` is a ngspice control command such as ``tran ...`` or
    ``ac ...`` and ``vectors`` maps output names to ngspice expressions.
    The caller owns and creates ``directory``; every artifact remains there.
    """
    if not isinstance(body, str) or not isinstance(analysis, str) or not analysis.strip():
        raise SpiceError("body and a non-empty analysis command are required")
    if not vectors or any(not _VALID_NAME.fullmatch(k) or not isinstance(v, str) or not v.strip() for k, v in vectors.items()):
        raise SpiceError("vectors must map valid output identifiers to non-empty expressions")
    settings = numerical_settings()
    if timeout_s is None:
        timeout_s = settings["timeout_s"]
    overrides = {k: settings[k] for k in ("abstol", "vntol") if k in settings}
    if overrides:
        body = body.rstrip() + "\n.options " + " ".join(f"{k}={v:.12g}" for k, v in overrides.items()) + "\n"
    directory = Path(directory).expanduser().resolve()
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise SpiceError(f"cannot create run directory {directory}: {exc}") from exc
    if not directory.is_dir():
        raise SpiceError(f"run directory is not a directory: {directory}")
    deck_path, out_path = directory / "run.cir", directory / "waveform.dat"
    for artifact in (deck_path, out_path, directory / "stdout.log", directory / "stderr.log",
                     directory / "inputs.json"):
        if artifact.exists():
            raise SpiceError(f"refusing to reuse stale run artifact: {artifact}")
    dependencies: dict[Path, str] = {}
    staged_copies: dict[Path, Path] = {}
    shared = set() if deduplicate_includes else None
    rewritten = _rewrite_includes(body, directory, directory, staged_copies, set(),
                                  dependencies, shared)
    statements = "\n".join(f"let {name} = real({expr})" for name, expr in vectors.items())
    deck = ("PvTracer characterization\n" + rewritten.rstrip() + "\n.control\nset wr_vecnames\nset wr_singlescale\n"
            "set numdgt=15\n" + analysis.strip() + "\n" + statements +
            f"\nwrdata {out_path.name} " + " ".join(vectors) + "\nquit\n.endc\n.end\n")
    deck_path.write_text(deck, encoding="utf-8")
    executable = shutil.which("ngspice")
    arguments = [*NGSPICE_ARGS, deck_path.name]
    staged = []
    for source, digest in sorted(dependencies.items(), key=lambda item: str(item[0])):
        copied = staged_copies.get(source)
        staged.append({"path": str(source), "sha256": digest,
                       "staged_path": str(copied.relative_to(directory)) if copied else None,
                       "staged_sha256": sha256_file(copied) if copied else None})
    inputs_record = {"schema_version": 1, "deck": {"path": deck_path.name,
                     "sha256": sha256_file(deck_path)}, "dependencies": staged,
                    "simulator": simulator_identity(executable),
                    "settings": {"arguments": arguments, "timeout_s": timeout_s, **overrides}}
    (directory / "inputs.json").write_text(json.dumps(inputs_record, indent=2) + "\n", encoding="utf-8")
    if not executable:
        raise SpiceError("ngspice executable was not found on PATH")
    started = time.monotonic()
    try:
        process = subprocess.run([executable, *arguments], cwd=directory,
                                 capture_output=True, text=True, timeout=timeout_s, check=False)
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        (directory / "stdout.log").write_text(stdout, encoding="utf-8")
        (directory / "stderr.log").write_text(stderr, encoding="utf-8")
        raise SpiceError(f"ngspice timed out after {timeout_s:g}s") from exc
    except OSError as exc:
        raise SpiceError(f"could not start ngspice: {exc}") from exc
    (directory / "stdout.log").write_text(process.stdout, encoding="utf-8")
    (directory / "stderr.log").write_text(process.stderr, encoding="utf-8")
    error = check_ngspice_logs(process.returncode, process.stdout, process.stderr)
    if error is not None:
        raise SpiceError(error)
    try:
        command = analysis.lstrip().split(None, 1)[0].casefold()
        scale_name = "time" if command in {"tran", "transient"} else "frequency" if command in {"ac", "sp"} else None
        return _parse_wrdata(out_path, list(vectors), scale_name)
    except SpiceError as exc:
        raise SpiceError(f"invalid ngspice output after {time.monotonic()-started:.2f}s: {exc}") from exc
