"""Fixture-owned harness and leakage models for SPICE decks."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
import math
from typing import Mapping


_PAIRS = ("force_p-force_n", "force_p-sense_p", "force_p-sense_n",
          "force_n-sense_p", "force_n-sense_n", "sense_p-sense_n")
_CONDUCTORS = ("force_p", "force_n", "sense_p", "sense_n")
_RAIL = re.compile(r"^(?:0|[A-Za-z_][A-Za-z0-9_.$-]*)$")


@dataclass(frozen=True)
class Harness:
    """Lumped four-wire harness. Pair keys use ``pin-pin`` conductor names."""

    force_r_ohm: tuple[float, float] = (0.30, 0.30)
    sense_r_ohm: tuple[float, float] = (0.275, 0.275)
    force_l_h: tuple[float, float] = (0.0, 0.0)
    interconductor_c_f: Mapping[str, float] = field(default_factory=dict)
    chassis_c_f: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self):
        for key, pair in (("force_r_ohm", self.force_r_ohm), ("sense_r_ohm", self.sense_r_ohm),
                          ("force_l_h", self.force_l_h)):
            if not isinstance(pair, (tuple, list)) or len(pair) != 2 or any(
                isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x < 0 for x in pair
            ):
                raise ValueError(f"{key} must contain two nonnegative values")
        if not isinstance(self.interconductor_c_f, Mapping) or not isinstance(self.chassis_c_f, Mapping):
            raise ValueError("capacitances must be mappings")
        if set(self.interconductor_c_f) - set(_PAIRS):
            raise ValueError("unknown interconductor capacitance pair")
        if set(self.chassis_c_f) - set(_CONDUCTORS):
            raise ValueError("unknown chassis capacitance conductor")
        for value in (*self.interconductor_c_f.values(), *self.chassis_c_f.values()):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                raise ValueError("capacitances must be nonnegative")


def harness_deck(harness: Harness, *, prefix: str = "", return_node: str = "force_n", ground: str = "0") -> str:
    """Return four-terminal leads and parasitics around ``V_truth`` nodes."""
    if not isinstance(prefix, str) or not _RAIL.fullmatch(return_node) or not _RAIL.fullmatch(ground):
        raise ValueError("invalid harness prefix or node")
    def node(name):
        return return_node if name == "force_n" else prefix + name

    def resistance(name, left, right, ohms):
        if ohms == 0:
            return f"V_harness_{prefix}{name} {left} {right} 0"
        return f"R_harness_{prefix}{name} {left} {right} {ohms:.12g}"

    out = [f"V_{prefix}truth {node('cell_p')} {node('kelvin_p')} 0"]
    for i, (side, cell) in enumerate((("p", "kelvin_p"), ("n", "cell_n"))):
        pin = f"force_{side}"
        inductance = harness.force_l_h[i]
        middle = node(pin + "_lead")
        out.append(resistance(pin, node(cell), middle if inductance else node(pin), harness.force_r_ohm[i]))
        if inductance:
            out.append(f"L_harness_{prefix}{pin} {middle} {node(pin)} {inductance:.12g}")
    for i, (side, cell) in enumerate((("p", "kelvin_p"), ("n", "cell_n"))):
        pin = f"sense_{side}"
        out.append(resistance(pin, node(cell), node(pin), harness.sense_r_ohm[i]))
    for pair, cap in harness.interconductor_c_f.items():
        if cap:
            a, b = pair.split("-")
            out.append(f"C_harness_{prefix}pair_{a}_{b} {node(a)} {node(b)} {cap:.12g}")
    for conductor, cap in harness.chassis_c_f.items():
        if cap:
            out.append(f"C_harness_{prefix}chassis_{conductor} {node(conductor)} {ground} {cap:.12g}")
    return "\n".join(out)


def leakage_deck(circuit, leakage, supply="supply", ground="0", prefix=""):
    """Create signed current sources or pin-to-rail resistors for exposed pins."""
    if not isinstance(leakage, Mapping):
        raise ValueError("leakage must map exposed pin names to settings")
    known = set(circuit.leakage_pins)
    unknown = set(leakage) - known
    if unknown:
        raise ValueError("unknown leakage pin(s): " + ", ".join(sorted(unknown)))
    rails = {"supply": supply, "ground": ground, "0": "0"}
    lines = []
    for i, (pin, setting) in enumerate(leakage.items()):
        if not isinstance(setting, Mapping) or set(setting) not in ({"current_a", "to"}, {"resistance_ohm", "to"}):
            raise ValueError(f"leakage for {pin!r} requires current_a or resistance_ohm and to")
        dest = setting["to"]
        if not isinstance(dest, str) or dest not in rails:
            raise ValueError(f"unknown leakage destination rail: {dest!r}")
        node = prefix + circuit.leakage_pins[pin]
        value = setting.get("current_a", setting.get("resistance_ohm"))
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or (
            "resistance_ohm" in setting and value <= 0
        ):
            raise ValueError(f"invalid leakage value for {pin!r}")
        if "current_a" in setting:
            lines.append(f"I_leak_{prefix}{i} {node} {rails[dest]} DC {value:.12g}")
        else:
            lines.append(f"R_leak_{prefix}{i} {node} {rails[dest]} {value:.12g}")
    return "\n".join(lines)
