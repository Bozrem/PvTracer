"""Two-channel coupling through a shared supply, ground and real booster."""

from __future__ import annotations

from dataclasses import asdict, replace
import math

from .experiments import _channel_parts, _pwl, _short_probes, _trace
from .metrics import _window_grid, _time_weighted_stats, interpolate, sample_points
from .scenarios import sweep_schedule
from .spice import SpiceError, run_parallel


def _summarize(trace, start, end):
    """Describe observed deviations from the immediately pre-event state."""
    time = trace['time']
    signals = {k: v for k, v in trace.items() if k != 'time'}
    # These are analog readout errors, formed from simultaneous measurements.
    for name, left, right in (
        ('victim_tracking_error_v', 'victim_terminal_v', 'victim_command_v'),
        ('victim_voltage_error_v', 'victim_readout_v', 'victim_terminal_v'),
        ('victim_current_error_a', 'victim_readout_i', 'victim_terminal_i'),
    ):
        if left in signals and right in signals:
            signals[name] = [a - b for a, b in zip(signals[left], signals[right])]
    grid, values = _window_grid(time, signals, start, end)
    late_start = start + 0.75 * (end - start)
    late_grid, late = _window_grid(time, signals, late_start, end)
    out = {}
    for name, y in values.items():
        baseline = interpolate(time, signals[name], start)
        low, high = min(range(len(y)), key=y.__getitem__), max(range(len(y)), key=y.__getitem__)
        mean, pp = _time_weighted_stats(late_grid, late[name])
        item = {'pre_event': baseline,
                'min': {'value': y[low], 'delta': y[low] - baseline, 'time_s': grid[low], 'delay_s': grid[low] - start},
                'max': {'value': y[high], 'delta': y[high] - baseline, 'time_s': grid[high], 'delay_s': grid[high] - start},
                'late_mean': mean, 'late_mean_delta': mean - baseline, 'late_peak_to_peak': pp}
        if start + 0.001 <= end:
            at = interpolate(time, signals[name], start + 0.001)
            item['at_1ms'] = {'value': at, 'delta': at - baseline, 'time_s': start + 0.001}
            if start + 0.001 < end:
                tail_grid, tail_values = _window_grid(time, {name: signals[name]}, start + 0.001, end)
                tail = tail_values[name]
                peak = max(range(len(tail)), key=lambda i: abs(tail[i] - baseline))
                item['tail_from_1ms'] = {'window_s': [start + 0.001, end],
                    'max_abs_delta': abs(tail[peak] - baseline), 'signed_delta': tail[peak] - baseline,
                    'value': tail[peak], 'time_s': tail_grid[peak], 'delay_s': tail_grid[peak] - start}
            else:
                item['tail_from_1ms'] = {'unavailable': 'no observed interval after 1 ms'}
        else:
            item['at_1ms'] = {'unavailable': 'event window is shorter than 1 ms'}
            item['tail_from_1ms'] = {'unavailable': 'event window is shorter than 1 ms'}
        out[name] = item
    return {'event_time_s': start, 'window_s': [start, end],
            'late_window_s': [late_start, end], 'signals': out}


def run_coupling(aggressor, victim, booster, c, victim_conditions, directory, *,
                 victim_command_v=None, shared_supply_ohm=0.1,
                 shared_ground_ohm=0.01, load_a=0.017, initial_conditions=None,
                 jobs: int = 1):
    """Characterize two disturbances with the same quiet victim and shared rails."""
    if aggressor.kind != 'channel' or victim.kind != 'channel' or booster.kind != 'booster':
        raise ValueError('coupling requires two channels and a booster')
    if victim_command_v is None:
        victim_command_v = 0.5 * victim_conditions.voc_v
    if (not all(math.isfinite(x) for x in (victim_command_v, shared_supply_ohm,
                                             shared_ground_ohm, load_a))
            or shared_supply_ohm <= 0 or shared_ground_ohm <= 0 or load_a < 0):
        raise ValueError('command and loads must be finite; shared resistances must be positive and load nonnegative')
    if (c.supply_v, c.temperature_c) != (victim_conditions.supply_v, victim_conditions.temperature_c):
        raise ValueError('both channels must use the same supply and temperature')
    start = c.precondition_s
    waveform, windows, updates, release = sweep_schedule(c)
    stop = release + c.observation_s
    edge = min(1e-6, c.observation_s / 100)
    vc = replace(victim_conditions, mode='hold')
    ac = replace(c, mode='hold')
    result = {'experiment': 'coupling', 'conditions': asdict(c),
              'victim_conditions': asdict(vc), 'victim_command_v': victim_command_v,
              'shared_supply_ohm': shared_supply_ohm, 'shared_ground_ohm': shared_ground_ohm,
              'external_load_a': load_a,
              'scope': {'vbias': 'adopted channel VBIAS is private and ideal; its shared coupling is not modeled',
                        'adc': 'ADC and firmware are not present; readouts are analog'}}
    if initial_conditions is not None:
        result['transient_initialization'] = {'mode': 'uic',
                                              'node_voltages_v': initial_conditions}
    def _run_scenario(scenario):
        if scenario == 'aggressor':
            sweep = _pwl([(0, 0), (start, 0), (start + edge, c.supply_v),
                          (release, c.supply_v), (release + edge, 0)])
            command = _pwl(waveform + [(release, 0), (release + edge, .8*c.voc_v)])
            load = 'DC 0'
        else:
            sweep = 'DC 0'
            command = f'DC {0.8*c.voc_v:.12g}'
            load = _pwl([(0, 0), (start, 0), (start + edge, load_a),
                         (release, load_a), (release + edge, 0)])
        try:
            a_body, a_vectors = _channel_parts(aggressor, ac, command, prefix='aggressor_',
                                               supply='shared_supply', ground='shared_ground',
                                               return_node='booster_out', sweep=sweep)
            v_body, v_vectors = _channel_parts(victim, vc, f'DC {victim_command_v:.12g}',
                                               prefix='victim_', supply='shared_supply',
                                               ground='shared_ground', return_node='booster_out', sweep='DC 0')
            includes = [x.include_line() for x in (aggressor, victim, booster)]
            body = '\n'.join(includes) + f'''
.temp {c.temperature_c:.12g}
.options method=gear reltol=1e-4
V_supply source_supply 0 DC {c.supply_v:.12g}
R_shared_supply source_supply shared_supply {shared_supply_ohm:.12g}
R_shared_ground shared_ground 0 {shared_ground_ohm:.12g}
V_reference booster_reference shared_ground DC 0.250
I_external_load booster_out shared_ground {load}
''' + booster.instance({'supply': 'shared_supply', 'reference': 'booster_reference',
                         'output': 'booster_out', 'ground': 'shared_ground'}, prefix='booster_') + '\n' + _short_probes(booster, prefix='booster_') + '\n' + a_body + '\n' + v_body
            vectors = a_vectors | v_vectors | {
                'booster_output_v': 'v(booster_out)-v(shared_ground)',
                'shared_supply_v': 'v(shared_supply)-v(shared_ground)',
                'shared_ground_v': 'v(shared_ground)',
                'source_current_a': '-i(v_supply)',
            }
            trace = _trace(body, c, stop, vectors, directory / scenario,
                           deduplicate_includes=True, initial_conditions=initial_conditions)
            entry = {'trace_directory': scenario,
                     'application': _summarize(trace, start, release),
                     'release': _summarize(trace, release, stop)}
            if scenario == 'aggressor':
                sampled = {'time': trace['time']}
                sampled.update({key.removeprefix('aggressor_'): value for key, value in trace.items()
                                if key.startswith('aggressor_')})
                entry['sweep_points'] = sample_points(sampled, windows)
                victim_sampled = {'time': trace['time']}
                victim_sampled.update({key.removeprefix('victim_'): value for key, value in trace.items()
                                       if key.startswith('victim_')})
                entry['victim_points'] = sample_points(victim_sampled, windows)
                entry['point_updates_s'] = updates
            return scenario, entry
        except (SpiceError, ValueError) as exc:
            return scenario, {'trace_directory': scenario, 'unavailable': str(exc)}

    for scenario, entry in run_parallel(_run_scenario, ('aggressor', 'external_load'), max_workers=jobs):
        result[scenario] = entry
    return result
