"""Generate parameterized channel and booster candidate descriptors without regex patching."""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import re

CIRCUITS_DIR = Path(__file__).resolve().parent
MODELS_DIR = CIRCUITS_DIR.parent / "models"

_SUFFIXES = (
    ("meg", 1e6),
    ("g", 1e9),
    ("k", 1e3),
    ("m", 1e-3),
    ("u", 1e-6),
    ("n", 1e-9),
    ("p", 1e-12),
    ("f", 1e-15),
)

_CHANNEL_BASE = {
    "perovskite": {
        "RSHUNT": 3.01, "RDIFF_IN": 499000.0, "RFB": 698000.0,
        "RFB_PAR": 1e15, "RFB_P_PAR": 1e15, "RFB_N_PAR": 1e15, "CDIFF": 1e-10,
        "RMEAS_IN": 100000.0, "RINT": 100000.0, "CINT": 4.7e-8,
        "RGATE": 100.0, "RGS": 100000.0, "RSW_PD": 100000.0,
        "R_SOURCE": 30.0, "C_PLUS": 4.7e-8, "RZ": 9100.0, "RZ_PLUS": 9100.0,
        "CPLUS_TO_SOURCE": 0,
    },
    "tandem": {
        "RSHUNT": 0.511, "RDIFF_IN": 499000.0, "RFB": 348000.0,
        "RFB_PAR": 348000.0, "RFB_P_PAR": 348000.0, "RFB_N_PAR": 348000.0, "CDIFF": 1e-10,
        "RMEAS_IN": 20000.0, "RINT": 20000.0, "CINT": 1e-7,
        "RGATE": 100.0, "RGS": 100000.0, "RSW_PD": 100000.0,
        "R_SOURCE": 2.0, "C_PLUS": 1e-7, "RZ": 1000.0, "RZ_PLUS": 1000.0,
        "CPLUS_TO_SOURCE": 0,
    },
}
_CHANNEL_BASE["silicon"] = {**_CHANNEL_BASE["tandem"], "RSHUNT": 1.07}

_BOOSTER_BASE = {
    "RBLEED": 100.0, "R9_VALUE": 100.0, "R2_VALUE": 0.30,
    "RFB_VALUE": 10000.0, "C6_VALUE": 22e-9,
    "C3_VALUE": 47e-6, "R_ESR3_VALUE": 5e-3,
    "C7_VALUE": 10e-6, "R_ESR7_VALUE": 10e-3,
    "C8_VALUE": 100e-9, "R_ESR8_VALUE": 50e-3,
}

LEAKAGE_PINS = {
    "sense_amp_plus": "leak_sense_amp_plus",
    "sense_amp_minus": "leak_sense_amp_minus",
    "servo_plus": "leak_servo_plus",
    "servo_minus": "leak_servo_minus",
}

LINEAR_INA190_CIR = """* Diagnostic 200 V/V output; no INA190 temperature or acquisition behavior.
.subckt INA190A4 plus minus out ref en supply ground
E_IREAD out ref plus minus 200
.ends INA190A4
"""


def parse_spice_value(raw: str | int | float) -> float:
    """Parse a numeric literal with optional SPICE engineering suffix."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        val = float(raw)
        if not math.isfinite(val):
            raise ValueError(f"non-finite value: {raw!r}")
        return val
    text = str(raw).strip()
    lower = text.lower()
    for suffix, mult in _SUFFIXES:
        if lower.endswith(suffix):
            num = float(text[:-len(suffix)])
            val = num * mult
            if not math.isfinite(val):
                raise ValueError(f"non-finite value: {raw!r}")
            return val
    val = float(text)
    if not math.isfinite(val):
        raise ValueError(f"non-finite value: {raw!r}")
    return val


def _fmt(val: float | int) -> str:
    if isinstance(val, int) and not isinstance(val, bool):
        return str(val)
    return f"{float(val):.12g}"


def _effective_rfb(rfb: float, rfb_par: float) -> float:
    if rfb_par >= 1e14:
        return rfb
    return (rfb * rfb_par) / (rfb + rfb_par)


def _rel_include(target: Path, from_dir: Path) -> str:
    return Path(os.path.relpath(target.resolve(), from_dir.resolve())).as_posix()


def build_channel_params(base: str, overrides: dict[str, float | int] | None = None,
                         *, sense_divisor: float = 1.0) -> dict[str, float | int]:
    """Resolve PVTRACER_CHANNEL_CORE parameters with optional scaling and overrides."""
    if base not in _CHANNEL_BASE:
        raise ValueError(f"unknown channel base {base!r}; expected {', '.join(_CHANNEL_BASE)}")
    if not math.isfinite(sense_divisor) or sense_divisor <= 0:
        raise ValueError("sense_divisor must be finite and positive")
    params: dict[str, float | int] = dict(_CHANNEL_BASE[base])
    if sense_divisor != 1.0:
        params["RDIFF_IN"] = params["RDIFF_IN"] / sense_divisor
        params["RFB"] = params["RFB"] / sense_divisor
        for par_key in ("RFB_PAR", "RFB_P_PAR", "RFB_N_PAR"):
            if params[par_key] < 1e14:
                params[par_key] = params[par_key] / sense_divisor
        params["CDIFF"] = params["CDIFF"] * sense_divisor
    for key, val in (overrides or {}).items():
        if key not in params:
            raise ValueError(f"unknown channel parameter {key!r}")
        params[key] = int(val) if key == "CPLUS_TO_SOURCE" else parse_spice_value(val)
    # Keep per-branch parallel placeholders aligned when only RFB_PAR is overridden.
    if overrides and "RFB_PAR" in overrides:
        for side_key in ("RFB_P_PAR", "RFB_N_PAR"):
            if side_key not in overrides:
                params[side_key] = params["RFB_PAR"]
    if overrides and "RZ" in overrides and "RZ_PLUS" not in overrides:
        params["RZ_PLUS"] = params["RZ"]
    return params


def build_booster_params(overrides: dict[str, float | int] | None = None) -> dict[str, float]:
    """Resolve VCOMP_BOOSTER_CORE parameters."""
    params = dict(_BOOSTER_BASE)
    for key, val in (overrides or {}).items():
        if key not in params:
            raise ValueError(f"unknown booster parameter {key!r}")
        params[key] = parse_spice_value(val)
    return params


def render_channel_netlist(subckt: str, params: dict[str, float | int], out_dir: Path,
                           *, ina_include: Path | None = None,
                           linear_ina: bool = False,
                           return_r_est: float = 0.30,
                           comment: str = "") -> str:
    """Render a channel characterization wrapper netlist using CIRCUITS_DIR includes."""
    rfb_eff = _effective_rfb(float(params["RFB"]), float(params["RFB_PAR"]))
    rdiff_in = float(params["RDIFF_IN"])
    rshunt = float(params["RSHUNT"])
    gain = rfb_eff / rdiff_in
    bypass_r = rdiff_in + rfb_eff

    includes = [
        f'.include "{_rel_include(MODELS_DIR / "OPAx333.LIB", out_dir)}"',
        f'.include "{_rel_include(MODELS_DIR / "dmn2024.lib", out_dir)}"',
    ]
    if ina_include is not None:
        includes.append(f'.include "{_rel_include(ina_include, out_dir)}"')
    elif not linear_ina:
        includes.append(f'.include "{_rel_include(MODELS_DIR / "ina190a4.lib", out_dir)}"')
    includes.append(f'.include "{_rel_include(CIRCUITS_DIR / "channel.cir", out_dir)}"')

    inline_ina = f"\n{LINEAR_INA190_CIR.rstrip()}\n" if (linear_ina and ina_include is None) else ""
    param_str = " ".join(f"{k}={_fmt(v)}" for k, v in params.items())
    header = f"* {comment}\n" if comment else "* Parameterized PvTracer channel candidate.\n"
    return (
        header
        + "\n".join(includes) + "\n"
        + inline_ina
        + f"\n.subckt {subckt} force_p force_n sense_p sense_n command sweep_en supply ground readout_v readout_i probe_servo_a probe_servo_b\n"
        + "+ leak_sense_amp_plus leak_sense_amp_minus leak_servo_plus leak_servo_minus\n"
        + "V_BIAS VBIAS ground DC 0.250\n"
        + f"B_CMD VSET ground V={{V(VBIAS,ground)+({gain:.12g})*V(command,ground)}}\n"
        + "X_CHANNEL force_p force_n sense_p sense_n VSET sweep_en supply VBIAS VMEAS GATE SOURCE DRAIN "
        + f"probe_servo_a probe_servo_b ground leak_sense_amp_plus leak_sense_amp_minus leak_servo_plus leak_servo_minus PVTRACER_CHANNEL_CORE {param_str}\n"
        + "X_INA190 force_p DRAIN IMEAS VBIAS supply supply ground INA190A4\n"
        + f"E_VREAD readout_v ground VALUE={{(V(VMEAS,ground)-0.250)*({rdiff_in:.12g}/{rfb_eff:.12g})}}\n"
        + f"E_IREAD readout_i ground VALUE={{(V(IMEAS,ground)-0.250)/(200*{rshunt:.12g})+(V(readout_v,ground)+V(force_n,ground)-((V(IMEAS,ground)-0.250)/(200*{rshunt:.12g}))*{return_r_est:.12g}-0.250)/({bypass_r:.12g})}}\n"
        + f".ends {subckt}\n"
    )


def render_booster_netlist(subckt: str, params: dict[str, float], out_dir: Path,
                           *, comment: str = "") -> str:
    """Render a booster characterization wrapper netlist."""
    includes = [
        f'.include "{_rel_include(MODELS_DIR / "OPA2310.lib", out_dir)}"',
        f'.include "{_rel_include(CIRCUITS_DIR / "booster.cir", out_dir)}"',
    ]
    param_str = " ".join(f"{k}={_fmt(v)}" for k, v in params.items())
    header = f"* {comment}\n" if comment else "* Parameterized PvTracer booster candidate.\n"
    return (
        header
        + "\n".join(includes) + "\n\n"
        + f".subckt {subckt} supply reference output ground probe_feedback_a probe_feedback_b\n"
        + f"X_BOOST supply reference output ground probe_feedback_a probe_feedback_b VCOMP_BOOSTER_CORE {param_str}\n"
        + f".ends {subckt}\n"
    )


def write_candidate(out_dir: Path, stem: str, base: str, *,
                    subckt: str | None = None,
                    overrides: dict[str, float | int] | None = None,
                    sense_divisor: float = 1.0,
                    ina_include: Path | None = None,
                    linear_ina: bool = False,
                    comment: str = "") -> Path:
    """Write `<stem>.cir` and `<stem>.json` in `out_dir` and return the descriptor path."""
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    cir_name = f"{stem}.cir"
    json_path = out_dir / f"{stem}.json"
    safe_id = re.sub(r"[^A-Za-z0-9_]", "_", stem).upper()
    subckt_name = subckt or f"PVTRACER_{safe_id}"

    if base == "booster":
        if sense_divisor != 1.0 or linear_ina or ina_include is not None:
            raise ValueError("sense_divisor and INA options apply only to channel candidates")
        params = build_booster_params(overrides)
        netlist = render_booster_netlist(subckt_name, params, out_dir, comment=comment)
        descriptor = {
            "kind": "booster",
            "subckt": subckt_name,
            "netlist": cir_name,
            "probes": {"feedback": ["probe_feedback_a", "probe_feedback_b"]},
        }
    else:
        params = build_channel_params(base, overrides, sense_divisor=sense_divisor)
        netlist = render_channel_netlist(
            subckt_name, params, out_dir,
            ina_include=ina_include, linear_ina=linear_ina, comment=comment,
        )
        descriptor = {
            "kind": "channel",
            "subckt": subckt_name,
            "netlist": cir_name,
            "probes": {"servo": ["probe_servo_a", "probe_servo_b"]},
            "leakage_pins": dict(LEAKAGE_PINS),
        }

    (out_dir / cir_name).write_text(netlist, encoding="utf-8")
    json_path.write_text(json.dumps(descriptor, indent=2) + "\n", encoding="utf-8")
    return json_path


def _parse_kv(items: list[str]) -> dict[str, float]:
    out = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"expected KEY=VALUE, got {item!r}")
        k, v = item.split("=", 1)
        out[k.strip()] = parse_spice_value(v)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stem", help="output filename stem (and profile tag if prefixed with cell name)")
    parser.add_argument("--base", choices=("perovskite", "silicon", "tandem", "booster"), required=True)
    parser.add_argument("--output-dir", type=Path, default=CIRCUITS_DIR / "candidates")
    parser.add_argument("--subckt", help="explicit SPICE .subckt name")
    parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                        help="override a core subcircuit parameter (supports SPICE suffixes)")
    parser.add_argument("--sense-divisor", type=float, default=1.0,
                        help="scale RDIFF_IN and RFB together by 1/N and CDIFF by N")
    parser.add_argument("--linear-ina", action="store_true",
                        help="use diagnostic ideal 200 V/V INA190A4 model")
    parser.add_argument("--comment", default="", help="header comment for generated netlist")
    args = parser.parse_args(argv)
    descriptor = write_candidate(
        args.output_dir, args.stem, args.base,
        subckt=args.subckt,
        overrides=_parse_kv(args.set),
        sense_divisor=args.sense_divisor,
        linear_ina=args.linear_ina,
        comment=args.comment,
    )
    print(f"Wrote {descriptor}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
