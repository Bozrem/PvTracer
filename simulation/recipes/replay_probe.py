"""Replay a staged SPICE deck with extra internal-node vectors or diagnostic solver options."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

from simulation.characterize.provenance import NGSPICE_ARGS
from simulation.characterize.spice import check_ngspice_logs, initial_conditions_card

_VALID_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_VALID_OPT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=[^\s]+$")


def coupling_role_vectors(role: str) -> dict[str, str]:
    """Internal FET, gate-drive, and cell vectors for a coupling victim or aggressor."""
    if role not in ("victim", "aggressor"):
        raise ValueError(f"role must be 'victim' or 'aggressor', got {role!r}")
    return {
        "gate": f"v(x{role}_dut.gate,shared_ground)",
        "source": f"v(x{role}_dut.x_channel.source_int,shared_ground)",
        "swsrc": f"v(x{role}_dut.source,shared_ground)",
        "vgs": f"v(x{role}_dut.gate,x{role}_dut.x_channel.source_int)",
        "idrain": f"i(v.x{role}_dut.x_channel.v_am)",
        "pos": f"v({role}_cell_p,shared_ground)",
        "neg": f"v({role}_cell_n,shared_ground)",
        "igate": f"(v({role}_probe_servo_b)-v(x{role}_dut.gate))/100",
        "gatedrive": f"v({role}_probe_servo_b,shared_ground)",
    }


PRESETS: dict[str, dict[str, str]] = {
    "channel-fet": {
        "gate": "v(xdut.gate)",
        "source_int": "v(xdut.x_channel.source_int)",
        "sw_source": "v(xdut.source)",
        "vgs": "v(xdut.gate,xdut.x_channel.source_int)",
        "idrain": "i(v.xdut.x_channel.v_am)",
        "vmeas": "v(xdut.vmeas)",
        "imeas": "v(xdut.imeas)",
        "shunt_drop": "v(force_p)-v(xdut.drain)",
        "sense_p_drop": "v(kelvin_p)-v(sense_p)",
    },
    "channel-power": {
        "vds": "v(xdut.x_channel.drain_mos)-v(xdut.x_channel.source_int)",
        "idrain": "i(v.xdut.x_channel.v_am)",
        "fet_w": "(v(xdut.x_channel.drain_mos)-v(xdut.x_channel.source_int))*i(v.xdut.x_channel.v_am)",
        "vgs": "v(xdut.gate)-v(xdut.x_channel.source_int)",
        "vbias": "v(xdut.vbias)",
        "vset": "v(xdut.vset)",
    },
    "channel-sense": {
        "shunt_drop": "v(force_p)-v(xdut.drain)",
        "sense_p_drop": "v(kelvin_p)-v(sense_p)",
        "sense_n_drop": "v(cell_n)-v(sense_n)",
        "sense_branch_v": "v(sense_p)-v(leak_sense_amp_plus)",
        "diff_p": "v(leak_sense_amp_plus)",
        "diff_n": "v(leak_sense_amp_minus)",
        "servo_plus": "v(leak_servo_plus)",
        "servo_minus": "v(leak_servo_minus)",
        "vbias": "v(xdut.vbias)",
        "vset": "v(xdut.vset)",
        "vmeas": "v(xdut.vmeas)",
        "imeas": "v(xdut.imeas)",
    },
    "booster-q1": {
        "q1_ic": "@q.xdut.x_boost.q1[ic]",
        "q1_ib": "@q.xdut.x_boost.q1[ib]",
        "q1_vce": "v(supply)-v(xdut.x_boost.vcomp_fb)",
        "q1_vbe": "v(xdut.x_boost.q1_base)-v(xdut.x_boost.vcomp_fb)",
        "q1_w": "@q.xdut.x_boost.q1[ic]*(v(supply)-v(xdut.x_boost.vcomp_fb))+@q.xdut.x_boost.q1[ib]*(v(xdut.x_boost.q1_base)-v(xdut.x_boost.vcomp_fb))",
        "vcomp_fb": "v(xdut.x_boost.vcomp_fb)",
        "vcomp_drv": "v(xdut.x_boost.vcomp_drv)",
    },
    "coupling-victim": coupling_role_vectors("victim"),
    "coupling-aggressor": coupling_role_vectors("aggressor"),
}


def patch_deck(deck: str, *, vectors: dict[str, str] | None = None,
               options: list[str] | None = None,
               max_step_us: float | None = None,
               initial_conditions: dict[str, float] | None = None) -> str:
    """Return an updated copy of a staged SPICE deck with diagnostic probes/options."""
    vectors = vectors or {}
    options = options or []
    for name, expr in vectors.items():
        if not _VALID_NAME.fullmatch(name) or not expr.strip():
            raise ValueError(f"invalid vector {name!r}: {expr!r}")
    for opt in options:
        if not _VALID_OPT.fullmatch(opt):
            raise ValueError(f"invalid .options entry: {opt!r}")

    out = deck
    extra_cards: list[str] = []
    if options:
        extra_cards.append(".options " + " ".join(options))
    if initial_conditions is not None:
        extra_cards.append(initial_conditions_card(initial_conditions))
    if extra_cards:
        cards = "\n".join(extra_cards) + "\n"
        out, n = re.subn(r"^\.control\b", cards + ".control", out, count=1, flags=re.M)
        if n != 1:
            raise RuntimeError("could not locate .control block in run.cir")

    if max_step_us is not None:
        if max_step_us <= 0:
            raise ValueError("--max-step-us must be positive")
        step_s = max_step_us / 1e6
        def _replace_tran(match: re.Match[str]) -> str:
            stop = match.group(1)
            tail = match.group(2) or ""
            return f"tran {step_s:.12g} {stop} 0 {step_s:.12g}{tail}"
        out, n = re.subn(r"^tran\s+\S+\s+(\S+)\s+\S+\s+\S+(.*)$", _replace_tran, out, count=1, flags=re.M)
        if n != 1:
            raise RuntimeError("could not locate tran command in run.cir")

    if initial_conditions is not None:
        out, n = re.subn(
            r"^(tran\b[^\r\n]*?)\s*$",
            lambda m: m.group(1) if re.search(r"\buic$", m.group(1), re.I) else m.group(1) + " uic",
            out,
            count=1,
            flags=re.M,
        )
        if n != 1:
            raise RuntimeError("could not locate tran command for uic")

    if vectors:
        lets = "\n".join(f"let {k} = real({expr})" for k, expr in vectors.items())
        out, n = re.subn(
            r"^wrdata\s+(.*)$",
            lambda m: f"{lets}\nwrdata {m.group(1)} " + " ".join(vectors),
            out,
            count=1,
            flags=re.M,
        )
        if n != 1:
            raise RuntimeError("could not locate wrdata line in run.cir")
    return out


def replay_probe(source_dir: Path, output_dir: Path, *,
                 presets: list[str] | None = None,
                 vectors: dict[str, str] | None = None,
                 options: list[str] | None = None,
                 max_step_us: float | None = None,
                 uic_file: Path | None = None,
                 timeout_s: float = 60.0) -> dict:
    """Copy a staged run directory into `output_dir`, patch `run.cir`, and execute ngspice."""
    source = Path(source_dir).resolve()
    deck_path = source / "run.cir"
    if not deck_path.is_file():
        raise FileNotFoundError(f"missing run.cir in {source}")
    out = Path(output_dir).resolve()
    for artifact in (out / "run.cir", out / "waveform.dat", out / "probe.json"):
        if artifact.exists():
            raise FileExistsError(f"refusing to overwrite existing artifact: {artifact}")
    out.mkdir(parents=True, exist_ok=True)
    deps = source / "dependencies"
    if deps.is_dir():
        shutil.copytree(deps, out / "dependencies", dirs_exist_ok=True)

    merged: dict[str, str] = {}
    for preset in presets or []:
        if preset not in PRESETS:
            raise ValueError(f"unknown preset {preset!r}; available: {', '.join(PRESETS)}")
        merged.update(PRESETS[preset])
    if vectors:
        merged.update(vectors)

    ic_map = json.loads(Path(uic_file).read_text(encoding="utf-8")) if uic_file else None
    patched = patch_deck(
        deck_path.read_text(encoding="utf-8"),
        vectors=merged,
        options=options,
        max_step_us=max_step_us,
        initial_conditions=ic_map,
    )
    (out / "run.cir").write_text(patched, encoding="utf-8")

    ngspice = shutil.which("ngspice")
    if not ngspice:
        raise RuntimeError("ngspice executable was not found on PATH")
    proc = subprocess.run([ngspice, *NGSPICE_ARGS, "run.cir"], cwd=out,
                          capture_output=True, text=True, timeout=timeout_s, check=False)
    (out / "stdout.log").write_text(proc.stdout, encoding="utf-8")
    (out / "stderr.log").write_text(proc.stderr, encoding="utf-8")
    error = check_ngspice_logs(proc.returncode, proc.stdout, proc.stderr)
    if error is None and not (out / "waveform.dat").is_file():
        error = "ngspice did not produce waveform.dat"
    meta = {
        "source_dir": str(source),
        "presets": list(presets or []),
        "added_vectors": merged,
        "options": list(options or []),
        "max_step_us": max_step_us,
        "uic_file": str(Path(uic_file).resolve()) if uic_file else None,
        "returncode": proc.returncode,
        "error": error,
    }
    (out / "probe.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def _parse_vectors(items: list[str]) -> dict[str, str]:
    out = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"expected NAME=EXPR, got {item!r}")
        name, expr = item.split("=", 1)
        out[name.strip()] = expr.strip()
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path, help="staged scenario directory containing run.cir")
    parser.add_argument("output", type=Path, help="fresh output directory for replayed probe")
    parser.add_argument("--preset", action="append", choices=sorted(PRESETS), default=[],
                        help="add a named bundle of internal node vectors")
    parser.add_argument("--vector", action="append", default=[], metavar="NAME=EXPR",
                        help="extra ngspice vector expression to compute and save")
    parser.add_argument("--option", action="append", default=[], metavar="KEY=VALUE",
                        help="diagnostic .options override (e.g. gmin=1e-10, method=trap)")
    parser.add_argument("--max-step-us", type=float, help="override transient maximum timestep")
    parser.add_argument("--uic", type=Path, help="apply .ic voltages from JSON and transient uic")
    parser.add_argument("--timeout-s", type=float, default=60.0)
    args = parser.parse_args(argv)
    meta = replay_probe(
        args.run_dir, args.output,
        presets=args.preset,
        vectors=_parse_vectors(args.vector),
        options=args.option,
        max_step_us=args.max_step_us,
        uic_file=args.uic,
        timeout_s=args.timeout_s,
    )
    if meta["error"]:
        print(f"Probe error: {meta['error']}", file=sys.stderr)
    print(f"Probed waveform: {args.output.resolve() / 'waveform.dat'} (exit {meta['returncode']})")
    return meta["returncode"] or (1 if meta["error"] else 0)


if __name__ == "__main__":
    raise SystemExit(main())
