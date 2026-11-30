# Forced-range current calibration

All three baseline builds reached the 80% current reference. Ngspice aborted
each zero-current reference before its required 40 ms endpoint, so each
current fit lacks its low reference pair. Alternate solver settings
produced full-length cutoff traces in all three builds, with +0.629,
+1.638, and +4.459 µA terminal current respectively. The analog current
reading was sensitive to the solver settings.

## Baseline reference pairs

The references used 25 °C, 3.3 V, sweep return, the nominal resistive
harness, zero added leakage, and seed 0. Ngspice 47 used Gear,
`reltol=1e-4`, `abstol=1e-10 A`, `vntol=1e-5 V`, and a 5 µs maximum
timestep. Each point used 20 ms preconditioning and 20 ms observation.
The reported pair is the mean at 34.4, 35.6, 36.8, and 38.0 ms.

| Build | Requested high reference (V, mA) | Measured terminal voltage (V) | Measured terminal current (mA) | Analog current readout (mA) |
| --- | --- | ---: | ---: | ---: |
| Perovskite | 0.750, 2.800 | 0.750091 | +2.799999867 | +2.797509912 |
| Silicon | 1.100, 8.000 | 1.100106 | +7.999999963 | +7.993040501 |
| Tandem | 3.000, 16.000 | 3.000107 | +15.999999963 | +15.986068736 |

| Build | Zero-reference imposed voltage / command (V) | Baseline abort time (ms) | Evidence from the incomplete trace |
| --- | ---: | ---: | --- |
| Perovskite | 0.750 / 0.825 | 38.8602 | Four scheduled samples average +0.630 µA terminal and −1.659 µA analog readout at 0.750 V. |
| Silicon | 1.100 / 1.210 | 0.065592 | Last row at 1.100 V still shows +26.084 mA terminal current and +14.220 mA analog readout after transient initialization. |
| Tandem | 3.000 / 3.300 | 18.2177 | Last row at 3.000 V shows +4.461 µA terminal and −8.325 µA analog readout before acquisition. |

All three logs show failed gmin and source stepping, a transient operating
point fallback, and then `Timestep too small` in the INA190A4 macro-model.
The reported nodes were `x_u6.e1#branch` for perovskite and `cmrr_out` for
silicon and tandem. The range experiment independently attempted four
externally forced voltages at zero current. All twelve of those points
also had simulation errors in the saved baseline.

The fit first requires both reference traces to complete. It then checks
terminal voltage within 5 mV plus 0.2% of voltage full scale and terminal
current within 1% of current full scale. The latter bands are ±35, ±100,
and ±200 µA for perovskite, silicon, and tandem. The baseline error
occurred before those checks. Perovskite's four sample times were present
in its partial trace, and the requirement for full 40 ms coverage still
applies. The silicon and tandem voltage and command fits are available
independently. Perovskite's voltage and command fits lack a separate
`voltage_zero` reference.

[Baseline calibration records](../simulation/runs/baseline-2026-11-13/README.md) ·
[Fixture and fit](../simulation/characterize/forced.py)

## What zero current means here

The 80% source injects current from CELL− to CELL+. At zero current the
fixture instead clamps the remote terminal voltage. It sets the command
5% of voltage full scale above the clamp to drive the sink toward cutoff.
The fixture establishes the terminal voltage. The channel supplies the
analog estimate. `V_truth` measures positive current leaving CELL+
before the force and sense leads split. In the zero-reference deck its
reading is the negative of the voltage source's SPICE branch current.

At cutoff the voltage source still supplies current into the positive
sense network. With CELL− close to the 250 mV bias, the ideal sense branch
draw is approximately `Vcell / (R1 + R2)`, or +0.627 µA, +1.634 µA, and
+4.458 µA respectively. The current adapters already add an estimate of
that bypass current to the decoded shunt reading. Fit the analog estimate
against the measured **signed total terminal current**, including the
residual at the low reference. Forcing the low reference value to 0 A
would bias the fitted offset and slope. Reversing the sign of
`I(V_truth)` would reverse the calibration slope.

[Harness and truth instrument](../simulation/characterize/fixture.py) ·
[Current definition and CAL-02](specification.md#4-definitions-and-calibration)

## Solver diagnostics

The same zero reference aborted in all 33 runs across eleven sets of
numerical controls. The sets included the baseline, ngspice defaults,
one-decade voltage tolerance changes, absolute current tolerances from
10 pA to 10 nA, and maximum steps of 5, 2.5, and 1 µs. The abort times
remained near the original failures. The existing independent forced
reference checks passed, including the analytical offset circuit.

The copies below used the saved zero-reference deck with the same
stimulus, DUT, and sample times. The numerical changes are diagnostic.
The recorded shunt current uses the actual shunt drop. The sense lead
current uses the positive sense harness drop.

| Build and solver change | Terminal current (µA) | Analog current readout (µA) | Shunt / positive sense lead current during acquisition |
| --- | ---: | ---: | ---: |
| Perovskite, Gear with `gmin=1e-10` | +0.629 | −0.483 | +1.94 nA / +0.627 µA |
| Silicon, trapezoidal integration | +1.638 | −4.749 | +3.56 to +3.60 nA / +1.634 µA |
| Silicon, Gear with `gmin=1e-11` | +1.638 | −34.629 | +3.62 to +3.66 nA / +1.635 µA |
| Tandem, trapezoidal integration with explicit initial conditions | +4.459 | −1.394 | +1.67 nA / +4.458 µA |

All four rows reached 40 ms. The residual current falls inside each
build's low-reference band and is dominated by the sense network.
In silicon the terminal current changed by about 0.1 nA between the two
solver runs, while analog readout changed by 29.9 µA. Trapezoidal
integration alone still aborted in perovskite and tandem. One uniform
solver configuration that completes all three builds remains open.

An earlier matched thermal diagnostic substituted an ideal gain-200
monitor for the INA190 at the original 499 kΩ sense input resistance.
It completed silicon's zero reference at +1.638 µA terminal current.
Perovskite still timed out, and tandem aborted at 18.232 ms on the
DMN2024 model's `vfb#branch`. The INA190 error node identifies where
the original solve stopped. The substitution results leave a shared
solver and model interaction to resolve. The INA190 vendor model warns
that behavior below 5 V can disagree with its specifications, which
limits how much the alternate 3.3 V readouts can establish.

[Perovskite monitor run](../simulation/runs/thermal-accuracy/sweep-s7_oy73r/calibration.json) ·
[Silicon monitor run](../simulation/runs/thermal-accuracy/sweep-vppvxfsx/calibration.json) ·
[Tandem monitor run](../simulation/runs/thermal-accuracy/sweep-f5xx_0e0/calibration.json) ·
[Model register](../simulation/models/README.md)

## Next decision

Treat cutoff reachability and the readout transfer as separate verification
questions. First reproduce the half-scale clamp on a prepowered build
with a current-limited Kelvin source. Log signed terminal truth, shunt
drop, and the analog output at the clamp and at the driven 80% reference.
Those pairs can distinguish sense-current residual, sink cutoff, and
monitor offset independently. For SPICE, qualify a common solver path
or a bounded 3.3 V readout model against the same pairs across all three
builds before retaining coefficients. Require full 40 ms coverage and
stable analog reference readings across numerical settings. Consider a
fixture change separately if the bench shows the prescribed low
reference cannot be reproduced safely or repeatably.

## Reproduce the baseline

From the repository root, use ngspice 47 and the existing range CLI.
An incomplete result returns a nonzero status and still writes the
calibration JSON, logs, and partial trace.

```sh
for build in perovskite silicon tandem
do
  python3 -m simulation.characterize.cli "simulation/circuits/$build.json" range \
    --cell "$build" --calibrate --seed 0 --precondition-ms 20 --observation-ms 20 \
    --max-step-us 5 --abstol-a 1e-10 --vntol-v 1e-5 \
    --output "simulation/runs/forced-calibration-diagnosis/$build"
done
python3 -m unittest simulation.characterize.test_forced -v
```

In each run inspect `calibration.json` and
`calibration/current_zero/{run.cir,stderr.log,waveform.dat}`. To reproduce
the solver diagnostics, copy the entire `calibration/current_zero` directory, including
`dependencies/`, to a fresh scratch directory. For the Gear checks insert `.options gmin=1e-10`
(perovskite) or `.options gmin=1e-11` (silicon) before `.control`.
For the trapezoidal checks insert `.options method=trap` before
`.control`. The tandem variant adds the following line just after that
option, and appends `uic` to the existing `tran` command to use these
near-cutoff initial conditions.

```spice
.ic v(cell_p)=3.25 v(cell_n)=0.25 v(xdut.vmeas)=1.29609218437 v(xdut.imeas)=0.25 v(xdut.gate)=0.03
```

In each scratch directory run `ngspice -n -D ngbehavior=psa -b run.cir`.
Check the error log and 40 ms endpoint before sampling the four times
above. New decks resolve dependencies relative to their run directory. To reproduce
the branch-current checks, add `(v(force_p)-v(xdut.drain))/Rshunt` and
`(v(kelvin_p)-v(sense_p))/0.275` as saved vectors, with the build's
actual shunt value in place of `Rshunt`.

[Ngspice manual, transient analysis](https://ngspice.sourceforge.io/docs/ngspice-manual.pdf)
