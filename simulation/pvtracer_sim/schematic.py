"""Scoped, fresh KiCad-to-SPICE channel comparison.

This checks the implemented channel subset, not PCB/package correctness or ERC.
Test instrumentation and model substitutions are explicit below.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET


PASSIVES = {
    "R100_FORCE": ("R", 0, (1, 4)),
    **{f"R{100+n}": ("R", n, (1, 2)) for n in range(1, 10)},
    "R210": ("R", 10, (1, 2)), "R211": ("R", 11, (1, 2)),
    "R_SOURCE": ("R", 12, (1, 2)),
    "R_Z": ("R", 13, (1, 2)),
    "R_Z_PLUS": ("R", 14, (1, 2)),
    "C100": ("C", 0, (1, 2)), "C104": ("C", 4, (1, 2)), "C105": ("C", 5, (1, 2)),
    "C_PLUS": ("C", 6, (1, 2)),
}
LIMITATIONS = [
    "Scoped channel comparison only; booster, readout, references, PCB and ERC are not certified by this audit.",
    "Gate ARM links are assumed fitted for simulation; the schematic has removable links.",
    "V_AM and V_TEST are explicit test-only zero-DC series sources; their nodes map across the physical connection.",
    "Unstuffed parallel resistors are represented by 1e15 ohms, not physical populated components.",
    "OPAx333 is a macro-model for OPA2333; DMN2024 is provisional macro-model for physical DMN2024UFDF-7.",
    "Return switches use a simplified behavioral model; pin connectivity is checked but model fidelity is not established.",
    "INA190, decoupling, debug/test points and shunt sense-terminal resistance are outside this channel model.",
]


def number(token: str, parameters: dict | None = None) -> float:
    token = token.strip()
    if token.startswith("{") and token.endswith("}"):
        if parameters is None or token[1:-1] not in parameters:
            raise ValueError(f"unresolved circuit parameter {token}")
        value = float(parameters[token[1:-1]])
    else:
        # KiCad annotations follow whitespace; decimal markers such as 2n2 are accepted.
        text = token.split()[0]
        embedded = re.fullmatch(r"([+-]?\d+)([RrKkMmUuNnPp])(\d+)", text)
        if embedded:
            a, suffix, b = embedded.groups()
            text = f"{a}.{b}{suffix}"
        match = re.fullmatch(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)([A-Za-z]*)", text)
        if not match:
            raise ValueError(f"unsupported component value {token!r}")
        scale = {"": 1, "r": 1, "ohm": 1, "k": 1e3, "meg": 1e6,
                 "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15}
        value = float(match[1]) * scale[match[2].lower()]
    if not math.isfinite(value):
        raise ValueError("nonfinite circuit value")
    return value


def channel_elements(path: Path) -> dict[str, list[str]]:
    elements = {}
    inside = False
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if line.lower().startswith(".subckt pvtracer_channel "):
            inside = True
        elif inside and line.lower().startswith(".ends"):
            inside = False
        elif inside and line and not line.startswith(("*", ".", "+")):
            tokens = line.split()
            if tokens[0] in elements:
                raise ValueError(f"duplicate element {tokens[0]}")
            elements[tokens[0]] = tokens
    if not elements:
        raise ValueError("PVTRACER_CHANNEL subcircuit not found")
    allowed = set(PASSIVES) | {"X_U100A", "X_U100B", "X_Q100", "V_AM", "V_TEST", "R109", "S_NC", "S_NO"}
    if set(elements) != allowed:
        raise ValueError(f"unmapped/missing channel elements: {sorted(set(elements) ^ allowed)}")
    return elements


def compare_channel(circuit: Path, netlist: Path, parameters: dict, suffix: str) -> dict:
    elements = channel_elements(circuit)
    root = ET.parse(netlist).getroot()
    values = {}
    for component in root.findall("./components/comp"):
        ref = component.get("ref")
        if not ref or ref in values:
            raise ValueError(f"missing or duplicate schematic component reference {ref!r}")
        values[ref] = component.findtext("value", "")
    pins = {}
    for net in root.findall("./nets/net"):
        for node in net.findall("node"):
            key = (node.get("ref"), node.get("pin"))
            if key in pins:
                raise ValueError(f"duplicate physical pin {key}")
            pins[key] = net.get("name", "").rsplit("/", 1)[-1]
    offset = {"P": 100, "T": 200}[suffix]
    node_map = {"0": "GND", "3V3": "3V3_A", "VCOMP": "VCOMP", "VBIAS": "VBIAS",
                "SERVO_OUT": f"CV_OUT_{suffix}", "GATE_INJ": f"GATE_DRIVE_{suffix}",
                "DRAIN_MOS": f"DRAIN_{suffix}", "SOURCE_INT": f"SOURCE_INT_{suffix}",
                "SERVO_FB": f"CV_INT_N_{suffix}" if suffix == "P" else f"CV_MINUS_{suffix}",
                "CV_PLUS_FB": f"CV_INT_P_{suffix}" if suffix == "P" else "VBIAS"}
    for key in ("FORCE_P", "SENSE_P", "SENSE_N", "VSET", "SWEEP_EN", "VMEAS", "GATE", "SOURCE", "DRAIN", "DIFF_P", "DIFF_N", "CV_PLUS", "CV_MINUS"):
        node_map[key] = f"{key}_{suffix}"
    failures = []
    checked = []
    def pin(ref, physical_pin, spice_node):
        expected = node_map.get(spice_node)
        actual = pins.get((ref, str(physical_pin)))
        if expected is None or actual != expected:
            failures.append(f"{ref}.{physical_pin}: SPICE {spice_node} maps to {expected!r}, schematic has {actual!r}")
    for element, (prefix, delta, physical_pins) in PASSIVES.items():
        tokens = elements[element]
        ref = f"{prefix}{offset+delta}"
        if len(tokens) != 4:
            failures.append(f"{element}: unsupported passive expression")
            continue
        wanted = number(tokens[3], parameters)
        actual = values.get(ref, "")
        if actual.startswith("DNP"):
            if wanted != 1e15:
                failures.append(f"{ref}: DNP requires documented 1e15-ohm approximation, got {wanted}")
        elif suffix == "T" and element in ("R_Z", "R_Z_PLUS") and wanted <= 1e-9:
            # Symmetrical lead-lag damping resistors are bypassed in the direct-integrator Tandem channel
            continue
        else:
            try:
                if not math.isclose(wanted, number(actual), rel_tol=1e-9, abs_tol=1e-18):
                    failures.append(f"{ref}: SPICE {wanted:g}, schematic {actual}")
            except (ValueError, KeyError, IndexError):
                failures.append(f"{ref}: missing/unsupported schematic value {actual!r}")
        for p, n in zip(physical_pins, tokens[1:3]):
            pin(ref, p, n)
        checked.append(ref)
    for element, ref, physical_pins, model in (
        ("X_U100A", f"U{offset}", (3, 2, 8, 4, 1), "OPAx333"),
        ("X_U100B", f"U{offset}", (5, 6, 8, 4, 7), "OPAx333"),
        ("X_Q100", f"Q{offset}", (3, 1, 2), "DMN2024"),
    ):
        tokens = elements[element]
        if len(tokens) != len(physical_pins)+2 or tokens[-1] != model:
            failures.append(f"{element}: model/pin-order mapping changed")
            continue
        for p, n in zip(physical_pins, tokens[1:-1]):
            pin(ref, p, n)
    if not values.get(f"U{offset}", "").startswith("OPA2333"):
        failures.append(f"U{offset}: physical amplifier family changed")
    if not values.get(f"U{offset+2}", "").startswith("TS5A3159"):
        failures.append(f"U{offset+2}: physical return-switch family changed")
    # The behavioral switch's ground throw corresponds to the separate sweep-return net.
    expected_switches = {"S_NC": ["SOURCE", "VCOMP", "SWEEP_EN", "0", "SW_NC"],
                         "S_NO": ["SOURCE", "0", "SWEEP_EN", "0", "SW_NO"]}
    for name, expected in expected_switches.items():
        if elements[name][1:] != expected:
            failures.append(f"{name}: return switch connectivity changed")
    for p, n in ((3, "VCOMP"), (4, "SOURCE"), (5, "3V3"), (6, "SWEEP_EN"), (2, "0")):
        pin(f"U{offset+2}", p, n)
    if pins.get((f"U{offset+2}", "1")) != "GND_SWEEP":
        failures.append(f"U{offset+2}.1: sweep ground must be GND_SWEEP")
    if elements["V_AM"][1:] != ["DRAIN", "DRAIN_MOS", "DC", "0"]:
        failures.append("V_AM is not the declared zero-DC ammeter")
    if elements["V_TEST"][1:] != ["SERVO_OUT", "GATE_INJ", "DC", "0", "AC", "{VAC_INJ}"]:
        failures.append("V_TEST is not the declared zero-DC loop injection source")
    return {"channel": suffix, "status": "FAIL" if failures else "PASS", "failures": failures,
            "checked_passives": checked}


def audit_schematic(simulation_root: Path, output_root: Path, executable=None) -> dict:
    run = Path(tempfile.mkdtemp(prefix="schematic-", dir=_mkdir(output_root))).resolve()
    report = {"schema_version": 1, "status": "INVALID", "qualification_status": "NOT_ASSESSED",
              "scope": "Shared channel passive values and mapped pin connectivity", "run_dir": str(run),
              "limitations": LIMITATIONS, "channels": [], "reasons": []}
    try:
        hardware = simulation_root.parent / "hardware"
        binary = executable or shutil.which("kicad-cli") or "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
        binary = shutil.which(str(binary)) or str(Path(binary).resolve())
        version = subprocess.run([binary, "version"], capture_output=True, text=True, timeout=10, check=True)
        report["executable"] = binary
        report["version"] = version.stdout.strip()
        # Snapshot schematic sources before export to avoid changes during a multi-agent audit.
        inputs = run / "inputs"
        inputs.mkdir()
        hashes = {}
        for source in sorted(hardware.glob("*.kicad_sch")):
            data = source.read_bytes()
            (inputs / source.name).write_bytes(data)
            hashes[source.name] = hashlib.sha256(data).hexdigest()
        circuit = simulation_root / "circuits/channel.cir"
        profile_path = simulation_root / "config/channels.json"
        for source in (circuit, profile_path):
            data = source.read_bytes()
            (inputs / source.name).write_bytes(data)
            hashes[str(source.relative_to(simulation_root))] = hashlib.sha256(data).hexdigest()
        report["source_hashes"] = hashes
        target = run / "netlist.xml"
        command = [binary, "sch", "export", "netlist", "--format", "kicadxml", str(inputs / "PvTracer_RevA.kicad_sch"), "-o", str(target)]
        report["command"] = command
        proc = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)
        (run / "stdout.log").write_text(proc.stdout)
        (run / "stderr.log").write_text(proc.stderr)
        if proc.returncode != 0 or not target.is_file():
            raise ValueError(f"fresh KiCad export failed (exit {proc.returncode}); no prior netlist is reused")
        profiles = json.loads((inputs / "channels.json").read_text())["profiles"]
        for profile, suffix in (("perovskite", "P"), ("tandem", "T")):
            report["channels"].append(compare_channel(inputs / "channel.cir", target, profiles[profile]["parameters"], suffix))
        report["status"] = "FAIL" if any(x["status"] == "FAIL" for x in report["channels"]) else "PASS"
    except (OSError, ValueError, KeyError, ET.ParseError, subprocess.SubprocessError) as exc:
        report["reasons"].append(f"{type(exc).__name__}: {exc}")
    (run / "result.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return report


def _mkdir(path: Path) -> Path:
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    return path
