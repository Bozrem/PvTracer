"""Explicit circuit descriptors for PvTracer characterization runs."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Mapping


_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_.$-]*$")
_NODE = re.compile(r"^(?:0|[A-Za-z0-9_][A-Za-z0-9_.$-]*)$")
CHANNEL_PINS = ("force_p", "force_n", "sense_p", "sense_n", "command",
                "sweep_en", "supply", "ground", "readout_v", "readout_i")
BOOSTER_PINS = ("supply", "reference", "output", "ground")


class CircuitError(ValueError):
    """Invalid circuit descriptor or pin mapping."""


@dataclass(frozen=True)
class Circuit:
    kind: str
    subckt: str
    netlist: Path
    probes: dict[str, tuple[str, str]]
    leakage_pins: dict[str, str] = field(default_factory=dict)

    @property
    def pins(self) -> tuple[str, ...]:
        return CHANNEL_PINS if self.kind == "channel" else BOOSTER_PINS

    def instance(self, nodes: Mapping[str, str], *, prefix: str = "") -> str:
        unknown = set(nodes) - set(self.pins)
        missing = set(self.pins) - set(nodes)
        if unknown or missing:
            bits = []
            if missing:
                bits.append("missing pin(s): " + ", ".join(sorted(missing)))
            if unknown:
                bits.append("unknown pin(s): " + ", ".join(sorted(unknown)))
            raise CircuitError("invalid node mapping (" + "; ".join(bits) + ")")
        ordered = []
        for pin in self.pins:
            node = nodes[pin]
            if not isinstance(node, str) or not _NODE.fullmatch(node):
                raise CircuitError(f"invalid SPICE node for {pin!r}: {node!r}")
            ordered.append(node)
        for names in self.probes.values():
            ordered.extend(prefix + name for name in names)
        ordered.extend(prefix + name for name in self.leakage_pins.values())
        return f"X{prefix}dut {' '.join(ordered)} {self.subckt}"

    def include_line(self) -> str:
        return f'.include "{self.netlist.as_posix()}"'


def load_circuit(path: str | Path) -> Circuit:
    descriptor = Path(path).expanduser().resolve()
    try:
        raw = json.loads(descriptor.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise CircuitError(f"cannot load circuit descriptor {descriptor}: {exc}") from exc
    if not isinstance(raw, dict):
        raise CircuitError("circuit descriptor must be a JSON object")
    extra = set(raw) - {"kind", "subckt", "netlist", "probes", "leakage_pins"}
    missing = {"kind", "subckt", "netlist"} - set(raw)
    if extra or missing:
        raise CircuitError(f"descriptor keys invalid; missing={sorted(missing)}, unknown={sorted(extra)}")
    kind = raw["kind"]
    if kind not in ("channel", "booster"):
        raise CircuitError("kind must be 'channel' or 'booster'")
    subckt = raw["subckt"]
    if not isinstance(subckt, str) or not _IDENT.fullmatch(subckt):
        raise CircuitError(f"invalid subckt identifier: {subckt!r}")
    rel = raw["netlist"]
    if not isinstance(rel, str) or not rel or Path(rel).is_absolute() or ".." in Path(rel).parts:
        raise CircuitError("netlist must be a non-empty relative path without '..'")
    netlist = (descriptor.parent / rel).resolve()
    if not netlist.is_file():
        raise CircuitError(f"netlist does not exist: {netlist}")
    probe_data = raw.get("probes", {})
    if not isinstance(probe_data, dict):
        raise CircuitError("probes must be an object mapping names to two node names")
    reserved = {name.casefold() for name in (*CHANNEL_PINS, *BOOSTER_PINS, "0",
                 "cell_p", "cell_n", "kelvin_p", "force_p_lead", "force_n_lead")}
    probes: dict[str, tuple[str, str]] = {}
    used: set[str] = set()
    for name, pair in probe_data.items():
        if not isinstance(name, str) or not _IDENT.fullmatch(name):
            raise CircuitError(f"invalid probe name: {name!r}")
        if not isinstance(pair, list) or len(pair) != 2 or any(not isinstance(n, str) or not _NODE.fullmatch(n) for n in pair):
            raise CircuitError(f"probe {name!r} must contain exactly two valid node identifiers")
        normalized = {node.casefold() for node in pair}
        if len(normalized) != 2 or normalized & reserved or normalized & used:
            raise CircuitError(f"probe {name!r} has duplicate or conflicting node names")
        used.update(normalized)
        probes[name] = (pair[0], pair[1])
    leakage_data = raw.get("leakage_pins", {})
    if not isinstance(leakage_data, dict):
        raise CircuitError("leakage_pins must map logical names to subcircuit pin names")
    leakage_pins = {}
    for name, pin in leakage_data.items():
        if not isinstance(name, str) or not _IDENT.fullmatch(name) or not isinstance(pin, str) or not _IDENT.fullmatch(pin):
            raise CircuitError(f"invalid leakage pin mapping: {name!r}: {pin!r}")
        if pin.casefold() in reserved or pin.casefold() in used:
            raise CircuitError(f"leakage pin {pin!r} conflicts with another fixture node")
        used.add(pin.casefold())
        leakage_pins[name] = pin
    return Circuit(kind, subckt, netlist, probes, leakage_pins)
