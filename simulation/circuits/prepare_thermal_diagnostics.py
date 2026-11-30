"""Prepare diagnostic channel adapters and leakage fixtures for the thermal review."""

import argparse
import json
from pathlib import Path
import re


CIRCUITS = Path(__file__).resolve().parent
FEEDBACK_OHM = {"perovskite": 698_000, "silicon": 174_000, "tandem": 174_000}


def lower_sense_impedance(source, feedback_ohm):
    """Divide the active sense resistances by five and keep the feedback RC."""
    def rescale(match):
        name, literal = match.groups()
        value = float(literal)
        if name.startswith("RFB") and value >= 1e15:
            return match[0]  # An effectively open parallel branch.
        value = value * 5 if name == "CDIFF" else value / 5
        return f"{name}={value:.12g}"

    changed = re.sub(r"\b(RDIFF_IN|RFB|RFB_PAR|RFB_P_PAR|RFB_N_PAR|CDIFF)=([\d.e+-]+)",
                     rescale, source)
    # The voltage ratio is unchanged. The bypass estimate uses the new resistance.
    bypass = f"499000+{feedback_ohm}"
    return changed.replace(f"/({bypass})", f"/(({bypass})/5)")


def prepare(output):
    output.mkdir(parents=True, exist_ok=True)
    monitor = output / "linear_ina190.cir"
    monitor.write_text("""* Diagnostic 200 V/V output; no INA190 temperature or acquisition behavior.
.subckt INA190A4 plus minus out ref en supply ground
E_IREAD out ref plus minus 200
.ends INA190A4
""")

    def include(match):
        path = (CIRCUITS / match[1]).resolve()
        return f'.include "{monitor if path.name == "ina190a4.lib" else path}"'

    for profile, feedback_ohm in FEEDBACK_OHM.items():
        adapter = json.loads((CIRCUITS / f"{profile}.json").read_text())
        source = (CIRCUITS / adapter["netlist"]).read_text()
        source = re.sub(r'^\.include "([^"]+)"', include, source, flags=re.M)
        for scale in (1, 5):
            name = f"{profile}-linear-{scale}"
            netlist = source if scale == 1 else lower_sense_impedance(source, feedback_ohm)
            adapter["netlist"] = f"{name}.cir"
            (output / adapter["netlist"]).write_text(netlist)
            (output / f"{name}.json").write_text(json.dumps(adapter, indent=2) + "\n")

    for sign, name in ((1, "positive"), (-1, "negative")):
        fixture = {"leakage": {
            "sense_amp_plus": {"current_a": -sign * 1e-9, "to": "ground"},
            "sense_amp_minus": {"current_a": sign * 1e-9, "to": "ground"},
        }}
        (output / f"{name}.json").write_text(json.dumps(fixture, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="directory for generated adapters and fixtures")
    prepare(parser.parse_args().output.resolve())
