# PvTracer power budget

The adopted 100 Ω VCOMP booster and checkpoint analog electronics give an
eight-channel hold subtotal of **25.6 mW at 3.3 V** and **27.1 mW at 3.465 V**.
The corresponding tandem sweep estimates are **59.5 mW** and **62.7 mW**
over the nominal Norton acquisition. At 3.465 V, keeping the selected tandem
at 17 mA throughout the sweep raises the subtotal to **86.2 mW**. These
allocations leave 2.9 mW for omitted loads under the 30 mW hold target and
13.8 mW under the 100 mW sweep limit in the 17 mA case. PWR-01 remains open
for both board populations. [Specification, §7](specification.md#7-power-thermal-behavior-and-operating-states)

## Where the current goes

In hold, cell current enters the shunt and load MOSFET and returns through
the hold switch to VCOMP, the same node feeding the cell's negative force
lead. The booster supplies the net difference plus its bleed current.
At 50% of fixture Voc, eight stated-current Norton sources would circulate
31.5 mA around their force loops while delivering 55.9 mW into the load and
harness paths. Each of the three isolated hold fixtures at this point had
only a few microamps of net return current, flowing into the ideal rail.
On the board the bleed can absorb that small current. The series-pass
booster does not route energy back to the payload supply.

In sweep, the selected MOSFET source returns to ground while the cell's
negative force lead stays on VCOMP. The booster must supply nearly the
selected cell current in addition to the bleed. The isolated channel
fixture meters this at its ideal 250 mV source. For a board estimate,
use this source to infer current, then book the input draw of the 3.3 V
linear booster once. The channel fixture's measured 3.3 V input covers
its two op amps and current amplifier. Its private VBIAS, scaled VSET,
sweep-enable source, and unloaded readout proxies sit outside that meter.
The prototype uses separate reference and converter circuits. [Channel core](../simulation/circuits/channel.cir) · [Booster core](../simulation/circuits/booster.cir) · [Circuit API](../simulation/CIRCUIT_API.md)

## SPICE measurements

The data below use ngspice 47 at 27 °C, 1 µF Norton sources at each
stated Voc and Isc, 0.60 Ω resistive force-loop harness, zero added leakage,
and a fixed 250 mV return. Hold commands were 0.600 V, 0.950 V, and 2.600 V,
respectively. Hold means cover 20–40 ms without a command change. Sweep
means cover 20–119.833 ms absolute time, from the first scheduled command
through the last accepted conversion instant. Sweeps use 60 commands from
80% of fixture Voc to zero, 1.667 ms dwell, seed 0, and no jitter. The return
was already in sweep mode during preconditioning. [Baseline run guide](../simulation/runs/baseline-2026-11-13/README.md)

| Channel | Hold 3.3 V input mean | Hold ideal return mean | Sweep 3.3 V input mean | Sweep ideal return mean | Sweep return current mean / peak, 3.3 V |
| --- | ---: | ---: | ---: | ---: | ---: |
| Perovskite | 0.323 mW | −2.35 µW | 0.324 mW | 0.450 mW | 1.802 / 3.041 mA at 118.338 ms |
| Silicon | 0.321 mW | −1.98 µW | 0.322 mW | 1.275 mW | 5.102 / 8.549 mA at 118.531 ms |
| Tandem | 0.324 mW | −1.61 µW | 0.326 mW | 2.555 mW | 10.220 / 17.209 mA at 118.484 ms |

At 3.465 V, hold means were 0.339, 0.337, and 0.341 mW and sweep means
were 0.341, 0.339, and 0.343 mW. Sweep return means were within 0.000005 mA
of nominal. Peaks occur during the final 0 V command. Capacitive current
can exceed the stated DC Isc during a step. The nominal perovskite hold
result required tighter `abstol=1e-12 A` and `vntol=1e-6 V`. Otherwise the
settings were `abstol=1e-10 A`, `vntol=1e-5 V`, and 5 µs maximum timestep.
The held-channel runs at −15 °C and +65 °C with 3.465 V could not find
initial operating points, including retries at the tighter tolerances.
The [conditioned two-channel runs](coupling-diagnosis.md) separately quantify return-switch disturbances. [Power runs](../simulation/runs/power-budget-2026-11-18/) · [Model scope](../simulation/models/README.md)

Trace-only probes added to copies of the staged decks gave a largest
absolute private VBIAS or VSET power of 3.53 µW over the nominal acquisition
windows. This is net output-node power from an ideal source. The power to
operate the real reference and DAC buffers and support transient output
current belongs in the board budget. The modeled 100 kΩ sweep-enable pull
draws 0.109 mW at 3.3 V and 0.120 mW at 3.465 V from its driver when high.
The board allocation charges that term to the payload. Its actual supply
domain depends on the digital isolation/driver implementation.

The booster fixture measured the following input at each DC operating point
with an ideal 250 mV reference. The checkpoint comparator uses the raw
BIAS_DIV node, upstream of the separate VBIAS buffer. The external current
shown excludes the booster’s approximately 2.50 mA bleed. The tests used
the `response` experiment at each load. At 3.465 V, simulated input power varied by less
than 0.00002 mW over −15, 27, 65, and 85 °C at these loads. These runs have
no junction self-heating or production part spread.

| External VCOMP load | 3.135 V, 27 °C | 3.3 V, 27 °C | 3.465 V, 27 °C |
| ---: | ---: | ---: | ---: |
| 0 mA | 8.363 mW | 8.803 mW | 9.243 mW |
| 3 mA | 17.768 mW | 18.703 mW | 19.638 mW |
| 8.5 mA | 35.010 mW | 36.853 mW | 38.695 mW |
| 17 mA | 61.658 mW | 64.903 mW | 68.148 mW |
| 20 mA | 71.063 mW | 74.803 mW | 78.543 mW |
| 25 mA | 86.738 mW | 91.303 mW | 95.868 mW |

The 25 mA load-step runs apply load at 20 ms and release it at 40 ms with
1 µs ideal edges. At 3.465 V and 27 °C, booster input averaged 95.863 mW
from 20 to 40 ms and peaked at 100.726 mW, or 29.069 mA, at 20.094 ms.
The load-release window (40–60 ms) averaged 9.248 mW. VCOMP dropped to
243.746 mV during application, recovered to 250.250 mV at 40 ms, and rose
to about 256.75 mV during release. The step exercises the shared stage at
the specified 25 mA continuous-load test point. A single stated-current cell
has at most 17 mA DC short-circuit current. [High-supply load step](../simulation/runs/power-budget-2026-11-18/booster/load-step-zwxlmbfr/run.json)

## Two- and eight-channel allocation

The installed common analog components are based on the checkpoint
`edd152e` schematic and BOM, with eight-channel values extrapolated by
counting four perovskite, two provisional silicon, and two tandem analog
chains. The shared buffers, DAC, and ADC count are unchanged in the
estimate. An eight-channel board still needs a readout arrangement that
accommodates the calibration mux inputs.

| Hold contribution | 3.3 V | 3.465 V | Basis |
| --- | ---: | ---: | --- |
| Shared booster including R12 | 8.803 mW | 9.243 mW | Measured 0 mA external load |
| Two / eight channel amplifiers | 0.648 / 2.584 mW | 0.680 / 2.714 mW | Isolated hold measurements by population |
| Shared DAC with reference enabled | 5.940 mW | 6.237 mW | 1.8 mA typical with unloaded outputs and inactive SPI. [AD5676R](https://www.analog.com/media/en/technical-documentation/data-sheets/AD5672R_5676R.pdf) |
| Five shared amplifier sections beyond booster | 2.723 mW | 2.859 mW | Five × 165 µA typical for VBIAS, ADC reference, half-reference, and two ADC input drivers. [OPA2310](https://www.ti.com/lit/ds/symlink/opa2310.pdf) |
| 3.3 V rail discharge resistor R8 | 4.950 mW | 5.457 mW | Checkpoint 2.2 kΩ across 3V3_A, independent of R12 |
| Reference resistor loads | 0.587 mW | 0.617 mW | About 178 µA total sourced by VREF_RAW and the ADC reference buffer through the checkpoint VBIAS divider, gain network, and half-reference divider |

The static subtotal omits GPIO-dependent pulls, local control/interlock,
load-switch and isolation current, converters and references under digital
activity, and added reference output loading. The sweep estimate adds
about 0.042 mW at 3.3 V or 0.044 mW at 3.465 V for the pair of ADCs' analog
and reference demand. This scales the typical 100 kSPS currents of 230 µA
AVDD and 35 µA REF, specified at 3 V AVDD and 5 V REF, by the average
2.4 kSPS per ADC (240 conversions per acquisition). Use the actual 2.56 V
reference, ADC digital current, SPI activity, and readout/ADC buffer
dynamic loading for hardware measurement. TS5A3159 and TMUX1108 static
currents at rail-level logic are small compared with the milliwatt terms.
[ADS8866](https://www.ti.com/lit/ds/symlink/ads8866.pdf) · [TS5A3159](https://www.ti.com/lit/ds/symlink/ts5a3159.pdf) · [TMUX1108](https://www.ti.com/lit/ds/symlink/tmux1108.pdf)

For an acquisition with a single selected channel, the following calculation
uses the measured booster slope of approximately one input amp per output amp.

```text
I_selected_avg = average(ideal_return_power) / 0.250 V
P_hold = P_booster_unloaded + sum(P_channel_hold) + P_shared_static
P_sweep_avg = P_hold + V_supply * I_selected_avg
              + (P_selected_sweep - P_selected_hold) + P_enable + P_adc
```

The hold estimate uses a zero-current external booster load. The small
current returning to VCOMP from other channels, rail transients, and shared
reference/supply dynamics require a connected run. The peak column below
uses the sum of isolated channel maxima and the quasi-static booster
relation at the observed peak return current. It describes the acquisition
waveform approximation. Actual payload peaks also depend on return-switch
edges, reservoir recharge, upstream impedance, and simultaneous conversion.

| Population and state | 3.3 V subtotal | 3.465 V subtotal | 3.465 V estimated acquisition peak current | 3.465 V remaining PWR-01 allowance |
| --- | ---: | ---: | ---: | ---: |
| Two-channel hold | 23.65 mW | 25.09 mW | 7.24 mA steady | 24.91 mW to limit |
| Eight-channel hold | 25.59 mW | 27.13 mW | 7.83 mA steady | 22.87 mW to limit, 2.87 mW to target |
| Two-channel, perovskite sweep | 29.75 mW | 31.50 mW | 10.33 mA | 68.50 mW |
| Two-channel, tandem sweep | 57.53 mW | 60.67 mW | 24.50 mA | 39.33 mW |
| Eight-channel, perovskite sweep | 31.68 mW | 33.53 mW | 10.92 mA | 66.47 mW |
| Eight-channel, silicon sweep | 42.57 mW | 44.97 mW | 16.43 mA | 55.03 mW |
| Eight-channel, tandem sweep | 59.47 mW | 62.71 mW | 25.09 mA | 37.29 mW |

At high supply, a 20 ms positioning-and-return allowance charged at the
estimated tandem acquisition peak would raise the 119.833 ms eight-channel
Norton transaction estimate from 62.71 to **66.75 mW**. This is a
timing sensitivity calculation. The power result for the actual board
requires the complete return transition and converter schedule. A flatter
cell IV curve can increase the acquisition current substantially. For
example, sustained 17 mA yields 86.2 mW at high supply, and sustained
20 mA yields 96.6 mW before the omitted loads. The 20 mA electronics
full-scale case belongs to compliance and thermal qualification. Keeping
multiple unselected cells near their MPP adds load-device heat while their
force currents still recirculate in hold. Two simultaneous sweep returns
are a fault case. Two 17 mA tandems would request roughly 34 mA plus the
bleed, beyond the characterized 25 mA external load.

Using 2 mA for the DAC, 215 µA per shared buffer, and 146 µA per channel
for the two OPA2333 sections plus INA190 gives **30.0 mW** at 3.465 V
before the omitted loads. The 146 µA is a screening allocation using the
OPA2333 full-temperature limit and the INA190 1.8 V test-condition limit.
This sensitivity case leaves little margin to the 30 mW design target
and requires exact-BOM current limits at operating supply, actual loading,
and temperature. [AD5676R](https://www.analog.com/media/en/technical-documentation/data-sheets/AD5672R_5676R.pdf) · [OPA2310](https://www.ti.com/lit/ds/symlink/opa2310.pdf) · [OPA2333](https://www.ti.com/lit/ds/symlink/opa2333.pdf) · [INA190](https://www.ti.com/lit/ds/symlink/ina190.pdf)

For duty-cycle estimates, the incremental acquisition energies at 3.3 V
are 0.609 mJ per perovskite, 1.696 mJ per silicon, and 3.382 mJ per tandem
curve. Eight curves in the assumed population add 12.59 mJ above hold at
nominal supply or 13.23 mJ at high supply. Divide this increment plus
measured transition and calibration energy by the interval between
campaigns, then add the continuous hold power.

## Load and booster dissipation

Cell power and transistor dissipation use the simultaneous terminal and
device waveforms. The acquisition values below come from the same
nominal sweep decks with added trace vectors for voltage across the
MOSFET and current through its drain sense source. The existing public
waveforms reproduced exactly when the diagnostic probes were added.

| Channel | Cell terminal power mean | Load MOSFET dissipation mean | Load MOSFET maximum and location |
| --- | ---: | ---: | --- |
| Perovskite | 0.672 mW | 0.993 mW | 1.268 mW at 63.337 ms, 0.744 V × 1.703 mA |
| Silicon | 3.004 mW | 4.138 mW | 5.239 mW at 63.337 ms, 1.104 V × 4.746 mA |
| Tandem | 16.464 mW | 18.515 mW | 25.365 mW at 58.336 ms, 2.822 V × 8.990 mA |

The cell supplies `Vcell × Icell`. In sweep the booster supplies roughly
an additional `VCOMP × Icell` to this path. At DC the MOSFET dissipates
the sum less losses in the shunt, harness, source-degeneration resistor,
switch, and sense paths. The tandem terminal power screen is 88.4 mW at
5.2 V × 17 mA and 120 mW at 6 V × 20 mA. In the baseline artificial-source
range fixture at a 6 V command, 27 °C, 3.3 V and nominal harness, the 34.4–38
ms samples measured about **6.168 V × 19.989 mA = 123.29 mW** in the MOSFET
at VGS ≈ 0.883 V. At the 0 V command and 20 mA, it measured **0.168 V ×
20.000 mA = 3.36 mW** at VGS ≈ 0.891 V. The high-voltage rectangular
corner sizes the linear-mode thermal stress. The zero-command corner
instead tests compliance reserve. Across real cells the combined voltage
and current depend on the actual IV curve. [Tandem forced range](../simulation/runs/baseline-2026-11-13/tandem/range-mc6vhi1v/run.json) · [DMN2024UFDF SOA, Fig. 12](https://www.diodes.com/datasheet/download/DMN2024UFDF.pdf)

At 20 mA, shunt dissipation is 0.204 mW for the 0.511 Ω tandem shunt.
Full-scale perovskite and silicon shunts dissipate 0.037 mW and 0.107 mW.
Their temperature rise and effect on gain depend on the chosen shunt,
local copper, and heat from nearby devices. Confirm the selected load
MOSFET's continuous SOA at actual VDS, ID, VGS and temperature. Include
neighboring channel heat when modeling copper and the vacuum assembly.
[PWR-02/03](specification.md#7-power-thermal-behavior-and-operating-states) · [TI linear-mode SOA application note](https://www.ti.com/lit/an/sluaao2/sluaao2.pdf)

At 3.465 V and modeled +85 °C, Q1 dissipated **62.35 mW** at 17 mA,
**71.91 mW** at 20 mA, and **87.84 mW** at 25 mA external VCOMP load.
The first two are DC bias points. The third is the end of the 20 ms
load-on interval, at 40 ms. During the 25 mA application it peaked at
92.45 mW at 20.095 ms. The checkpoint onsemi MMBT3904LT1G has a +150 °C
junction limit. To meet the 20 °C design margin at +85 °C, the effective
thermal resistance budget from junction to ambient is approximately
722, 626, and 512 °C/W, respectively, before nearby heating. onsemi's
556 °C/W FR-5 example gives roughly 120, 125, and 134 °C junction at these
loads. The 20 mA continuous case has about 5 °C of margin in that board
example. If the 25 mA capability is required at +85 °C, the example misses
the design margin by about 4 °C. Verify DC SOA and the mounted thermal
path for the exact part. The vendor's FR-5 and single-pulse figures
describe their specified test conditions. [MMBT3904LT1G datasheet](https://www.onsemi.com/pdf/datasheet/mmbt3904lt1-d.pdf)

## Power decisions and verification

The VCOMP booster and independent 3.3 V discharge resistor account for
13.75 mW of measured or allocated hold power at nominal supply. VCOMP R12
itself dissipates about 0.63 mW, while its 2.50 mA DC demand accounts for
about 8.26 mW at the booster input. Changing R12 requires checking
light-load loop behavior, load release, endpoint headroom, and
victim-channel disturbances. The [270 Ω comparison](booster-bleed-study.md) quantifies that trade. Moving
the 3.3 V discharge path to a controlled output-discharge circuit could
recover 4.95 mW during powered operation. With R8 alone, the ideal RC
condition `R × C × ln(3.465 / 0.1) ≤ 250 ms` permits about 32 µF effective
rail capacitance. Verify the actual capacitance and connected-IO backfeed
with the chosen load switch and isolation before changing R8. The
linear VCOMP stage's roughly 3.3 mW per mA of sweep current is the main
incremental sweep cost. [SAFE-01](specification.md#8-shutdown-and-fault-requirements)

Lowering VCOMP by 25 mV with the same 100 Ω bleed would save approximately
0.83 mW at nominal input. The selected-cell current would still flow from
the input through the series-pass stage. At 0 V command and full-scale
current, subtracting the 1.2 Ω harness and the adopted shunt, 1 Ω switch,
and source resistor leaves about 127 mV, 197 mV, and 156 mV across the
perovskite, silicon, and tandem MOSFETs at nominal VCOMP. These are
static allocations before MOSFET minimum voltage at the available drive,
switch/PCB spread, and dynamic rail droop. Reducing VCOMP consumes the
same voltage from each allocation. REG-02 calls for 50 mV of reserve
after accounting for these terms. [REG-02](specification.md#5-accuracy-and-compliance-requirements)

Measure power at the payload connector on the two-channel and eight-channel
populations. Record the settled hold mean during real MPPT activity,
integrate voltage × current over the complete timed acquisition and the
position/return transaction, and record peak connector current with
enough bandwidth for the return transitions and digital bursts. Record
VCOMP, its load, selected-cell terminal power, and the victim's Kelvin
voltage alongside connector power. Use the actual shared references,
converter, buffers, isolation, and control electronics. Close the thermal
budget with the selected parts, artificial-source stress runs, and the
actual board mounting. [Verification campaign](specification.md#10-verification-campaign) · [First-board correlation](specification.md#12-first-board-correlation-and-acceptance)

## Reproduce the measurements

Use the [characterization CLI](../simulation/README.md) from the repository
root. It retains decks, settings and waveforms by case. Typical commands
for the high-supply tandem and booster cases are below. For the other
stationary holds, use the above command voltages and channel descriptors.
Use `response --load-ma` at each listed booster load and one `--supply-v`
per invocation. The full-stress and quiet-load device probes are specific
to these adopted circuits. In the staged decks the relevant vectors are
`v(xdut.x_channel.drain_mos)-v(xdut.x_channel.source_int)` and
`i(v.xdut.x_channel.v_am)` for load dissipation, and `@q.xdut.x_boost.q1[ic]`
and `[ib]` with the corresponding collector/emitter and base/emitter node
differences for Q1 dissipation.

```sh
python3 -m simulation.characterize.cli simulation/circuits/tandem.json step \
  --mode hold --from-v 2.6 --command-v 2.6 --supply-v 3.465 --temperature 27 \
  --capacitance-nf 1000 --seed 0 --abstol-a 1e-10 --vntol-v 1e-5
python3 -m simulation.characterize.cli simulation/circuits/tandem.json sweep \
  --supply-v 3.465 --temperature 27 --capacitance-nf 1000 --seed 0 \
  --abstol-a 1e-10 --vntol-v 1e-5
python3 -m simulation.characterize.cli simulation/circuits/booster.json response \
  --load-ma 17 --supply-v 3.465 --temperature 27 --temperature 85 \
  --abstol-a 1e-10 --vntol-v 1e-5
python3 -m simulation.characterize.cli simulation/circuits/booster.json load-step \
  --supply-v 3.465 --temperature 27 --temperature 85 \
  --abstol-a 1e-10 --vntol-v 1e-5
```
