"""Content based provenance for characterization runs."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess


ROOT = Path(__file__).resolve().parents[2]
FRAMEWORK_VERSION = "1.2.0"
NGSPICE_ARGS = ("-n", "-D", "ngbehavior=psa", "-b")
NGSPICE_TIMEOUT_S = 30


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_identity(path: Path) -> dict[str, str]:
    """Return a stable, JSON-ready file identity for descriptors or fixture data."""
    path = Path(path).expanduser().resolve()
    return {"path": str(path), "sha256": sha256_file(path)}


def _runtime_files() -> list[Path]:
    # Python characterization logic plus the fixture/model/reference data that
    # define the experiment. Unit tests and candidate circuits are excluded.
    roots = (ROOT / "simulation/characterize", ROOT / "simulation/subcircuits",
             ROOT / "simulation/models")
    return sorted({path for base in roots for path in base.rglob("*")
                   if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
                   and not (path.name.startswith("test_") and path.suffix == ".py")}
                  | {ROOT / "cell-ranges.json"})


def simulator_identity(executable: str | None) -> dict:
    if executable is None:
        return {"executable": None, "version": None}
    try:
        result = subprocess.run([executable, "--version"], capture_output=True, text=True,
                                timeout=5, check=False)
        output = (result.stdout + "\n" + result.stderr).strip()
        return {"executable": executable, "version": output[:2000] or None}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"executable": executable, "version": None, "version_error": str(exc)}


def run_metadata(descriptor: Path) -> dict:
    """Return JSON-safe run provenance, fingerprinting runtime and fixture bytes."""
    from .circuit import load_circuit
    from .spice import collect_dependencies, numerical_settings
    descriptor = Path(descriptor).expanduser().resolve()
    runtime = {str(path.relative_to(ROOT)): sha256_file(path) for path in _runtime_files()}
    canonical = json.dumps(runtime, sort_keys=True, separators=(",", ":")).encode()
    fingerprint = hashlib.sha256(canonical).hexdigest()
    circuit = load_circuit(descriptor)
    deps = collect_dependencies(circuit.netlist)
    circuit_files = {}
    for dep, digest in deps.items():
        if dep.is_relative_to(ROOT):
            key = dep.relative_to(ROOT).as_posix()
        elif dep.is_relative_to(descriptor.parent):
            key = dep.relative_to(descriptor.parent).as_posix()
        else:
            key = str(dep)
        circuit_files[key] = digest
    circuit_canonical = json.dumps(circuit_files, sort_keys=True, separators=(",", ":")).encode()
    return {
        "framework_version": FRAMEWORK_VERSION,
        "framework_fingerprint": fingerprint,
        "runtime_files": runtime,
        "descriptor": file_identity(descriptor),
        "circuit_fingerprint": hashlib.sha256(circuit_canonical).hexdigest(),
        "circuit_files": circuit_files,
        "simulator": simulator_identity(shutil.which("ngspice")),
        "simulator_settings": {"arguments": NGSPICE_ARGS, **numerical_settings()},
    }
