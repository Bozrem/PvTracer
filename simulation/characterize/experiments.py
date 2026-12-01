"""SPICE experiments. Fixtures own stimulus and truth, circuits own implementation."""

from __future__ import annotations

from dataclasses import asdict, replace
import math
from pathlib import Path

from .circuit import Circuit
from .fixture import harness_deck, leakage_deck
from .loop_gain import analyze_dual, probe_decks
from .metrics import (apply_affine, error_summary, fit_affine, power_summary, sample_points,
                      sweep_settling, transient_summary)
from .scenarios import FULL_SCALE, ROOT, Conditions, staircase, sweep_schedule
from .spice import SpiceError, initial_conditions_card, run_parallel, run_spice

CHANNEL_NODES = {name: name for name in (
    "force_p", "force_n", "sense_p", "sense_n", "command", "sweep_en",
    "supply", "readout_v", "readout_i",
)} | {"ground": "0"}
BOOSTER_NODES = {"supply": "supply", "reference": "reference",
                 "output": "force_n", "ground": "0"}

CHANNEL_VECTORS = {
    "command_v": "v(command)",
    "terminal_v": "v(cell_p)-v(cell_n)",
    "terminal_i": "i(v_truth)",
    "readout_v": "v(readout_v)",
    "readout_i": "v(readout_i)",
    "supply_w": "-v(supply)*i(v_supply)",
    "return_v": "v(force_n)",
    "return_supply_w": "-v(force_n)*i(v_return)",
}

EXPERIMENTS = {
    "channel": ("readout", "compliance", "range", "step", "sweep", "response", "loop", "coupling"),
    "booster": ("load-step", "response", "loop"),
}


def _pwl(points):
    return "PWL(" + " ".join(f"{t:.12g} {value:.12g}" for t, value in points) + ")"


def _short_probes(circuit, except_name=None, prefix=""):
    return "\n".join(f"V_short_{prefix}{i} {prefix}{a} {prefix}{b} 0"
                     for i, (name, (a, b)) in enumerate(circuit.probes.items())
                     if name != except_name)


def _supply(conditions):
    return f""".temp {conditions.temperature_c:.12g}
.options method=gear reltol=1e-4
V_supply supply 0 DC {conditions.supply_v:.12g}
V_reference reference 0 DC 0.250"""


def _channel_parts(circuit, c, command, *, prefix="", supply="supply",
                   ground="0", return_node="force_n", sweep=None, probe=None,
                   source_override=None):
    cell_p, cell_n = f"{prefix}cell_p", f"{prefix}cell_n"
    if source_override is not None:
        source = source_override
    elif c.source == "diode":
        model = ROOT / "simulation/subcircuits/pv_cell.cir"
        source = f""".include "{model}"
X_{prefix}cell {cell_p} {cell_n} PV_CELL_{c.cell.upper()} IPH={c.isc_a:.12g} CJ={c.capacitance_f:.12g}"""
    else:
        cap = f"C_{prefix}cell {cell_p} {cell_n} {c.capacitance_f:.12g}" if c.capacitance_f else ""
        source = f"""* Linear emulator I(V) = Isc - V*Isc/Voc.
I_{prefix}photo {cell_n} {cell_p} DC {c.isc_a:.12g}
R_{prefix}cell {cell_p} {cell_n} {c.voc_v / c.isc_a:.12g}
{cap}"""
    nodes = {name: f"{prefix}{name}" for name in CHANNEL_NODES}
    nodes.update(force_n=return_node, supply=supply, ground=ground)
    if sweep is None:
        sweep = f"DC {c.supply_v if c.mode == 'sweep' else 0:.12g}"
    harness = harness_deck(c.harness, prefix=prefix, return_node=return_node)
    leakage = leakage_deck(circuit, c.leakage, supply=supply, ground=ground, prefix=prefix)
    body = f"""V_{prefix}command {nodes['command']} {ground} {command}
V_{prefix}sweep {nodes['sweep_en']} {ground} {sweep}
{source}
{harness}
{circuit.instance(nodes, prefix=prefix)}
{_short_probes(circuit, probe, prefix)}
{leakage}"""
    vectors = {
        f"{prefix}command_v": f"v({nodes['command']},{ground})",
        f"{prefix}terminal_v": f"v({cell_p},{cell_n})",
        f"{prefix}terminal_i": f"i(v_{prefix}truth)",
        f"{prefix}readout_v": f"v({nodes['readout_v']},{ground})",
        f"{prefix}readout_i": f"v({nodes['readout_i']},{ground})",
    }
    return body, vectors


def _channel_deck(circuit, c, command, *, probe=None, source_override=None):
    body, _ = _channel_parts(circuit, c, command, probe=probe, source_override=source_override)
    return f"""{circuit.include_line()}
{_supply(c)}
V_return force_n 0 DC 0.250
{body}"""


def _booster_deck(circuit, c, load, *, probe=None):
    return f"""{circuit.include_line()}
{_supply(c)}
I_load force_n 0 {load}
{circuit.instance(BOOSTER_NODES)}
{_short_probes(circuit, probe)}"""


def _trace(body, conditions, stop, vectors, directory, *, deduplicate_includes=False,
           initial_conditions=None):
    step = conditions.max_step_s
    analysis = f"tran {step:.12g} {stop:.12g} 0 {step:.12g}"
    if initial_conditions is not None:
        body = body.rstrip() + "\n" + initial_conditions_card(initial_conditions)
        analysis += " uic"
    trace = run_spice(body, analysis,
                      vectors, directory, deduplicate_includes=deduplicate_includes)
    # Sampling before the end of a dwell must not conceal an incomplete run.
    # Allow only the rounding introduced by serializing the requested stop.
    end = trace["time"][-1]
    if end < stop and not math.isclose(end, stop, rel_tol=1e-11, abs_tol=1e-15):
        raise ValueError(f"transient ended at {end:.12g}s before requested stop {stop:.12g}s")
    return trace


def _ac_trace(body, vectors, directory):
    trace = run_spice(body, "ac dec 80 1 10Meg", vectors, directory)
    frequency = trace["frequency"]
    if not (math.isclose(frequency[0], 1, rel_tol=1e-11) and
            math.isclose(frequency[-1], 1e7, rel_tol=1e-11)):
        raise ValueError("AC trace does not cover the requested 1 Hz to 10 MHz interval")
    return trace


def _corrected_points(points, calibration):
    corrected = []
    for point in points:
        v, = apply_affine([point["readout_v"]], calibration["voltage"])
        i, = apply_affine([point["readout_i"]], calibration["current"])
        corrected.append(point | {"readout_v": v, "readout_i": i,
                                  "voltage_error_v": v - point["terminal_v"],
                                  "current_error_a": i - point["terminal_i"]})
    return {"points": corrected, "errors": error_summary(corrected)}


def calibrate(circuit, conditions, directory, *, jobs: int = 1):
    """Fit nominal readout calibration on separate reference points."""
    if circuit.kind != "channel":
        raise ValueError("calibration requires a channel")
    c = replace(conditions, temperature_c=27, supply_v=3.3)
    times = [c.precondition_s + c.observation_s * fraction
             for fraction in (0.72, 0.78, 0.84, 0.90)]

    def _run_ref(item):
        i, (voltage_fraction, current_fraction) = item
        calibration_case = replace(c, isc_a=c.isc_a * current_fraction)
        stop = c.precondition_s + c.observation_s
        command = f"DC {voltage_fraction * c.voc_v:.12g}"
        trace = _trace(_channel_deck(circuit, calibration_case, command),
                       c, stop, CHANNEL_VECTORS, directory / f"reference-{i + 1}")
        return sample_points(trace, [times])[0]

    samples = run_parallel(_run_ref, enumerate(((0.2, 1), (0.72, 0.5))), max_workers=jobs)
    for signal, reference in (("readout_v", "terminal_v"), ("readout_i", "terminal_i")):
        if abs(samples[1][reference] - samples[0][reference]) < 1e-9 or (
            abs(samples[1][signal] - samples[0][signal]) < 1e-9
        ):
            raise ValueError(f"calibration points do not span {reference}")
    return {"conditions": asdict(c), "reference_points": samples,
            "voltage": fit_affine([p["readout_v"] for p in samples],
                                  [p["terminal_v"] for p in samples]),
            "current": fit_affine([p["readout_i"] for p in samples],
                                  [p["terminal_i"] for p in samples])}


def _static(circuit, name, c, directory, calibration, *, jobs: int = 1):
    # Fixed load conditions, with naturally attained terminal values. Independent
    # samples remain informative even when the design misses a command.
    currents = (c.isc_a / 10, c.isc_a) if name == "readout" else (c.isc_a,)
    fractions = (0.95, 0.8, 0.5, 0.25, 0.05) if name == "readout" else (
        0.8, 0.5, 0.25, 0.05, 0)

    def _run_load(item):
        i, isc = item
        current = replace(c, isc_a=isc)
        commands = [f * c.voc_v for f in fractions]
        waveform, windows, _, stop = staircase(
            commands, c.precondition_s, [c.observation_s] * len(commands))
        path = directory / f"load-{i + 1}"
        try:
            trace = _trace(_channel_deck(circuit, current, _pwl(waveform)),
                           c, stop, CHANNEL_VECTORS, path)
            points = sample_points(trace, windows)
            result = {"points": points, "errors": error_summary(points)}
            if calibration is not None:
                result["calibrated"] = _corrected_points(points, calibration)
        except (SpiceError, ValueError) as exc:
            result = {"unavailable": str(exc)}
        return {"isc_a": isc, "trace_directory": path.name, **result}

    return {"loads": run_parallel(_run_load, enumerate(currents), max_workers=jobs)}


def _channel_transient(circuit, name, c, directory, command_v, from_v, calibration):
    if name == "sweep":
        waveform, windows, updates, acquisition_end = sweep_schedule(c)
        # Keep observing after the final acquisition with the final command held.
        start = updates[-1]
        stop = acquisition_end + c.observation_s
    else:
        start = c.precondition_s
        stop = start + c.observation_s
        waveform = [(0.0, from_v), (start, from_v),
                    (start + min(1e-6, c.observation_s / 100), command_v)]
    trace = _trace(_channel_deck(circuit, c, _pwl(waveform)), c, stop,
                   CHANNEL_VECTORS, directory / "trace")
    delays = [d for d in (0, 0.0001, 0.0005, 0.001, 0.002, 0.005, 0.01)
              if d < stop - start]
    output = {"transient": transient_summary(
        trace, start, stop, start + 0.75 * (stop - start), delays)}
    if name == "sweep":
        points = sample_points(trace, windows)
        output.update(points=points, errors=error_summary(points),
                      acquisition_s=windows[-1][-1] - updates[0],
                      point_updates_s=updates,
                      sweep_power=power_summary(trace, updates[0], windows[-1][-1]),
                      sampled_pmax_w={
                          "terminal": max(p["terminal_v"] * p["terminal_i"] for p in points),
                          "readout": max(p["readout_v"] * p["readout_i"] for p in points),
                      })
        if calibration is not None:
            output["calibrated"] = _corrected_points(points, calibration)
        output["settling"] = sweep_settling(
            trace, points, updates, acquisition_end,
            current_full_scale_a=FULL_SCALE[c.cell][1])
    elif calibration is not None:
        calibrated_trace = trace | {
            "readout_v": apply_affine(trace["readout_v"], calibration["voltage"]),
            "readout_i": apply_affine(trace["readout_i"], calibration["current"]),
        }
        output["calibrated_transient"] = transient_summary(
            calibrated_trace, start, stop, start + 0.75 * (stop - start), delays)
    return output


def _booster_transient(circuit, c, directory):
    start = c.precondition_s
    stop = start + 2 * c.observation_s
    release = start + c.observation_s
    edge = min(1e-6, c.observation_s / 100)
    load = _pwl([(0, 0), (start, 0), (start + edge, 0.025),
                 (release, 0.025), (release + edge, 0)])
    vectors = {
        # The shared transient evaluator sees reference tracking at the output.
        "command_v": "v(reference)",
        "terminal_v": "v(force_n)",
        "supply_w": "-v(supply)*i(v_supply)",
    }
    trace = _trace(_booster_deck(circuit, c, load), c, stop, vectors, directory / "trace")
    delays = [d for d in (0, 0.0001, 0.001, 0.005, 0.01) if d < c.observation_s]
    return {"application": transient_summary(trace, start, release,
                                             start + 0.75 * c.observation_s, delays),
            "release": transient_summary(trace, release, stop,
                                         release + 0.75 * c.observation_s, delays)}


def _ac(circuit, name, c, directory, probe, command_v, load_a, *, jobs: int = 1):
    channel = circuit.kind == "channel"
    if name == "loop" and probe not in circuit.probes:
        raise ValueError(f"no loop probe named {probe!r}; available: {', '.join(circuit.probes)}")
    excitation = " AC 1" if name == "response" else ""
    if channel:
        body = _channel_deck(circuit, c, f"DC {command_v:.12g}{excitation}", probe=probe)
        bias_vectors = CHANNEL_VECTORS
        response = "v(cell_p)-v(cell_n)"
        unit = "V/V"
    else:
        body = _booster_deck(circuit, c, f"DC {load_a:.12g}{excitation}", probe=probe)
        bias_vectors = {"output_v": "v(force_n)", "reference_v": "v(reference)",
                        "supply_w": "-v(supply)*i(v_supply)"}
        response = "-v(force_n)"
        unit = "ohm"
    if name == "response":
        tasks = [
            ("bias", lambda: run_spice(body, "op", bias_vectors, directory / "bias")),
            ("response", lambda: _ac_trace(
                body, {"response_re": f"real({response})", "response_im": f"imag({response})"},
                directory / "response")),
        ]
        results = dict(run_parallel(lambda item: (item[0], item[1]()), tasks, max_workers=jobs))
        bias, trace = results["bias"], results["response"]
        peak_index = max(range(len(trace["frequency"])),
                         key=lambda i: abs(complex(trace["response_re"][i],
                                                   trace["response_im"][i])))
        return {"bias": {key: bias[key][0] for key in bias_vectors},
                "response_unit": unit, "peak_magnitude": abs(complex(
            trace["response_re"][peak_index], trace["response_im"][peak_index])),
                "peak_frequency_hz": trace["frequency"][peak_index]}

    a, b = circuit.probes[probe]
    experiments = probe_decks(a, b)
    tasks = []
    for injection, setup in experiments.items():
        deck = body + "\n" + setup["elements"]
        tasks.append((injection, "bias", deck, bias_vectors, directory / f"{injection}-bias"))
        tasks.append((injection, "ac", deck, setup["expressions"], directory / injection))

    def _run_probe_task(item):
        injection, kind, deck, vecs, subdir = item
        if kind == "bias":
            op = run_spice(deck, "op", vecs, subdir)
            return injection, kind, {key: op[key][0] for key in vecs}
        return injection, kind, _ac_trace(deck, vecs, subdir)

    traces = {}
    biases = {}
    for injection, kind, out in run_parallel(_run_probe_task, tasks, max_workers=jobs):
        if kind == "bias":
            biases[injection] = out
        else:
            traces[injection] = out
    voltage, current = traces["voltage"], traces["current"]
    if voltage["frequency"] != current["frequency"]:
        raise ValueError("injection frequency grids differ")
    # The two small-signal measurements must linearize the same circuit state.
    bias_difference = {key: biases["voltage"][key] - biases["current"][key]
                       for key in bias_vectors}
    if any(abs(value) > 1e-7 for value in bias_difference.values()):
        raise ValueError(f"operating points differ between probe runs: {bias_difference}")
    for bias in biases.values():
        if channel:
            bias["tracking_error_v"] = bias["terminal_v"] - bias["command_v"]
        else:
            bias["tracking_error_v"] = bias["output_v"] - bias["reference_v"]
    return {"probe": probe, "bias": biases, "loop": analyze_dual(
        voltage["frequency"], voltage["tv_re"], voltage["tv_im"],
        current["ip_re"], current["ip_im"])}


def run_experiment(circuit: Circuit, name: str, conditions: Conditions, directory: Path,
                   *, probe: str | None = None, command_v: float | None = None,
                   from_v: float | None = None, load_a: float = 0.0125, calibration=None,
                   coupling=None, jobs: int = 1):
    """Run one named fixture with one set of conditions and return measurements."""
    if isinstance(jobs, bool) or not isinstance(jobs, int) or jobs < 1:
        raise ValueError("jobs must be a positive integer")
    if name not in EXPERIMENTS[circuit.kind]:
        raise ValueError(f"{name!r} is unavailable for a {circuit.kind}")
    if probe is not None and name != "loop":
        raise ValueError("probe selection is only available for loop analysis")
    if command_v is None:
        command_v = (0.65 if name == "step" else 0.5) * conditions.voc_v
    if from_v is None:
        from_v = 0.5 * conditions.voc_v
    if not all(math.isfinite(value) for value in (command_v, from_v, load_a)) or load_a < 0:
        raise ValueError("commands and load must be finite, with a nonnegative load")
    if name == "loop" and probe is None:
        probe = next(iter(circuit.probes), None)
    result = {"experiment": name, "subckt": circuit.subckt, "netlist": str(circuit.netlist),
              "conditions": asdict(conditions)}
    if name in {"loop", "response"}:
        result["excitation_bias"] = ({"command_v": command_v} if circuit.kind == "channel"
                                    else {"load_a": load_a})
    if name == "step":
        result["step_command_v"] = [from_v, command_v]
    try:
        if name in {"readout", "compliance"}:
            result.update(_static(circuit, name, conditions, directory, calibration, jobs=jobs))
        elif name == "range":
            from .forced import range_experiment

            result.update(range_experiment(circuit, conditions, directory, calibration, jobs=jobs))
        elif name == "coupling":
            from .coupling import run_coupling

            if coupling is None:
                raise ValueError("coupling requires a victim channel and booster")
            result.update(run_coupling(circuit, c=conditions, directory=directory,
                                       load_a=load_a, jobs=jobs, **coupling))
        elif name in {"step", "sweep"}:
            result.update(_channel_transient(circuit, name, conditions, directory,
                                             command_v, from_v, calibration))
        elif name == "load-step":
            result.update(_booster_transient(circuit, conditions, directory))
        else:
            result.update(_ac(circuit, name, conditions, directory, probe, command_v, load_a, jobs=jobs))
    except (SpiceError, ValueError) as exc:
        result["unavailable"] = str(exc)
    return result
