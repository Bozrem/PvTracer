# Held-channel coupling through the switched MOSFET source

The booster moves the held channel's MOSFET source before its voltage servo can move the gate. On a 17 mA load application, the tandem victim reached **−147.02 mV** relative to its pre-event terminal voltage, while VCOMP moved only **−4.42 mV**. Reconnecting the existing noninverting servo compensation branch to the switched return reduced the terminal excursion to **−2.21 mV**. On the perovskite victim the same change reduced **−12.11 mV to −0.047 mV**.

## Isolating the path

The existing two-channel fixture used the adopted booster, 3.3 V, 27 °C, nominal resistive leads, 0.1 Ω shared supply, 0.01 Ω shared ground, seed 0, and nominal Norton cells (tandem 100 nF, perovskite 1 µF). The 20 ms precondition produced 0.600079 V and 1.4998 mA for the perovskite victim, or 2.600074 V and 8.4998 mA for tandem. VCOMP was 250.250 mV in both cases. The load ramped over 1 µs at 20 ms and released over 1 µs at 120 ms.

- Reducing both shared supply and ground resistance by 10,000× left external-load victim excursions at about −147 mV (tandem) and −12.11 mV (perovskite).
- A series behavioral voltage source held just the victim switch's VCOMP input at 250.16 mV relative to local ground. Its other side remained connected to the actual booster, so the booster still carried the victim's return current. The cell negative and sense leads still saw the physical rail motion. The victim excursions fell to +0.55 mV and +0.077 mV respectively, while VCOMP still fell 4.42 mV. This source is an isolation control.
- Internal traces from an adopted tandem victim show the current path directly. At 20 µs after load application, VCOMP was down 3.515 mV, the gate was down only 0.408 mV, and the source above the 2 Ω degeneration resistor was down 1.415 mV. The resulting +1.007 mV gate-to-source change increased drain current by 0.700 mA. The terminal had already fallen 68.58 mV. The perovskite victim at the same delay showed +0.319 mV gate-to-source and +0.102 mA drain current, with 30 Ω degeneration and ten times the cell capacitance. Internal traces used the earlier capacitor seed and the same 20 ms precondition. Over the final millisecond before the step, each victim moved less than 0.005 µV.

## Source-referenced compensation candidate

The two candidate adapters set `CPLUS_TO_SOURCE=1` in the shared channel core. This moves the reference end of `R_Z_PLUS` from VBIAS to `SOURCE`, the common terminal of the existing return switch, below `R_SOURCE`. Fast return motion then passes through the existing series resistor and capacitor to the servo's noninverting input. The capacitor blocks DC. No component values change. The adopted adapters use the default VBIAS connection.

Both candidates used the same fixture and initial state as their respective adopted pair. Each entry gives the largest signed change from the victim's pre-event terminal voltage and its delay from the event. The sweep row covers all 60 points. The load case holds both channel commands fixed.

| Victim and event | Adopted apply | Both candidates apply | Adopted release | Both candidates release |
|---|---:|---:|---:|---:|
| Perovskite, external load | −12.113 mV at 188 µs | −0.0472 mV at 43 µs | +12.096 mV at 187 µs | +0.0472 mV at 44 µs |
| Tandem, external load | −147.021 mV at 53 µs | −2.211 mV at 17 µs | +146.467 mV at 52 µs | +2.215 mV at 19 µs |
| Perovskite, tandem sweep | −12.739 mV at 165 µs | −0.0097 mV at 11 µs | +12.091 mV at 186 µs | +0.0472 mV at 44 µs |
| Tandem, perovskite sweep | Simulation aborted | −0.150 mV at 2.8 µs | Unavailable | +0.393 mV at 18 µs |

In external-load runs the largest absolute victim deviations **from 1 ms onward** were 2.03 µV or less for perovskite and 5.63 µV or less for tandem with both candidates. The peak transient analog voltage-readout error change during application was +30.3 µV and +1.394 mV respectively. On the same edge the analog current-readout error changed by up to −2.44 µA and −24.18 µA. Each error compares readout to simultaneous terminal truth. Changing only the victim reproduced the external-load improvements in both directions. Fitting both candidates also reduced the aggressor's disturbance when switching returns.

## Selected channel and scope

With both candidates the largest sampled tracking errors over the 60-point sweeps occurred at the first point, +0.087 mV at 4.16 V (tandem) and +0.203 mV at 0.96 V (perovskite). Adopted tandem was −3.902 mV at its first point. After restoring the 4.16 V tandem hold, its terminal was 4.15892 V at 1 ms (adopted 5.19764 V) and averaged 4.160075 V over the last 5 ms. Perovskite returned to a late mean of 0.960079 V, after peaking at 1.00436 V at 0.921 ms. Its adopted reverse sweep aborted at the return-selection transition, leaving no matched overshoot comparison.

In the independent 2.7 → 2.6 V tandem step, the candidate's 1 ms tracking error was +0.126 mV in both hold and sweep (adopted +0.165 mV). The initial peak absolute step error increased by 0.15 mV in each mode. Both perovskite single-channel step runs at 0.7 → 0.6 V aborted with each adapter. The independent loop runs did not establish the requested conducting bias, so phase margin at the operating point remains unverified.

These are analog model results at one temperature, load, harness and pair of cell capacitances. The coupled runs used explicit capacitor initialization, private ideal bias sources and analog return switches. They do not characterize power-on behavior, ADC sampling, or component and layout variation.

## Continuous return-transition checks

The selected-cell waveform limits this candidate. At entry, the DAC target
stays fixed until the second sweep update. The table measures the largest
drop from the pre-event voltage over that interval. At exit, the command
returns from zero to the previous hold target. Overshoot is relative to
that target. DYN-03 allows 20 mV in both cases.

| Selected cell and capacitance | Entry drop and delay | Exit overshoot and delay |
| --- | ---: | ---: |
| Perovskite, 1 nF | −420.10 mV at 1.90 µs | +240.39 mV at 9.60 µs |
| Perovskite, 1 µF | −8.04 mV at 2.23 µs | +44.36 mV at 0.921 ms |
| Perovskite, 10 µF | −1.06 mV at 0.501 ms | +227.59 mV at 18.44 ms |
| Tandem, 100 nF | −405.84 mV at 2.45 µs | +0.12 mV at 1.85 ms |

At the perovskite capacitance extremes the held tandem channel stayed
within 0.402 mV peak and 0.009 mV from 1 ms onward. At 1 nF, halving the
maximum timestep to 2.5 µs reproduced both selected-cell excursions within
0.10 mV. One microsecond after entry, the switched source fell 249 mV and
the MOSFET's gate-to-source voltage rose 30 mV. At exit the opposite transient
cut sink current nearly to zero, allowing the cell to approach its modeled
open-circuit voltage. At 10 µF the selected cell was still over 20 mV above
its target at the end of the 20 ms exit observation.

Simple compensation changes did little for these limits. Scaling both
perovskite series resistors from 9.1 kΩ to 15 or 22 kΩ reduced the nominal
1 µF exit peak to 40.78 or 40.28 mV, while extending the last sample
outside ±1 mV from 2.87 ms to 3.86 or 4.78 ms. At 4.7 kΩ the peak grew
to 92.59 mV. For tandem, changing both 1 kΩ resistors to 470 Ω or 2.2 kΩ,
or both 100 nF capacitors to 47 or 220 nF, left the entry drop between
405 and 408 mV. Its nominal sampled errors were under 0.1 mV despite the
brief entry transient. Adding 10 or 47 nF from tandem gate to MOSFET source
(above the degeneration resistor) shifted the drop to −422 mV at 6.89 µs
or −355 mV at 12.98 µs, respectively. Both still exceeded the limit.

Keep the source-referenced branch as a candidate for held-channel
rejection. Before freezing it, validate the analog switch transition and
gate slew at the selected cell. Evaluate any change to the DAC and return
switch sequence against a separate fixture definition.

## Reproduction

Run the following from the repository root. Swap the two channel names to test the reverse direction. For each adopted comparison, pass `simulation/circuits/$a.json` and `simulation/circuits/$v.json` in the corresponding positions. For the victim-only comparison change just the aggressor back to its adopted adapter.

```sh
a=tandem
v=perovskite
python3 -m simulation.characterize.cli "simulation/circuits/candidates/$a-source-comp.json" coupling \
  --cell "$a" --victim "simulation/circuits/candidates/$v-source-comp.json" --victim-cell "$v" \
  --initial-conditions "simulation/circuits/candidates/coupling-initialization/$a-aggressor.json" \
  --shared-supply-ohm 0.1 --shared-ground-ohm 0.01 --load-ma 17 --seed 0 \
  --precondition-ms 20 --observation-ms 20 --max-step-us 5 \
  --abstol-a 1e-10 --vntol-v 1e-5 --timeout-s 120
```

For the wide-capacitance perovskite screen, set `a=perovskite`, `v=tandem`
and add `--capacitance-nf 1 --capacitance-nf 1000 --capacitance-nf 10000`.
For the passive comparisons, copy the candidate adapter and netlist and
change only the indicated paired values on `X_CHANNEL`. Read
`aggressor/waveform.dat` from entry through `point_updates_s[1]` for the
fixed-target transition. Use the recorded release extrema for exit.
