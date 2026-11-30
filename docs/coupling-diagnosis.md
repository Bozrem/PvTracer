# Two-channel coupling diagnosis — 18 November 2026

The nominal tandem sweep disturbed a perovskite victim by 12.74 mV peak on
entry and 12.09 mV on return to hold. The separate 17 mA booster load step
disturbed a tandem victim by about 147 mV peak while VCOMP moved about 4.4 mV.
The victim voltage is the limiting measurement in these cases. Review the
channel's response to VCOMP before relying on standalone booster performance
for the eight-channel design.

## What completed

All four scenarios in the archived pair stopped before the first transient
timepoint. The perovskite-aggressor logs identified an INA190 input node
and the tandem-aggressor logs identified an INA190 enable-control diode.
Changing tolerances, maximum timestep, or solver settings yielded no
complete normal-start run. One replay with altered GMIN and shunt
conductance advanced to 36.8 µs, before the 20 ms event. A simplified current
monitor by itself still left operating-point failures elsewhere in the
circuit. See the archived
[perovskite](../simulation/runs/baseline-2026-11-13/perovskite/coupling-x0_pnd1d/run.json)
and [tandem](../simulation/runs/baseline-2026-11-13/tandem/coupling-v1gowlee/run.json)
manifests.

With explicit initial voltages and ngspice transient `uic`, the baseline
tandem-aggressor sweep and both 17 mA load scenarios reached the full 140 ms
stop with the existing booster, channels, and vendor models. The reverse
sweep still aborts at 20.0265 ms, about 26.5 µs after entry into sweep. Its
partial waveform reaches 8.97 mA of aggressor terminal current. At that
current the perovskite shunt and gain would require roughly 5.65 V of
linear INA190 output including the 250 mV reference. The simulation runs at
3.3 V, where the [model register](../simulation/models/README.md) already
documents INA190 limitations. These observations locate a useful test point
for the current-sense saturation model.

## Measured disturbances

Nominal Norton fixtures used 1.20 V/3.0 mA/1 µF for perovskite and
5.20 V/17 mA/100 nF for tandem, at 27 °C, 3.3 V, 0.1 Ω shared supply and
0.01 Ω shared ground. Both directions used the nominal harness, seed 0,
zero jitter, 1.667 ms dwell, 20 ms preconditioning, and 20 ms observation
after restoration. The application and release timestamps were 20 and
120 ms. Before application, the tandem-aggressor pair reached 4.160075 V
and 0.600079 V against 4.16 V and 0.60 V commands. The reverse pair reached
about 0.960079 V and 2.600074 V against 0.96 V and 2.60 V commands. The held
victim varied by less than 0.001 mV peak-to-peak over 15–20 ms in both pairs.

Signed changes are relative to the pre-event value. Times are delays from
the start of each application's or release's observation window. The maximum
absolute terminal deviation from +1 ms onward occurred at +1 ms in every
completed row. Current and rail peaks use their own waveform times.

| Disturbance and victim | Terminal peak, mV @ ms | Terminal from +1 ms, mV | Analog readout current peak, µA @ ms | VCOMP peak, mV @ ms |
| --- | ---: | ---: | ---: | ---: |
| Tandem enters sweep, perovskite | −12.74 @ 0.165 | +2.10 | +185.9 @ 0.020 | −7.09 @ 0.012 |
| Tandem restores hold, perovskite | +12.09 @ 0.186 | −3.91 | −126.5 @ 0.051 | +4.42 @ 0.049 |
| 17 mA applied, perovskite | −12.11 @ 0.188 | +3.90 | +126.8 @ 0.048 | −4.42 @ 0.048 |
| 17 mA released, perovskite | +12.10 @ 0.187 | −3.89 | −126.5 @ 0.052 | +4.43 @ 0.049 |
| 17 mA applied, tandem | −147.02 @ 0.053 | +3.88 | +705.5 @ 0.031 | −4.42 @ 0.048 |
| 17 mA released, tandem | +146.47 @ 0.052 | −3.88 | −702.1 @ 0.033 | +4.43 @ 0.049 |

The perovskite victim had about −1.08 µA static analog current-readout error
at its 1.50 mA hold, and tandem about −5.74 µA at its 8.50 mA hold. The
tandem sweep produced a worst shared-supply change of −2.66 mV at +0.013 ms.
The aggressor terminal current, including the cell capacitance's transient
contribution, reached 70.14 mA at +1.93 µs after sweep entry.
See the [tandem-aggressor](../simulation/runs/coupling-diagnosis/coupling-cjcxv_nx/run.json)
and [perovskite-aggressor](../simulation/runs/coupling-diagnosis/coupling-_0uo05vw/run.json)
runs for signed extrema and times on all signals.

A model diagnostic substituted ideal 200 V/V current monitors on both
channels, retaining both voltage servos and the adopted booster. The reverse
sweep then completed. At 5 and 2.5 µs it gave roughly −69.5 mV on entry and
+26.0 mV on return, with −2.71 mV and −0.69 mV remaining at +1 ms. These are
terminal-voltage sensitivities to the return transitions. The diagnostic
current monitors omit loading, bandwidth, saturation, and supply current, so
only the terminal and rail behavior is used here. See the
[5 µs](../simulation/runs/coupling-diagnosis/coupling-qcnngv0_/run.json)
and [2.5 µs](../simulation/runs/coupling-diagnosis/coupling-r37ijksx/run.json) runs.
To reproduce the diagnostic, generate the two `*-linear-1.json` adapters with
[prepare_thermal_diagnostics.py](../simulation/circuits/prepare_thermal_diagnostics.py).
Use the same coupling command with those adapters, explicit
`--cell perovskite --victim-cell tandem`, and the perovskite-aggressor
initialization file with its `.x_ina190.` node entries removed.

The [DYN-04 thresholds](specification.md) are 5 mV peak and 1 mV from 1 ms
onward. All completed baseline rows exceed both at the modeled mid-curve
hold. This fixture uses private ideal VBIAS sources, lumped resistive supply
and ground, and analog readouts. Reference loading, PCB distribution, ADC
and mux activity, other hold states, and the eight-channel population still
require coverage under VER-03 and VER-04.

## Repeat the numerical diagnostic

Run from the repository root with ngspice 47. The CLI records the
initialization input hash and mode in the run manifest and the exact node
voltages in the case result and prepared deck. `uic` skips the ordinary DC
operating-point calculation. It sets an estimated conditioned state before
the existing 20 ms precondition. Hardware power-up requires its own stimulus.
The JSON files refer to internal nodes of these specific models. They set
the booster reservoir capacitor ESR-end nodes to local ground, initialize
the servo feedback RC nodes from the estimated hold bias and VBIAS, and
estimate the cell terminal and model-internal midrail and enable voltages.

```sh
for aggressor in tandem perovskite; do
  if [ "$aggressor" = tandem ]; then victim=perovskite; else victim=tandem; fi
  python3 -m simulation.characterize.cli "simulation/circuits/$aggressor.json" coupling \
    --victim "simulation/circuits/$victim.json" \
    --initial-conditions "simulation/circuits/candidates/coupling-initialization/$aggressor-aggressor.json" \
    --max-step-us 5 --abstol-a 1e-10 --vntol-v 1e-5 --timeout-s 60
done
```

The reverse command exits with status 1 for the incomplete sweep and stores
the complete load-step result in the same run.

The original 5 µs initialization used discharged reservoir and servo
compensation capacitors. Precharging these capacitors to the modeled hold
bias changed the perovskite victim peaks by less than 0.001 mV. The monitored
tandem-victim load peak changed by less than 0.1 mV. Halving the maximum
timestep changed the perovskite victim peaks by less than 0.005 mV and the
tandem victim load peak by 0.37 mV. See the
[2.5 µs tandem-aggressor](../simulation/runs/coupling-diagnosis/coupling-knzlu6sw/run.json)
and [2.5 µs perovskite-aggressor](../simulation/runs/coupling-diagnosis/coupling-i_64m_w5/run.json)
runs. The reverse sweep stopped at effectively the same time with both
capacitor states and with 5, 2.5, and 1.25 µs maximum timesteps. The archived
normal-start cases and the forced-initial-state runs have different solver
conditions.
