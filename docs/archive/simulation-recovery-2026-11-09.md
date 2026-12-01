# Simulation recovery — 9 November 2026

**Historical record.** The local run artifacts named below were removed
when the [November 13 baseline](../current-iteration.md) replaced them.

Open `analysis/index.html`, choose **Open run folder**, and select
`simulation/runs/verified-baseline-2026-11-09`.
There are 13 completed experiment runs out of 19 requested. Completion means
that the existing characterization checks accepted the output, not that the
circuit meets the engineering specification. Six failed runs were removed;
`suite.json` retains their commands, failure status and deleted paths.
`failure-records.json` preserves the removed runs' results, reasons, manifests
and stderr. The complete rerun took at most 35.61 seconds per experiment
(including multiple simulator invocations).

## What failed and what changed

The previous nominal suite had 6 completed and 13 failed experiments.
Its analysis viewer was correctly displaying recorded unavailability.

1. Tandem's adopted RZ=0 and RZ_PLUS=0 links were represented as resistors.
   ngspice warned that it replaced these with 1e-12 ohm resistances. The
   unchanged tandem step still timed out with a 180-second budget. An isolated
   trial using ideal zero-volt sources for those links removed the stall.
   `channel.cir` now conditionally uses an ideal short when either parameter
   is zero; nonzero resistor values remain unchanged. This preserves the
   adopted electrical topology and component values.
2. The INA190 macro-model also encounters timestep collapse (for example,
   the old perovskite sweep stopped at 28.1028 ms at `xdut.x_ina190.in+_amp`).
   The zero-link correction alone also encountered INA190 timestep collapse.
   Explicit absolute tolerances of 1e-10 A and 1e-5 V completed both channel
   sweeps and steps. Both changes were needed for the successful tandem trial.
3. CLI controls `--abstol-a`, `--vntol-v`, and `--timeout-s` now make these
   numerical settings reproducible. They are written in the deck and recorded
   in run and invocation metadata. Defaults preserve previous behavior.
   The nominal rerun used 120 seconds per invocation, Gear, reltol=1e-4,
   5 us maximum timestep, abstol=1e-10 A, vntol=1e-5 V.

No measurement definitions, observation windows, seeds, reference circuits,
vendor model files or engineering requirements were changed. Existing working
changes in the checkout were preserved. The fixtures and commands match the
previous nominal suite, with the explicit numerical controls above.

Readout, calibrated range, and coupling still fail for both channels. Logs
show timestep collapse or inability to establish the initial operating point,
including INA190 nodes and an OPA333 internal node in coupling. A second suite
with 10x looser absolute tolerances did not recover these six experiments.
These are unresolved model/solver convergence problems, not measured evidence
that the circuit fails a performance requirement. No substitute ideal current
sensor or shortened observation was used to manufacture completion.

## Inspect these results first

All primary measurements below are at 27 C, 3.3 V, seed 0, nominal harness,
Norton source and sweep return. Perovskite uses Voc=1.2 V, Isc=3 mA, C=1 uF;
tandem uses Voc=5.2 V, Isc=17 mA, C=100 nF. The sweeps use 60 points,
1.666667 ms dwell, 20 ms precondition and 20 ms additional observation.
Indices below are zero-based.

| Run in the clean folder | What to inspect | Measured finding |
| --- | --- | --- |
| `perovskite/sweep-zym11v8p` | Points, errors, then trace waveform | Worst averaged tracking error -1.50067 mV at point 1, command 0.943729 V, samples 22.8667–23.1667 ms. At point 59, voltage readout error -0.270633 mV and current readout error -2.48315 uA. |
| `tandem/sweep-5z1m61zx` | Endpoint ringing and readout errors | Worst averaged tracking error +12.8564 mV at point 56, command 0.211525 V, samples 114.533–114.833 ms. Final-transition terminal minimum -75.7073 mV at 118.4742 ms. These values are timestep-sensitive; see below. |
| `perovskite/step-m7mrwgcg` | Tracking versus delay and terminal waveform | 0.6→0.5 V command at 3 ms. Terminal minimum 0.486487 V at 4.05467 ms; late tracking mean +86.646 uV over 8.25–10 ms. |
| `tandem/step-h946c3z6` | Overshoot/undershoot, not only late mean | 2.6→2.166667 V command at 3 ms. Terminal minimum 1.802863 V at 3.08645 ms, or -363.804 mV tracking error. Late mean +96.054 uV over 8.25–10 ms conceals that excursion. |
| `perovskite/compliance-rmhsz3tv` | Zero-command endpoint, point 4 | Terminal +100.409 uV at 2.999749 mA, averaged at 114.4–118 ms. |
| `tandem/compliance-i88kkmpr` | Zero-command endpoint, point 4 | Terminal +166.662 uV at 16.999245 mA, averaged at 114.4–118 ms. |
| `booster/load-step-xz19qzly` | Application/release waveforms | 25 mA application: minimum 243.748 mV in 20–40 ms; release: maximum 256.754 mV in 40–60 ms. Late tracking means +249.659 uV (35–40 ms) and +250.254 uV (55–60 ms). |

Each directory has `run.json`, `case-001/result.json`, and saved waveforms.
Select **Waveforms**, then the trace, and overlay command and terminal voltage;
compare readout against terminal truth separately. Sweep point averages and
continuous transient extrema answer different questions. The result's
`transient` summary covers the final transition; inspect the full waveform
for earlier transitions.

## Numerical confidence and interpretation limits

Halving the maximum timestep to 2.5 us changed perovskite sweep point voltage
by at most 0.340259 uV (point 59) and point current by 0.116941 nA (point 2).
Tightening both absolute tolerances tenfold also completed perovskite, with a
maximum point-voltage difference of 0.048171 uV.

Tandem needs more caution. Halving the timestep changed point voltage by up to
1.914804 mV (point 58) and point current by 9.969312 uA (point 55). Reducing it
again to 1.25 us changed voltage relative to 2.5 us by up to 0.463437 mV
(point 59), and current by 2.672657 uA (point 55). The 1.25 us run shows a
final-transition minimum of -88.2112 mV, and worst averaged tracking error
+13.4384 mV at point 57. Thus the ringing is robust, but the nominal extremum
is not a numerically converged precision claim. Tenfold tighter absolute
tolerances failed to converge for tandem.

The refinement runs are retained under
`simulation/runs/recovery-diagnostics-2026-11-09/half-step/` and
`quarter-step/sweep-i2uw2wiu/`. Raw comparisons are in
`verified-baseline-2026-11-09/numerical-sensitivity.json`.

Both channels' response and loop runs complete, but inspect their **bias**
before interpreting the curves: perovskite reports terminal 0.029576 V for a
0.6 V command; tandem reports 1.446853 V for a 2.6 V command. These are not the
intended normal operating points and disagree with the time-domain behavior.
Do not use their reported margins as normal-operation stability evidence.
Repairing/validating the DC-bias measurement is separate framework work.

The vendor INA190 model notes exclude temperature effects and caution about
accuracy below 5 V; these runs use 3.3 V. Analog simulated readout does not
include ADC/firmware behavior. No full-scale calibration or shared-channel
coupling conclusion is available from this recovered suite.

## Cleanup and validation

Deleted 34 failed run directories across the old nominal suite, old standalone
range runs and recovery attempts, after preserving their failure records.
Also removed six disposable deck-level numerical trials. Successful historical
runs and the framework audit/reference-check directories were retained,
including deliberately invalid reference evidence.

All 23 existing characterization tests passed. All three analysis reader tests
passed. `git diff --check` passed. The clean nominal folder contains 13
manifests with readable case files and no recorded unavailable measurements.
The six missing experiments remain explicitly recorded in the suite index.
