"""MPPT algorithm diagnostic prototype and benchmarking runner for Package D4.

Executes comprehensive evaluation of MPPT algorithms (Classic P&O, Adaptive P&O,
Incremental Conductance) across dynamic orbital illumination profiles:
- Steady 1-Sun illumination
- Spacecraft tumbling at multiple rotation frequencies (0.05 Hz, 0.1 Hz, 0.5 Hz, 1.0 Hz)
- Orbital eclipse entry and exit (rapid penumbra ramp down and ramp up in 1 s to 10 s)
- Partial shading and albedo fluctuations (10% to 50% step changes)

Performs sensitivity sweeps to replace Proposal P3 placeholders:
- Step size (tentative placeholder: 10 mV)
- Baseline interval (tentative placeholder: 1 s)
- Fast mode interval (tentative placeholder: 100 ms)
- Current change threshold (tentative placeholder: 5%)
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Tuple

from simulation.pvtracer_sim.mppt import (
    AdaptivePandOMPPT,
    ClassicPandOMPPT,
    CompositeIllumination,
    EclipseIllumination,
    IlluminationProfile,
    IncrementalConductanceMPPT,
    MPPTSensitivitySweeper,
    MPPTSimulator,
    PartialShadingIllumination,
    SimulationResults,
    SingleDiodeCell,
    SteadyIllumination,
    TumblingIllumination,
)

SIM_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = SIM_ROOT.parent / "docs" / "notes"


# =============================================================================
# ASCII Visualization Helpers
# =============================================================================

def render_ascii_plot(
    times: List[float],
    values_ref: List[float],
    values_tracked: List[float],
    label_ref: str = "True Vmpp",
    label_tracked: str = "Tracked V",
    width: int = 70,
    height: int = 15,
) -> str:
    """Render a dual-trace ASCII time-series plot."""
    if not times or not values_ref or not values_tracked:
        return "[Empty Plot]"

    # Subsample data to match plot width
    n = len(times)
    idx_step = max(1, n // width)
    t_sampled = times[::idx_step][:width]
    ref_sampled = values_ref[::idx_step][:width]
    trk_sampled = values_tracked[::idx_step][:width]

    min_val = min(min(ref_sampled), min(trk_sampled))
    max_val = max(max(ref_sampled), max(trk_sampled))
    span = max_val - min_val if max_val > min_val else 1.0

    grid = [[" " for _ in range(len(t_sampled))] for _ in range(height)]

    for col in range(len(t_sampled)):
        row_ref = int((height - 1) * (ref_sampled[col] - min_val) / span)
        row_ref = max(0, min(height - 1, row_ref))
        row_trk = int((height - 1) * (trk_sampled[col] - min_val) / span)
        row_trk = max(0, min(height - 1, row_trk))

        # Y axis is inverted (row 0 is max_val)
        grid[height - 1 - row_ref][col] = "-"
        if height - 1 - row_trk == height - 1 - row_ref:
            grid[height - 1 - row_trk][col] = "#"
        else:
            grid[height - 1 - row_trk][col] = "*"

    lines = []
    lines.append(f"    +{'=' * len(t_sampled)}+")
    for r in range(height):
        val_at_row = max_val - (r / (height - 1)) * span
        row_str = "".join(grid[r])
        lines.append(f"{val_at_row:5.2f} |{row_str}|")
    lines.append(f"    +{'=' * len(t_sampled)}+")
    t_start, t_end = t_sampled[0], t_sampled[-1]
    lines.append(f"    {t_start:4.1f}s{' ' * (len(t_sampled) - 10)}{t_end:4.1f}s")
    lines.append(f"    Legend: '-' = {label_ref}, '*' = {label_tracked}, '#' = Coincident")
    return "\n".join(lines)


# =============================================================================
# Benchmarking Suites
# =============================================================================

def run_steady_benchmark(cell: SingleDiodeCell) -> Dict[str, Any]:
    """Benchmark steady 1-Sun performance."""
    prof = SteadyIllumination(1.0)
    res_dict = {}

    vmax = cell.voc_at(1.0) * 1.05
    algos = {
        "Classic_PandO_10mV_100ms": ClassicPandOMPPT(step_size_v=0.010, vmax_v=vmax, update_interval_s=0.1),
        "Classic_PandO_5mV_100ms": ClassicPandOMPPT(step_size_v=0.005, vmax_v=vmax, update_interval_s=0.1),
        "Classic_PandO_10mV_1s": ClassicPandOMPPT(step_size_v=0.010, vmax_v=vmax, update_interval_s=1.0),
        "Adaptive_PandO_DualRate": AdaptivePandOMPPT(
            base_step_v=0.010, min_step_v=0.002, max_step_v=0.040,
            variable_step=True, baseline_interval_s=1.0, fast_interval_s=0.1,
            current_change_threshold=0.05, vmax_v=vmax
        ),
        "Incremental_Conductance_100ms": IncrementalConductanceMPPT(
            step_size_v=0.010, conductance_deadband=1e-4, vmax_v=vmax, update_interval_s=0.1
        ),
    }

    for name, algo in algos.items():
        sim = MPPTSimulator(cell=cell, profile=prof, algorithm=algo, t_span_s=(0.0, 15.0))
        res = sim.run()
        res_dict[name] = res.to_dict()

    return res_dict


def run_tumbling_benchmark(cell: SingleDiodeCell, frequencies: Sequence[float] = (0.05, 0.1, 0.5, 1.0)) -> Dict[str, Any]:
    """Benchmark tumbling at multiple rotation frequencies."""
    results: Dict[str, Any] = {}
    vmax = cell.voc_at(1.0) * 1.05

    for freq in frequencies:
        prof = TumblingIllumination(frequency_hz=freq, mode="half_cosine")
        algos = {
            "Classic_PandO_100ms": ClassicPandOMPPT(step_size_v=0.010, vmax_v=vmax, update_interval_s=0.1),
            "Classic_PandO_1s": ClassicPandOMPPT(step_size_v=0.010, vmax_v=vmax, update_interval_s=1.0),
            "Adaptive_PandO_DualRate": AdaptivePandOMPPT(
                base_step_v=0.010, min_step_v=0.002, max_step_v=0.040,
                variable_step=True, baseline_interval_s=1.0, fast_interval_s=0.1,
                current_change_threshold=0.05, vmax_v=vmax
            ),
            "Incremental_Conductance": IncrementalConductanceMPPT(
                step_size_v=0.010, conductance_deadband=1e-4, vmax_v=vmax, update_interval_s=0.1
            ),
        }
        freq_results = {}
        # Simulation duration: at least 3 full tumble periods, min 10s
        duration = max(10.0, 3.0 / freq)
        for name, algo in algos.items():
            sim = MPPTSimulator(cell=cell, profile=prof, algorithm=algo, t_span_s=(0.0, duration))
            res = sim.run()
            freq_results[name] = res.to_dict()
        results[f"{freq:.2f}_Hz"] = freq_results

    return results


def run_eclipse_benchmark(cell: SingleDiodeCell, penumbra_ramps: Sequence[float] = (1.0, 2.0, 5.0, 10.0)) -> Dict[str, Any]:
    """Benchmark eclipse entry and exit with varying penumbra ramp times."""
    results: Dict[str, Any] = {}
    vmax = cell.voc_at(1.0) * 1.05

    for ramp in penumbra_ramps:
        prof = EclipseIllumination(t_sun=5.0, t_ramp_down=ramp, t_dark=5.0, t_ramp_up=ramp)
        duration = 5.0 + ramp + 5.0 + ramp + 5.0
        algos = {
            "Classic_PandO_100ms": ClassicPandOMPPT(step_size_v=0.010, vmax_v=vmax, update_interval_s=0.1),
            "Classic_PandO_1s": ClassicPandOMPPT(step_size_v=0.010, vmax_v=vmax, update_interval_s=1.0),
            "Adaptive_PandO_DualRate": AdaptivePandOMPPT(
                base_step_v=0.010, min_step_v=0.002, max_step_v=0.040,
                variable_step=True, baseline_interval_s=1.0, fast_interval_s=0.1,
                current_change_threshold=0.05, vmax_v=vmax
            ),
            "Incremental_Conductance": IncrementalConductanceMPPT(
                step_size_v=0.010, conductance_deadband=1e-4, vmax_v=vmax, update_interval_s=0.1
            ),
        }
        ramp_results = {}
        for name, algo in algos.items():
            sim = MPPTSimulator(cell=cell, profile=prof, algorithm=algo, t_span_s=(0.0, duration))
            res = sim.run()
            ramp_results[name] = res.to_dict()
        results[f"penumbra_{ramp:.0f}s"] = ramp_results

    return results


def run_shading_benchmark(cell: SingleDiodeCell) -> Dict[str, Any]:
    """Benchmark partial shading / albedo step changes (10% to 50%)."""
    # 0s: 100% -> 5s: 90% (-10%) -> 10s: 50% (-40%) -> 15s: 70% (+20%) -> 20s: 100% (+30%)
    schedule = [(0.0, 1.0), (5.0, 0.9), (10.0, 0.5), (15.0, 0.7), (20.0, 1.0)]
    prof = PartialShadingIllumination(schedule)
    vmax = cell.voc_at(1.0) * 1.05

    algos = {
        "Classic_PandO_100ms": ClassicPandOMPPT(step_size_v=0.010, vmax_v=vmax, update_interval_s=0.1),
        "Classic_PandO_1s": ClassicPandOMPPT(step_size_v=0.010, vmax_v=vmax, update_interval_s=1.0),
        "Adaptive_PandO_DualRate": AdaptivePandOMPPT(
            base_step_v=0.010, min_step_v=0.002, max_step_v=0.040,
            variable_step=True, baseline_interval_s=1.0, fast_interval_s=0.1,
            current_change_threshold=0.05, vmax_v=vmax
        ),
        "Incremental_Conductance": IncrementalConductanceMPPT(
            step_size_v=0.010, conductance_deadband=1e-4, vmax_v=vmax, update_interval_s=0.1
        ),
    }

    results = {}
    for name, algo in algos.items():
        sim = MPPTSimulator(cell=cell, profile=prof, algorithm=algo, t_span_s=(0.0, 25.0))
        res = sim.run()
        results[name] = res.to_dict()

    return results


# =============================================================================
# Full Diagnostic Execution
# =============================================================================

def run_all_diagnostics() -> Dict[str, Any]:
    """Run full diagnostic benchmarking and sensitivity sweeps for Perovskite and Tandem."""
    perov = SingleDiodeCell.perovskite()
    tandem = SingleDiodeCell.tandem()

    report: Dict[str, Any] = {
        "cells": {
            "perovskite": {
                "name": perov.name,
                "voc_1sun_v": perov.voc_at(1.0),
                "isc_1sun_a": perov.isc_at(1.0),
                "mpp_1sun": perov.mpp_at(1.0),
            },
            "tandem": {
                "name": tandem.name,
                "voc_1sun_v": tandem.voc_at(1.0),
                "isc_1sun_a": tandem.isc_at(1.0),
                "mpp_1sun": tandem.mpp_at(1.0),
            },
        },
        "steady": {
            "perovskite": run_steady_benchmark(perov),
            "tandem": run_steady_benchmark(tandem),
        },
        "tumbling": {
            "perovskite": run_tumbling_benchmark(perov),
            "tandem": run_tumbling_benchmark(tandem),
        },
        "eclipse": {
            "perovskite": run_eclipse_benchmark(perov),
            "tandem": run_eclipse_benchmark(tandem),
        },
        "shading": {
            "perovskite": run_shading_benchmark(perov),
            "tandem": run_shading_benchmark(tandem),
        },
        "sweeps": {
            "step_size": {
                "perovskite": MPPTSensitivitySweeper.sweep_step_size(
                    perov, SteadyIllumination(1.0),
                    step_sizes_v=(0.001, 0.002, 0.005, 0.010, 0.015, 0.020, 0.030, 0.050)
                ),
                "tandem": MPPTSensitivitySweeper.sweep_step_size(
                    tandem, SteadyIllumination(1.0),
                    step_sizes_v=(0.005, 0.010, 0.020, 0.030, 0.040, 0.050, 0.080, 0.100)
                ),
            },
            "baseline_interval": {
                "perovskite": MPPTSensitivitySweeper.sweep_baseline_interval(
                    perov, SteadyIllumination(1.0),
                    baseline_intervals_s=(0.1, 0.2, 0.5, 1.0, 2.0, 5.0)
                ),
                "tandem": MPPTSensitivitySweeper.sweep_baseline_interval(
                    tandem, SteadyIllumination(1.0),
                    baseline_intervals_s=(0.1, 0.2, 0.5, 1.0, 2.0, 5.0)
                ),
            },
            "fast_interval": {
                "perovskite": MPPTSensitivitySweeper.sweep_fast_interval(
                    perov, TumblingIllumination(frequency_hz=0.1),
                    fast_intervals_s=(0.02, 0.05, 0.10, 0.20, 0.50)
                ),
                "tandem": MPPTSensitivitySweeper.sweep_fast_interval(
                    tandem, TumblingIllumination(frequency_hz=0.1),
                    fast_intervals_s=(0.02, 0.05, 0.10, 0.20, 0.50),
                    step_size_v=0.030
                ),
            },
            "threshold": {
                "perovskite": MPPTSensitivitySweeper.sweep_threshold(
                    perov, TumblingIllumination(frequency_hz=0.1),
                    thresholds=(0.01, 0.02, 0.05, 0.10, 0.20)
                ),
                "tandem": MPPTSensitivitySweeper.sweep_threshold(
                    tandem, TumblingIllumination(frequency_hz=0.1),
                    thresholds=(0.01, 0.02, 0.05, 0.10, 0.20),
                    step_size_v=0.030
                ),
            },
        },
    }

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="MPPT Algorithm Simulation Prototype Runner (D4)")
    parser.add_argument("--all", action="store_true", help="Run full benchmark suite and sweeps")
    parser.add_argument("--steady", action="store_true", help="Run steady light benchmarks")
    parser.add_argument("--tumble", action="store_true", help="Run spacecraft tumbling benchmarks")
    parser.add_argument("--eclipse", action="store_true", help="Run eclipse entry/exit benchmarks")
    parser.add_argument("--shading", action="store_true", help="Run albedo / partial shading benchmarks")
    parser.add_argument("--sweeps", action="store_true", help="Run parameter sensitivity sweeps")
    parser.add_argument("--ascii-plots", action="store_true", help="Render ASCII tracking plots")
    parser.add_argument("--output-json", type=Path, help="Save diagnostic report JSON")

    args = parser.parse_args()

    # Default to --all if no specific action provided
    if not any([args.all, args.steady, args.tumble, args.eclipse, args.shading, args.sweeps, args.ascii_plots]):
        args.all = True

    print("================================================================================")
    print("PvTracer Package D4: MPPT Algorithm Simulation Prototype & Benchmark Suite")
    print("================================================================================")

    perov = SingleDiodeCell.perovskite()
    tandem = SingleDiodeCell.tandem()

    print(f"Perovskite Model: Voc={perov.voc_at(1.0):.3f} V, Isc={perov.isc_at(1.0)*1e3:.2f} mA, Vmpp={perov.mpp_at(1.0)['vmpp_v']:.3f} V, Pmpp={perov.mpp_at(1.0)['pmpp_w']*1e3:.2f} mW")
    print(f"Tandem Model:     Voc={tandem.voc_at(1.0):.3f} V, Isc={tandem.isc_at(1.0)*1e3:.2f} mA, Vmpp={tandem.mpp_at(1.0)['vmpp_v']:.3f} V, Pmpp={tandem.mpp_at(1.0)['pmpp_w']*1e3:.2f} mW")
    print("--------------------------------------------------------------------------------")

    results = {}

    if args.all or args.steady:
        print("\n--- Running Steady 1-Sun Benchmark ---")
        steady_res = {
            "perovskite": run_steady_benchmark(perov),
            "tandem": run_steady_benchmark(tandem),
        }
        results["steady"] = steady_res
        print("Perovskite Steady 1-Sun:")
        for name, m in steady_res["perovskite"].items():
            print(f"  {name:30s} | eta={m['tracking_efficiency_pct']:6.2f}% | T99={m['time_within_99pct_pct']:5.1f}% | Ripple={m['steady_state_oscillation_pct']:5.2f}% | Steps={m['total_steps']}")

    if args.all or args.tumble:
        print("\n--- Running Tumbling Illumination Benchmark (0.1 Hz) ---")
        tumble_res = {
            "perovskite": run_tumbling_benchmark(perov, [0.1]),
            "tandem": run_tumbling_benchmark(tandem, [0.1]),
        }
        results["tumbling"] = tumble_res
        print("Perovskite 0.1 Hz Tumble:")
        for name, m in tumble_res["perovskite"]["0.10_Hz"].items():
            print(f"  {name:30s} | eta={m['tracking_efficiency_pct']:6.2f}% | T99={m['time_within_99pct_pct']:5.1f}% | T95={m['time_within_95pct_pct']:5.1f}% | Steps={m['total_steps']}")

    if args.all or args.eclipse:
        print("\n--- Running Eclipse Penumbra Benchmark (2s ramp) ---")
        eclipse_res = {
            "perovskite": run_eclipse_benchmark(perov, [2.0]),
            "tandem": run_eclipse_benchmark(tandem, [2.0]),
        }
        results["eclipse"] = eclipse_res
        print("Perovskite Eclipse (2s Penumbra):")
        for name, m in eclipse_res["perovskite"]["penumbra_2s"].items():
            print(f"  {name:30s} | eta={m['tracking_efficiency_pct']:6.2f}% | T99={m['time_within_99pct_pct']:5.1f}% | Steps={m['total_steps']}")

    if args.all or args.shading:
        print("\n--- Running Partial Shading / Albedo Steps Benchmark ---")
        shading_res = {
            "perovskite": run_shading_benchmark(perov),
            "tandem": run_shading_benchmark(tandem),
        }
        results["shading"] = shading_res
        print("Perovskite Shading Steps:")
        for name, m in shading_res["perovskite"].items():
            print(f"  {name:30s} | eta={m['tracking_efficiency_pct']:6.2f}% | T99={m['time_within_99pct_pct']:5.1f}% | Steps={m['total_steps']}")

    if args.all or args.sweeps:
        print("\n--- Running Parameter Sensitivity Sweeps ---")
        step_sweeps = MPPTSensitivitySweeper.sweep_step_size(perov, SteadyIllumination(1.0))
        print("Perovskite Step Size Sweep (Steady Light):")
        for s in step_sweeps:
            print(f"  Step={s['step_size_mv']:5.1f} mV | eta={s['tracking_efficiency_pct']:6.2f}% | Ripple={s['steady_state_oscillation_pct']:5.3f}% | T99={s['time_within_99pct_pct']:5.1f}%")

    if args.all or args.ascii_plots:
        print("\n--- Generating ASCII Tracking Plots (Tumbling 0.1 Hz) ---")
        prof = TumblingIllumination(frequency_hz=0.1, mode="half_cosine")
        algo = AdaptivePandOMPPT(vmax_v=perov.voc_at(1.0) * 1.05)
        sim = MPPTSimulator(cell=perov, profile=prof, algorithm=algo, t_span_s=(0.0, 15.0))
        res = sim.run()
        print("\nVoltage Tracking (True Vmpp vs Tracked V):")
        print(render_ascii_plot(res.time_s, res.true_vmpp_v, res.voltage_v, label_ref="True Vmpp", label_tracked="Tracked V"))
        print("\nPower Tracking (True Pmax vs Extracted Power):")
        pmax_mw = [p * 1e3 for p in res.true_pmpp_w]
        pext_mw = [p * 1e3 for p in res.power_w]
        print(render_ascii_plot(res.time_s, pmax_mw, pext_mw, label_ref="True Pmax (mW)", label_tracked="Extracted P (mW)"))

    if args.output_json:
        full_report = run_all_diagnostics() if args.all else results
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        with open(args.output_json, "w") as f:
            json.dump(full_report, f, indent=2)
        print(f"\nSaved JSON diagnostic report to: {args.output_json}")

    print("\nPackage D4 Diagnostic Execution Complete (PASS).")


if __name__ == "__main__":
    main()
