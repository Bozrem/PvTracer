# PvTracer measurement accuracy over temperature

17 November 2026 · Pre-fabrication evaluation

The current 499 kΩ sense inputs are sensitive enough that a change of
1 nA at each input can move measured voltage by 0.998 mV. The entire
pre-fabrication allowance at zero volts is 0.750 mV. The shared 250 mV
VBIAS divider is another independent risk. With two individual 25 ppm/°C
resistors drifting in opposite directions, the divider alone can move the
silicon or tandem reading by 1.29 mV at zero. Room-temperature calibration
removes the initial offset. These shifts develop after calibration.

A fivefold reduction in sense-network impedance reduced the measured
leakage sensitivity by the expected factor in silicon and tandem diagnostic
runs. The same circuit variant lost regulation at the top of the modeled
silicon sweep at 1% photocurrent. Use the lower-impedance circuit to size
the problem and prioritize layout, resistor tracking, and shared-bias
accuracy before selecting stuffing.

## Conditions and evidence

Use the [engineering specification](specification.md) and
[adopted analog baseline](current-iteration.md). Accuracy applies at −15,
25, and +65 °C with one calibration at 25 °C and 3.3 V. Express drift
relative to that calibration for each component's actual temperature
change. This pass uses uniform ±40 °C local changes for the arithmetic and
calls out differential temperature sensitivity separately. The existing
plan covers operating-temperature prediction, dissipation, and radiation.
Use an artificial cell source or independent Kelvin instruments so that
changes in the coupon's own IV curve are observable separately from
changes in the tracer. [Thermal and radiation plan](thermal-radiation-plan.md)

Track three errors independently per CAL-01. Voltage and total current
readout errors are reported minus independently measured terminal truth.
Command error is true terminal voltage minus requested voltage when the
sink can regulate. Use the same acceptance window for truth and reported
samples. Keep the 0 V sweep endpoint and the continuous reverse-voltage
minimum as separate results. Repeat in hold where attainable.

| Channel | Electronics full scale | Sense gain `g` | Shunt | Voltage allowance at 0 / full scale, after ACC-07 | Current allowance at 0 / full scale, after ACC-07 |
| --- | --- | ---: | ---: | ---: | ---: |
| Perovskite | 1.50 V / 3.5 mA | 1.39880 | 3.01 Ω | 0.750 / 3.000 mV | 5.25 / 11.81 µA |
| Silicon, provisional | 2.20 V / 10 mA | 0.34870 | 1.07 Ω | 0.750 / 4.050 mV | 15.00 / 33.75 µA |
| Tandem | 6.00 V / 20 mA | 0.34870 | 0.511 Ω | 0.750 / 9.750 mV | 30.00 / 67.50 µA |

## Voltage sensitivity after a 25 °C calibration

For a matched voltage-sense stage in its linear range, the leakage term
referred to the cell is `Rin × (ΔI− − ΔI+)`. Currents are positive when
drawn out of the amplifier input node. `ΔI` denotes the **change** from
the calibration state. Equal currents cancel to first order. With 499 kΩ,
an increase of 1 nA at one node and a decrease of 1 nA at the other give
0.998 mV of either polarity. If each node can swing from one extreme at
calibration to the opposite extreme in service, the corresponding
difference doubles. SIM-05 requires board leakage in addition to IC bias.
The OPA2333's ±200 pA input-bias maximum is specified at 25 °C, with
typical bias given over temperature. Retain an independently bounded
hot/cold differential bias term. The stage's 2 µV input-offset drift
over 40 °C, based on 0.05 µV/°C, becomes 3.4 µV cell-referred in perovskite
or 7.7 µV in silicon and tandem. [OPA2333 datasheet](https://www.ti.com/lit/ds/symlink/opa2333.pdf)

For resistor drift, let `ε+` and `ε−` be fractional changes in the
positive and negative branch ratios `Rf/Rin`. Let `U = Vsense− − VBIAS`.
At the nominal matched ratio the first-order residual in cell volts is

```text
ΔVratio = ((Vcell + U) × ε+ + (g × Vcell − U) × ε−) / (1 + g)
```

This includes common-mode conversion, which remains at zero cell
voltage when `U` differs from zero. For example, `U = −25 mV` with
two adverse ±2,000 ppm ratio changes adds 0.042 mV at zero for perovskite
and 0.074 mV for silicon and tandem. At full scale, two independent
25 ppm/°C parts per ratio can give 2,000 ppm on both ratios after 40 °C.
That alone consumes 3.0, 4.4, and 12.0 mV respectively. With guaranteed
5 ppm/°C ratio tracking the corresponding amounts are 0.30, 0.44, and
1.20 mV. Apply the tracking limit to the **effective** parallel networks
as stuffed. Common temperature drift cancels only to the extent the
ratios track. One 25 ppm/°C resistor running 10 °C hotter than its partner
can introduce another 250 ppm before branch weighting.

## Bias, converters, and current

The historical two-channel schematic and netlist at
[`edd152e`](https://github.com/Bozrem/PvTracer/tree/edd152e/hardware)
show the topology used here. The AD5676R raw reference supplies the DAC's
scale, feeds the 90 kΩ / 10 kΩ VBIAS divider, and is buffered at gain
1.024 for the ADS8866s. The existing channel SPICE fixtures use a private
ideal VBIAS and an analog decode. Verify the final integrated schematic
against this topology before carrying these calculations forward.

- **Shared raw reference.** If its fractional change is `p`, both DAC
  and VBIAS move together. With otherwise ideal branches, a fixed DAC
  code shifts true regulated voltage by approximately `+p × Vcommand`.
  At a fixed true terminal voltage, the room-temperature ADC conversion
  shifts reported voltage by `−p × Vcell`. The bias contribution from
  the same raw-reference change cancels in this readout to first order.
  At a regulated point the ADC can therefore report the expected value
  while terminal truth moves. The AD5676R B-grade TSSOP 5 ppm/°C maximum
  is a box specification over −40 to +125 °C. The conservative
  calibration-to-corner excursion used here is 825 ppm. A linear
  5 ppm/°C scenario over 40 °C is 200 ppm, or 1.20 mV at 6 V, and needs
  evidence before using it as a bound. [AD5676R datasheet, Table 3 and reference TC definition](https://www.analog.com/media/en/technical-documentation/data-sheets/AD5672R_5676R.pdf)
- **Independent VBIAS drift.** The 0.10 divider's relative change is
  about `0.9 × (ΔRbottom/Rbottom − ΔRtop/Rtop)`. Adverse individual
  ±25 ppm/°C parts move 0.250 V by up to 450 µV in 40 °C. Voltage readout
  sees that shift divided by `g` and command tracking sees the opposite
  sign. With 5 ppm/°C divider tracking the 450 µV becomes 45 µV, or
  0.032 mV perovskite and 0.129 mV silicon/tandem. An independent VBIAS
  shift also appears in current divided by `200 × Rshunt`. A contemporaneous
  VBIAS mux reading could help remove offset drift if its transfer and
  settling are verified. A VBIAS or half-reference reading derived from
  the DAC's reference cannot verify absolute gain. [CAL-03 and ARCH-07](specification.md)
- **ADC/reference branch.** An independent fractional ADC-reference
  increase `q` shifts the converted analog signal by
  `−q × (VBIAS + signal)` before cell scaling, so it matters even at
  zero. With two nominal 25 ppm/°C gain-setting resistors at adverse
  drift, the 1.024 stage contributes 46.9 ppm over 40 °C. The OPA2310
  datasheet lists **typical** 0.5 µV/°C input-offset drift at its stated
  ground common-mode test point. Using that as a scenario gives 20 µV
  for each follower and 8 ppm through the reference buffer. The ADS8866
  lists typical offset and gain drift of 1.5 µV/°C and 0.15 ppm/°C
  (60 µV and 6 ppm here). Verify these in the circuit at 2.56 V
  reference, 3.135–3.465 V supply, and the actual input common mode.
  Keep mux leakage times the impedance seen at its pins, driver offset
  and settling, reference droop, INL and quantization visible. Mux
  leakage on driven, buffered nets has a different transfer than
  leakage directly into the high-impedance sense amplifier inputs.
  [OPA2310 §6.7](https://www.ti.com/lit/ds/symlink/opa2310.pdf) ·
  [ADS8866 §§7.3–7.5](https://www.ti.com/lit/ds/symlink/ads8866.pdf) ·
  [TMUX1108 electrical characteristics](https://www.ti.com/lit/ds/symlink/tmux1108.pdf)
- **Current.** The 25 ppm/°C shunt allocation and INA190 gain drift
  of 7 ppm/°C contribute up to 1,000 and 280 ppm respectively over
  40 °C. The INA190's 80 nV/°C input-offset drift corresponds to 3.2 µV
  across the shunt or 1.06, 2.99, and 6.26 µA by channel. A separate
  1 µV parasitic voltage at the shunt tap is another 0.33, 0.93, and
  1.96 µA. Budget the actual Kelvin pickup, contact resistance drift,
  temperature gradients, bypass-current correction, and common-mode
  and supply rejection. The proportional terms apply to shunt current.
  The subtotal below uses full-scale terminal current as an approximation
  for full-scale shunt current. [INA190 §6.5](https://www.ti.com/lit/ds/symlink/ina190.pdf) ·
  [PCB-02 and CAL-01](specification.md)

At electronics full scale the nominal analog V/I outputs leave
51.8/43.0 mV of headroom to the 2.40 V ceiling in perovskite, 1,382.9/10.0 mV
in provisional silicon, and 57.8/106.0 mV in tandem. Check silicon
current headroom with simultaneous initial and hot tolerances before
calibration. Calibration cannot recover a clipped sample. For command,
the AD5676R TSSOP offset drift of 1 µV/°C is typical and corresponds to
0.029 mV perovskite or 0.115 mV silicon/tandem over 40 °C. Retain DAC gain
variation, code-dependent INL, independent bias drift, and the servo
offset in command and endpoint analysis. At DC, two adverse 1 nA
changes at the servo inputs produce `2 × Rin_servo × 1 nA / g`, or
0.143 mV perovskite and 0.115 mV silicon/tandem. This shifts command
tracking through the servo resistors. The sense-input term also shifts
tracking through feedback and appears independently in voltage readout.
Near zero, a shift into negative terminal voltage can fail ACC-04 even
when its magnitude is below 1 mV.

### Illustrative adverse subtotals

Both cases include the 825 ppm shared-reference excursion, the
reference-branch estimates above, and the OPA2310 and ADC typical
scenarios. For the sense ratio term `U = −25 mV`. The first case uses
independent 25 ppm/°C resistors for the sense network and VBIAS divider.
The second uses 5 ppm/°C tracking for both and 99.8 kΩ sense inputs.
Both inject ±1 nA per input relative to calibration. The second case
is a sensitivity check using possible design changes. The totals are
linear adverse sums for the listed terms. ACC-06 still needs bounded IC
bias, noise, calibration uncertainty, converter residuals, and the
remaining terms described above. Values and allowances are cell-referred.

| Channel | Voltage subtotal, independent, 0 / full scale (mV) | Voltage subtotal, matched and 99.8 kΩ, 0 / full scale (mV) | Current subtotal, independent, 0 / full scale (µA) | Current subtotal, matched divider, 0 / full scale (µA) |
| --- | ---: | ---: | ---: | ---: |
| Perovskite | 1.447 / 5.734 | 0.322 / 1.946 | 2.00 / 9.58 | 1.33 / 8.91 |
| Silicon, provisional | 2.701 / 8.976 | 0.674 / 3.056 | 5.63 / 27.29 | 3.74 / 25.40 |
| Tandem | 2.701 / 19.942 | 0.674 / 7.182 | 11.79 / 55.11 | 7.83 / 51.15 |

At zero volts for silicon/tandem, the matched lower-impedance example
leaves only 0.076 mV. Even if every omitted systematic error were zero,
three-sigma noise would require σ ≤ 0.025 mV there. Meeting only the
ACC-05 noise limit would consume the entire ACC-07 allowance at zero.
An example leakage allocation of 0.250 mV permits at most 0.25 nA per
node at 499 kΩ, or 1.25 nA at 99.8 kΩ, for equal adverse contributions.
Use that trade to set the required residual after any layout or correction
changes.

## Existing SPICE experiments

Ngspice 47, Gear, `reltol=1e-4`, `abstol=1e-10 A`, and
`vntol=1e-5 V` were used for the main comparisons. The fast sweeps used
3.3 V, nominal resistive harness, Norton cell with unchanged IV parameters,
1 µF, seed 0, zero jitter, and 5 µs maximum timestep unless noted. The
booster was tested separately. Run manifests and waveforms are in the
local [thermal-accuracy run folder](../simulation/runs/thermal-accuracy/),
which Git ignores.

The vendor-INA builds failed at both −15 and +65 °C in all three channels
at 1 µF, with startup errors inside the INA190 macro-model. A 2.5 µs
retry with relaxed absolute tolerances also failed. At 25 °C, silicon
and tandem completed, with +0.252 and +0.310 mV true endpoints.
Perovskite failed at 25 °C and reproduced the prior +0.188 mV endpoint
at 27 °C. These runs establish model/solver availability. The INA190
macro-model explicitly omits temperature effects. Some perovskite cases
also failed around the MOSFET macro-model after removing the INA190.
[Perovskite](../simulation/runs/thermal-accuracy/sweep-abqonyl5/run.json) ·
[Silicon](../simulation/runs/thermal-accuracy/sweep-6wpdzmh4/run.json) ·
[Tandem](../simulation/runs/thermal-accuracy/sweep-r86od2fa/run.json) ·
[27 °C control](../simulation/runs/thermal-accuracy/sweep-xxijcs1c/run.json)

### Controlled leakage injection, +65 °C

A diagnostic adapter replaces the INA190 with an unloaded, ideal gain-200
current readout. The 99.8 kΩ variant divides the active sense resistors
by five and changes the matched feedback capacitors from 100 to 500 pF
to preserve their nominal feedback RC. It preserves the voltage gain and
updates the nominal bypass-current correction. IC thermal drift and the
ADC/DAC chain are still open. Both fixture signs represent a change from
zero added leakage at calibration. The table applies only the available
clean 25 °C voltage fit in post-processing, using the existing forced
protocol. Current fits were incomplete and the sweep commands are the
original uncorrected commands.

| Build / fixture | True terminal voltage at point 59 (mV) | Voltage readout error after retained fit (mV) | Minimum after final update (mV, delay) |
| --- | ---: | ---: | --- |
| Silicon 499 kΩ, clean | +0.257 | −0.001 | −3.016 at 0.490 ms |
| Silicon 499 kΩ, positive / negative | −0.741 / +1.255 | +0.997 / −0.999 | −4.015 / −2.018 at 0.490 ms |
| Silicon 99.8 kΩ, clean / positive | +0.200 / +0.001 | −0.001 / +0.198 | −3.065 / −3.264 at 0.490 ms |
| Tandem 499 kΩ, clean | +0.351 | +0.066 | −13.755 at 0.433 ms |
| Tandem 499 kΩ, positive / negative | −0.647 / +1.349 | +1.064 / −0.932 | −14.753 / −12.757 at 0.433 ms |
| Tandem 99.8 kΩ, positive | +0.096 | +0.265 | −13.984 at 0.433 ms |

Point 59 averages four samples 1.2–1.5 ms after the 0 V update
(at 118.333 ms). Terminal current is approximately 8.50 mA for silicon
and 17.00 mA for tandem. The two leakage polarities moved tandem terminal
truth by −0.998 and +0.998 mV relative to clean. Its analog reading
stayed at about +0.331 mV before applying the stored fit in all three
cases. The 99.8 kΩ tandem clean corner did not converge. At a matched
2.5 µs maximum timestep, the two leakage polarities on that variant
differed by 0.399 mV in terminal voltage versus 1.996 mV at 499 kΩ.
[Silicon clean](../simulation/runs/thermal-accuracy/sweep-vppvxfsx/run.json) ·
[Silicon positive](../simulation/runs/thermal-accuracy/sweep-f481m7ou/run.json) ·
[Silicon negative](../simulation/runs/thermal-accuracy/sweep-svjm1tft/run.json) ·
[Silicon 99.8 kΩ clean](../simulation/runs/thermal-accuracy/sweep-po8zz3h7/run.json) ·
[Silicon 99.8 kΩ positive](../simulation/runs/thermal-accuracy/sweep-fqiy4fpl/run.json) ·
[Tandem clean](../simulation/runs/thermal-accuracy/sweep-f5xx_0e0/run.json) ·
[Tandem positive](../simulation/runs/thermal-accuracy/sweep-sezya7zu/run.json) ·
[Tandem negative](../simulation/runs/thermal-accuracy/sweep-b76ydiqc/run.json) ·
[Tandem 99.8 kΩ positive](../simulation/runs/thermal-accuracy/sweep-bsjnid4t/run.json) ·
[Tandem 2.5 µs, 499 kΩ positive](../simulation/runs/thermal-accuracy/sweep-qe7hj3oq/run.json) ·
[499 kΩ negative](../simulation/runs/thermal-accuracy/sweep-kfz1lcbm/run.json) ·
[99.8 kΩ positive](../simulation/runs/thermal-accuracy/sweep-36fh_px_/run.json) ·
[99.8 kΩ negative](../simulation/runs/thermal-accuracy/sweep-4okqp0tw/run.json)

Perovskite hot leakage sweeps were unavailable. The existing forced
`range` experiment did provide a matched clamped-zero-voltage pair at
+65 °C. With about 0.135 µA of residual terminal current, its raw
voltage readout moved from −0.068 to +0.930 mV, a +0.998 mV shift
over the same 34.4–38.0 ms sample window. This confirms the static
voltage-path sensitivity while the hot sweep dynamics remain open.
[Perovskite clean](../simulation/runs/thermal-accuracy/range-v6umgzf0/run.json) ·
[Perovskite positive](../simulation/runs/thermal-accuracy/range-hif2_3gb/run.json)

### Loading trade and shared return

At each stated maximum cell voltage with `U` near zero, sense-network
current increases from 1.00 to 5.01 µA perovskite, 2.82 to 14.12 µA
silicon, and 7.73 to 38.63 µA tandem in the 99.8 kΩ example. The
larger values are 17%, 17%, and 23% of a 1%-photocurrent source at
those voltages. The sense branch changes the operating point as well
as contributing to total terminal current.

In the clean silicon diagnostic sweep at +65 °C, 1% nominal photocurrent
(85 µA) and 100 nF, the 1.520 V first command gave 1.5201 V and 17.00 µA
with 499 kΩ. At 99.8 kΩ it gave 1.6268 V and 12.22 µA. The worst
sampled command error was +209.9 mV at point 4 (1.41695 V requested,
1.62686 V measured at 27.867–28.167 ms). The ACC-03 limit at that command
is 7.83 mV where attainable. Regulation resumed at point 5
in this diagnostic. The 27 °C run showed a similar early deviation.
Perovskite and tandem 1%-photocurrent cases were unavailable. This is
enough to make low-light regulation a condition for freezing a lower
impedance. Near cutoff, firmware must retain actual Kelvin readings
and flag unattainable commands. [499 kΩ](../simulation/runs/thermal-accuracy/sweep-83agpb85/run.json) ·
[99.8 kΩ](../simulation/runs/thermal-accuracy/sweep-dwmol8xj/run.json)

For the standalone booster, the cold 0→25 mA step reached −6.272 mV
relative to 250 mV at 0.047 ms after application. Release reached
+6.768 mV at 0.049 ms. At +65 °C those excursions were −6.241 mV
at 0.051 ms and +6.747 mV at 0.049 ms. The small difference only
covers the installed electrical models and fixed capacitors. It leaves
capacitor effective value/ESR, integrated references and victim-channel
accuracy open. The TS5A3159 datasheet's 2.1 Ω peak resistance
bound at the 3 V test supply is a useful headroom screen. Relative to
the model's 1 Ω, that adds 22 mV load-path drop at 20 mA. Use the
actual switch signal, temperature, and supply to bound its effect
on compliance. For settling, characterize actual compensation parts
and gradients, with capacitance and ESR at bias for the booster.
[Booster run](../simulation/runs/thermal-accuracy/load-step-cveyoc_o/run.json) ·
[TS5A3159 §7.7](https://www.ti.com/lit/ds/symlink/ts5a3159.pdf)

## Work that can change the first board

1. **Set the voltage input leakage and tracking targets.** Specify
   effective ≤5 ppm/°C ratio tracking for the sense branches and
   VBIAS divider. Ask for orderable parts or same-process evidence
   at the actual ratios. Review spacing, cleanability, nearby rail
   voltages, and guard feasibility at all four exposed high-impedance
   nodes. Use a low-cost coupon with the intended PCB finish,
   assembly residues, and coating if applicable. Measure the hot
   polarity and voltage dependence with a guarded setup or through
   a characterized amplifier. A direct meter or scope connection
   to a sense input can dominate the leakage under test.
2. **Test the actual reference and converter chain before layout
   freeze where breakouts or lab hardware are available.** Measure
   raw reference, VBIAS, ADC reference at both converter pins,
   voltage/current codes, and DAC output against an external
   standard at 25, −15, and +65 °C and return to 25 °C. Hold a
   true zero and a mid/full-scale input. Check silicon current
   headroom at the hot supply endpoints. Use the actual mux
   selection and ADC acquisition sequence to measure the residual
   at the end of the specified window. Measure repeatability near
   zero as well as gain across range.
3. **Run matched circuit candidates before changing stuffing.**
   Retain 25 °C voltage, current, and command coefficients per
   channel. Exercise minimum, middle, and maximum supply, with
   clean, one-node, both-polarity, resistive and servo-input leakage
   fixtures at cold and hot. Start with actual resistor ratios,
   shunts, vendor-bounded bias models, and capacitor effective
   values. Add candidate sweeps at 1% and 10% photocurrent near
   cutoff, at the zero endpoint with high current, and with a
   channel holding while another sweeps. Include local
   temperature differences across sense/shunt/reference networks.
   Keep complete waveforms and reject unavailable calibration or
   truncated runs as release evidence.
4. **Validate the eventual engineering article with one room
   calibration.** Let board and fixture temperatures stabilize,
   record the local shunt and precision-area temperatures, and
   repeat zero, 5%, 50%, and full-scale checks using actual
   remote Kelvin truth. Check both return modes and restore
   ambient to quantify hysteresis. At zero, CAL-04 reference
   uncertainty should be no more than 0.25 mV for voltage
   and 1.75/5/10 µA for the respective current ranges. Include
   the uncertainty in the bench acceptance calculation.

### Reproduce the diagnostic sweep

Run from the repository root. The generator stages adapters and fixture
JSONs in the requested directory. `linear-1` uses the adopted resistance
values and `linear-5` uses the lower impedance. Omit `--fixture` for
the clean case or use `negative.json` for the opposite polarity. The
forced calibration attempts all three fits. This review extracted the
voltage fit from `calibration.json` and applied it to raw voltage readout
before subtracting the simultaneously sampled terminal truth.

```sh
python3 simulation/circuits/prepare_thermal_diagnostics.py simulation/runs/thermal-inputs
python3 -m simulation.characterize.cli \
  simulation/runs/thermal-inputs/tandem-linear-1.json sweep --cell tandem \
  --temperature 65 --capacitance-nf 1000 --seed 0 \
  --abstol-a 1e-10 --vntol-v 1e-5 --max-step-us 5 \
  --fixture simulation/runs/thermal-inputs/positive.json \
  --calibrate --calibration-protocol forced \
  --output simulation/runs/thermal-accuracy --label 'Tandem hot leakage check'
```
