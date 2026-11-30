# Active circuit design

The active circuit configurations are listed below. These are starting points
for circuit development and resilience analysis. The [engineering
specification](specification.md) defines acceptance and release criteria.

| Build | Adapter | Voltage sense ratio | Shunt | Servo input / capacitor / series resistor, per branch |
| --- | --- | ---: | ---: | --- |
| Perovskite | [perovskite.json](../simulation/circuits/perovskite.json) | 698/499 | 3.01 Ω | 100 kΩ / 47 nF / 9.1 kΩ |
| Tandem | [tandem.json](../simulation/circuits/tandem.json) | 174/499 | 0.511 Ω | 20 kΩ / 100 nF / 1 kΩ |
| Silicon, provisional | [silicon.json](../simulation/circuits/silicon.json) | 174/499 | 1.07 Ω | 20 kΩ / 100 nF / 1 kΩ |

The silicon build uses tandem voltage scaling. The dedicated 475/499
voltage-scale candidate did not complete the previous sweep comparisons.
The shared [booster](../simulation/circuits/booster.json) remains part of the
baseline. All three channels use the same [channel core](../simulation/circuits/channel.cir).

## November 18 design decisions

| Decision | Evidence and next discriminating check |
| --- | --- |
| **Resolve shared-rail coupling before fabrication.** | The 17 mA booster load step moved a held tandem cell by 147 mV. Referencing the servo compensation branch to the switched source reduced the modeled peak to 2.21 mV. The candidate still produced a 406 mV selected-tandem drop at sweep entry. Validate the switching transient before adoption. [Coupled runs](coupling-diagnosis.md) · [Candidate comparison](coupling-path.md) |
| **Retain the adopted sense impedance for now.** | Lower impedance reduces hot leakage error, but at 99.8 kΩ the tandem sense branch took 31.45 µA of 31.59 µA available at a low-light hold point. [Sense-impedance study](sense-impedance-study.md) · [Thermal accuracy](thermal-measurement-accuracy.md) |
| **Keep current calibration open.** | All three builds reached the high-current reference. At cutoff the analog current estimate depends strongly on solver settings. Compare shunt drop, total terminal current and analog output on a powered bench fixture. [Calibration diagnosis](forced-calibration-diagnosis.md) |
| **Test a lower-power VCOMP bleed.** | The 270 Ω candidate saved 5.20 mW at nominal idle. Verify coupled behavior and actual eight-channel return current. [Bleed trade](booster-bleed-study.md) · [Board power budget](power-budget.md) |
| **Revise the recovered ADC layout before reuse.** | The nearest reference capacitor pads are 11.76 and 19.07 mm from the ADC REF pins. The silicon current path also needs more analog headroom at full scale. [Acquisition review](acquisition-review.md) |
| **Preserve independent reference measurement and load shutdown.** | Published radiation data reviewed so far leave the shared baseline parts open. The absolute reference and shutdown paths affect every cell. [Parts evidence](radiation-parts.md) · [Thermal and radiation plan](thermal-radiation-plan.md) |

## November 13 comparison baseline

The historical bundle is local to the machine that generated it. From a clean
checkout, reproduce its 25 runs and 46 cases with the current circuit files:

```sh
python3 -m simulation.recipes.nov13_baseline
```

Select `simulation/runs/nov13-replay` in the [workbench](../analysis/index.html).
Use `--build tandem` to repeat one build. Each invocation writes fresh run
directories and finishes the grid even if a measurement is unavailable. A
nonzero exit means at least one measurement was unavailable. Git checkpoint
`a51ff95` identifies the original circuit sources. The November 13 results
below include partial runs.

The fast sweeps below use the 1 µF Norton fixture at the stated maximum source
current, nominal harness, 27 °C, 3.3 V, seed 0, and 1.667 ms dwell. The
zero-command reading averages four samples 1.2–1.5 ms after the update. Minima
include the final observation hold. Settling uses a separate 20 ms-dwell sweep.

| Build | Sampled point 59 | Minimum on final step | Worst settling at 1 µF |
| --- | ---: | --- | --- |
| Perovskite | +0.188 mV at 3.000 mA | +0.101 mV at +4.543 ms | 0.766 ms at point 1, 0.9437 V |
| Silicon | +0.252 mV at 8.500 mA | −3.052 mV at +0.483 ms | 0.893 ms at point 1, 1.4942 V |
| Tandem | +0.312 mV at 17.003 mA | −13.807 mV at +0.431 ms | 1.288 ms at point 1, 4.0895 V |

- At 1 nF, perovskite reached −4.183 mV 0.020 ms after the final fast-sweep
  update and took up to 1.694 ms to settle in the separate 20 ms-dwell run.
- At 100 nF and 10% nominal source current, tandem reached −17.076 mV
  0.149 ms after the final update. Its 1 µF low-current case was unavailable.
- At 10 µF, the perovskite and silicon fast endpoints were −3.031 mV and
  −8.490 mV respectively. The perovskite result required a 2.5 µs maximum
  timestep. Tandem was unavailable at both 5 and 2.5 µs.
- Both channel-coupling runs and the perovskite hold step were unavailable.
  The silicon and tandem channel loop runs solved at 0.684 V and 1.447 V
  for 0.950 V and 2.600 V commands. The perovskite loop yielded no usable
  return ratio. Forced range measurements are partial, with current
  calibration unavailable for all three builds.

The fast sweeps and hold steps use an ideal 250 mV return rail. The coupled
fixture includes the modeled booster, supply resistance, and ground
resistance. The channel models use private ideal bias sources and analog
readout. The November 8–11 notes record historical measurements from earlier
builds and framework versions. The prototype hardware and controller source
are recoverable from Git checkpoint `edd152e`.
