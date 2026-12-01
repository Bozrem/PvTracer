"""Independent artificial-source range and three-transfer calibration fixture.

This is an electrical characterization, not a thermal or compliance-reserve
qualification. The current source is bounded outside its operating voltage range.
"""

from __future__ import annotations

from dataclasses import asdict, replace
import math

from . import experiments as e
from .metrics import apply_affine, error_summary, fit_affine, sample_points
from .scenarios import FULL_SCALE, staircase
from .spice import SpiceError, run_parallel

def _source(current, vfs, voltage_waveform=None):
    if voltage_waveform is not None:
        return f"V_fixture cell_p cell_n {e._pwl(voltage_waveform)}"
    # Current flows from negative to positive terminal. Upper foldback bounds
    # the voltage if a failed or disabled sink cannot absorb the source.
    return (f"B_fixture cell_n cell_p I={{{current:.12g}*"
            f"min(1,max(0,({vfs + 1:.12g}-v(cell_p,cell_n))))"
            f"+max(0,-v(cell_p,cell_n)-0.25)"
            f"-max(0,v(cell_p,cell_n)-{vfs + 1:.12g})}}")


def _run(circuit, c, directory, commands, current, vfs, forced_voltage=False):
    wave, windows, _, stop = staircase(commands, c.precondition_s,
                                        [c.observation_s] * len(commands))
    source = _source(current, vfs, wave if forced_voltage else None)
    if not forced_voltage:
        source += f"\n.nodeset v(cell_p)={commands[0] + .25:.12g} v(cell_n)=0.25"
    if not forced_voltage and c.capacitance_f:
        source += f"\nC_fixture cell_p cell_n {c.capacitance_f:.12g}"
    command_wave = [(t, v + .05 * vfs) for t, v in wave] if forced_voltage else wave
    trace = e._trace(e._channel_deck(circuit, c, e._pwl(command_wave), source_override=source),
                     c, stop, e.CHANNEL_VECTORS, directory)
    points = sample_points(trace, windows)
    if forced_voltage:
        for point in points:
            point.pop("tracking_error_v", None)
            point["command_above_full_scale"] = point["command_v"] > vfs
    return points


def _near(actual, target, scale):
    # Reject fits at missing or saturated reference points, allowing 5 mV or
    # 0.2% of voltage full scale, and 1% of current full scale respectively.
    return abs(actual - target) <= scale


def calibrate_forced(circuit, conditions, directory, *, jobs: int = 1):
    if circuit.kind != "channel":
        raise ValueError("calibration requires a channel")
    vfs, ifs = FULL_SCALE[conditions.cell]
    c = replace(conditions, temperature_c=25, supply_v=3.3, mode="sweep")
    specs = (
        ("voltage_zero", 0, .5 * ifs, False),
        ("voltage_high", .8 * vfs, .5 * ifs, False),
        ("current_zero", .5 * vfs, 0, True),
        ("current_high", .5 * vfs, .8 * ifs, False),
    )

    def _cal_ref(spec):
        name, command, current, forced = spec
        try:
            p = _run(circuit, c, directory / name, [command], current, vfs, forced)[0]
            return name, {"requested_voltage_v": command, "requested_current_a": current,
                          "externally_forced_voltage": forced, "measurement": p}
        except (SpiceError, ValueError) as exc:
            return name, {"unavailable": str(exc)}

    refs = dict(run_parallel(_cal_ref, specs, max_workers=jobs))
    result = {"protocol": "forced", "conditions": asdict(c), "reference_points": refs,
              "procedure": "25 C, 3.3 V, sweep return; ideal simulated references, no five-minute stabilization or uncertainty model. Positive current leaves CELL+ and is measured before the force/sense split. Zero-current reference imposes voltage externally; its measured residual current is retained.",
              "scope": "Electrical fixture only; hold return, thermal/SOA and compliance reserve are not qualified."}
    for name, pair, x, y in (("voltage", ("voltage_zero", "voltage_high"), "readout_v", "terminal_v"),
                              ("current", ("current_zero", "current_high"), "readout_i", "terminal_i"),
                              ("command", ("voltage_zero", "voltage_high"), "terminal_v", "command_v")):
        try:
            for key in pair:
                if "unavailable" in refs[key]:
                    raise ValueError(f"{key} unavailable: {refs[key]['unavailable']}")
            samples = [refs[k]["measurement"] for k in pair]
            for k, p in zip(pair, samples):
                ref = refs[k]
                if not _near(p["terminal_v"], ref["requested_voltage_v"], .005 + .002 * vfs):
                    raise ValueError(f"{k} terminal voltage missed reference target")
                # At externally forced zero, residual current is truth, not assumed zero.
                if not _near(p["terminal_i"], ref["requested_current_a"], .01 * ifs):
                    raise ValueError(f"{k} terminal current missed reference target")
            if abs(samples[1][y] - samples[0][y]) < (1e-6 if name != "current" else 1e-9):
                raise ValueError(f"{name} reference points do not span")
            coeff = fit_affine([p[x] for p in samples], [p[y] for p in samples])
            if not math.isfinite(coeff["gain"]) or abs(coeff["gain"]) < 1e-12:
                raise ValueError(f"{name} fit has zero or invalid gain")
            result[name] = coeff
        except (KeyError, ValueError) as exc:
            result[name] = {"unavailable": str(exc)}
    return result


def _range_point(circuit, c, directory, i, command, fraction, current, vfs, forced_voltage):
    path = directory / f"point-{i + 1:02d}"
    point = {"point_index": i, "voltage_fraction": fraction,
             "requested_terminal_v": fraction * vfs,
             "requested_command_v": command + .05 * vfs if forced_voltage else command,
             "trace_directory": str(path.relative_to(directory.parent))}
    try:
        observed = _run(circuit, c, path, [command], current, vfs, forced_voltage)[0]
        point.update(observed, point_index=i)
        point["terminal_power_w"] = point["terminal_v"] * point["terminal_i"]
        if not forced_voltage:
            point["target_error_v"] = point["terminal_v"] - point["requested_terminal_v"]
    except (SpiceError, ValueError) as exc:
        point["unavailable"] = str(exc)
    return point


def _range_points(circuit, c, directory, commands, fractions, current, vfs, forced_voltage, *, jobs: int = 1):
    items = list(enumerate(zip(commands, fractions)))
    return run_parallel(
        lambda item: _range_point(circuit, c, directory, item[0], item[1][0], item[1][1],
                                  current, vfs, forced_voltage),
        items,
        max_workers=jobs,
    )


def range_experiment(circuit, c, directory, calibration=None, *, jobs: int = 1):
    if circuit.kind != "channel":
        raise ValueError("range requires a channel")
    vfs, ifs = FULL_SCALE[c.cell]
    fractions = (1, .5, .05, 0)
    commands = [f * vfs for f in fractions]
    load_fractions = (0, .01, .1, .5, 1)

    command_cal_error = None
    corrected_commands = None
    if calibration is not None:
        try:
            command_cal = calibration["command"]
            if "unavailable" in command_cal:
                raise ValueError(command_cal["unavailable"])
            corrected_commands = apply_affine(commands, command_cal)
        except (KeyError, ValueError) as exc:
            command_cal_error = str(exc)

    tasks = []
    for load_idx, fraction in enumerate(load_fractions):
        current = fraction * ifs
        raw_dir = directory / f"load-{fraction:g}"
        for i, (command, v_frac) in enumerate(zip(commands, fractions)):
            tasks.append(("raw", load_idx, i, raw_dir, command, v_frac, current, fraction == 0))
        if calibration is not None and fraction != 0 and corrected_commands is not None:
            cmd_dir = directory / f"load-{fraction:g}-command-calibrated"
            for i, (command, v_frac) in enumerate(zip(corrected_commands, fractions)):
                tasks.append(("cmd", load_idx, i, cmd_dir, command, v_frac, current, False))

    def _run_task(task):
        kind, load_idx, i, target_dir, command, v_frac, current, forced_v = task
        return kind, load_idx, i, _range_point(
            circuit, c, target_dir, i, command, v_frac, current, vfs, forced_v)

    raw_by_load: list[list[dict]] = [[{} for _ in fractions] for _ in load_fractions]
    cmd_by_load: list[list[dict]] = [[{} for _ in fractions] for _ in load_fractions]
    for kind, load_idx, i, point in run_parallel(_run_task, tasks, max_workers=jobs):
        if kind == "raw":
            raw_by_load[load_idx][i] = point
        else:
            cmd_by_load[load_idx][i] = point

    loads = []
    for load_idx, fraction in enumerate(load_fractions):
        current = fraction * ifs
        path = directory / f"load-{fraction:g}"
        points = raw_by_load[load_idx]
        load = {"current_fraction": fraction, "requested_current_a": current,
                "trace_directory": path.name, "externally_forced_voltage": fraction == 0,
                "points": points, "errors": error_summary(points)}
        if calibration is not None:
            corrected = [dict(point) for point in points if "unavailable" not in point]
            failures = {}
            for name, signal, truth, error in (("voltage", "readout_v", "terminal_v", "voltage_error_v"),
                                               ("current", "readout_i", "terminal_i", "current_error_a")):
                try:
                    if "unavailable" in calibration[name]:
                        raise ValueError(calibration[name]["unavailable"])
                    values = apply_affine([p[signal] for p in corrected], calibration[name])
                    for point, value in zip(corrected, values):
                        point[signal] = value
                        point[error] = value - point[truth]
                except (KeyError, ValueError) as exc:
                    failures[name] = str(exc)
                    for point in corrected:
                        point.pop(signal, None)
                        point.pop(error, None)
            by_index = {point["point_index"]: point for point in corrected}
            corrected = [by_index.get(p["point_index"], p) for p in points]
            load["calibrated"] = {"points": corrected, "errors": error_summary(corrected),
                                  "unavailable": failures} if failures else {
                                      "points": corrected, "errors": error_summary(corrected)}
            if fraction == 0:
                load["command_calibrated"] = {"not_applicable": "external voltage forcing prevents an independent command test"}
            elif command_cal_error is not None:
                load["command_calibrated"] = {"unavailable": command_cal_error}
            else:
                load["command_calibrated"] = {"points": cmd_by_load[load_idx]}
        loads.append(load)
    return {"experiment": "range", "subckt": circuit.subckt, "netlist": str(circuit.netlist),
            "conditions": asdict(c), "full_scale": {"voltage_v": vfs, "current_a": ifs},
            "fixture": "Current injected from CELL- to CELL+, upper foldback from full scale to full scale plus 1 V and a 1 A/V restoring clamp below −0.25 V; zero-current case externally voltage-forced with command 5% of voltage full scale above imposed voltage to turn off the sink; command can exceed full scale and residual terminal current is measured. Terminal current includes force and sense paths.",
            "scope": "Terminal power is reported from sampled terminal voltage and current. Source dissipation, transistor thermal/SOA and 50 mV compliance reserve are not established. Samples describe the stated finite observation windows, not a settling or requirement pass.",
            "loads": loads}
