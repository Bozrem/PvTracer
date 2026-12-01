# Interpreting the verified baseline — 9 November 2026

**Historical record.** The local run artifacts named below were removed
when the [November 13 baseline](../current-iteration.md) replaced them.

Evidence: `simulation/runs/verified-baseline-2026-11-09`, with the scope and
numerical limitations in [the recovery note](simulation-recovery-2026-11-09.md).
All observations below use 27 °C, 3.3 V, seed 0, nominal resistive harness,
Norton cells and sweep return. P uses 1 µF, 1.2 V Voc and 3 mA Isc; T uses
100 nF, 5.2 V Voc and 17 mA Isc. These are different circuit/source profiles,
not an isolated comparison of cell chemistry.

## Settling and endpoint

The isolated step runs show decaying ringing, with no evidence of substantial
sustained oscillation in their late windows. This does not establish stability
across other capacitances, operating points or return modes.

For the 0.6→0.5 V P step and 2.6→2.166667 V T step, both starting at 3 ms:

| Maximum absolute tracking error over remaining recorded samples | P | T |
| --- | ---: | ---: |
| From 3 ms after the change through 10 ms absolute time | 0.2624 mV | 0.1833 mV |
| From 4 ms after the change through 10 ms absolute time | 0.1114 mV | 0.1025 mV |

These are post-processing checks of the saved waveform, not a new framework
settling metric. A settling time must specify its tolerance and which signals
must remain inside it. The large tandem step still undershoots the new target
by 363.804 mV at 3.08645 ms absolute time.

| Zero-command observation | P terminal | T terminal |
| --- | ---: | ---: |
| Sweep point 59, samples 119.533–119.833 ms | −1.444205 mV | +9.610033 mV |
| Sweep late mean, 134.583–140 ms | +0.103112 mV | +0.140910 mV |
| Compliance point 4, samples 114.4–118 ms | +0.100409 mV | +0.166662 mV |

The sweep values are dynamic sampling errors, not the final zero-voltage floor
or a demonstrated constant offset. P point 0, after long preconditioning, has
only +0.089444 mV tracking error; subsequent points repeatedly sample the
undershoot at the same delays. Do not calibrate out the roughly −1.4 mV as DC
offset. Tracking error is terminal minus command; readout error is readout
minus terminal and is a separate quantity.

The final tandem transition reaches −75.707 mV at 118.4742 ms in the nominal
trace. Refinement to 1.25 µs gives −88.211 mV: the substantial excursion is
robust, its exact size remains numerically sensitive. See the recovery note.

## Why tandem changes near 0.7 V

The averaged tandem tracking/readout errors are −0.001251/+0.250255 mV at
point 49 (0.705085 V command), −3.781828/+2.229846 mV at point 52
(0.493559 V), and +12.856414/−2.319859 mV at point 56 (0.211525 V).
The sharp deterioration extends below 0.7 V rather than being a single DC
error at exactly 0.7 V. Fixed sampling delays catch different phases of the
ringing as its dynamics change.

Diagnostic replays retained the saved decks, dependencies, stimulus and
numerical settings, adding only internal-voltage output. Both terminal
waveform files are byte-for-byte identical to baseline. Decks, logs, internal
waveforms and hash comparisons are in
`simulation/runs/baseline-explanation-2026-11-09/`.

Across the 1.2–1.5 ms sampling interval of T point 49, mean gate/drain
voltages are approximately 0.93092/0.93824 V. At point 50 they are
0.93190/0.86677 V. Thus gate-to-drain voltage changes sign near the observed
onset. The DMN2024 model has nonlinear gate-to-drain capacitance circuitry.
Its changing capacitance is a plausible contributor to the changing loop
dynamics; this correlation does not isolate causality or establish a
transistor saturation/triode boundary.

P also crosses gate/drain equality in this neighborhood, without the strong
growth in ringing. Relevant differences in the adopted profiles are:

| Parameter | P | T |
| --- | ---: | ---: |
| Integrator R × C | 100 kΩ × 47 nF = 4.7 ms | 20 kΩ × 22 nF = 0.44 ms |
| Series compensation RZ, both paths | 3.3 kΩ | 0 Ω |
| Source degeneration | 30 Ω | 2 Ω |
| Fixture cell capacitance | 1 µF | 100 nF |
| Command increment magnitude | 16.271 mV | 70.508 mV |

These support investigating tandem damping and voltage-dependent MOSFET
dynamics first. They do not prove which parameter dominates. Voltage readout
also has finite bandwidth, and the same sense amplifier participates in the
servo: fast terminal ringing can therefore produce both tracking error and
readout error. A time-domain diagnostic should isolate these contributors
before selecting a permanent circuit change.

## Booster, loop gain and response

The booster supplies current to a 250 mV compliance rail. In the implemented
topology the cell negative terminal is raised to that rail; in sweep mode the
load MOSFET returns to ground. This supplies headroom near zero differential
cell voltage. An op amp compares the rail with the 250 mV reference and drives
an NPN transistor from 3.3 V. The transistor supplies current; this is a linear
current booster. RFB senses the output for DC accuracy, C6 supplies faster
feedback before the 0.3 Ω isolation resistor, and about 57.1 µF of output
capacitance buffers load changes. The 100 Ω bleed draws about 2.5 mA.
The dual-feedback principle is described in
[TI's stability guidance](https://www.ti.com/document-viewer/lit/html/SSZT999).

Loop gain is the return ratio around the selected feedback break. Its dB
value is 20 log10(|L|): 60 dB means 1,000, and the booster's 123.549 dB at
1 Hz means about 1.50 million. Large low-frequency gain normally helps
correction; it is neither output voltage multiplication nor power gain.
Offset/reference errors are not automatically removed by it. Stability
depends on phase and crossings, not on whether the low-frequency number is
large. At 12.5 mA the reported booster unity crossing is 212.681 kHz with
89.749° phase margin. No odd-180° phase crossing is recorded, so there is no
measured finite gain margin from this run. This describes one nominal point.

Response keeps the loop closed and asks how a small sinusoidal change gets
through at each frequency:

- Channel: terminal-voltage change / command-voltage change, in V/V. Near
  1 at low frequency means good incremental following; peaking indicates
  amplification, rolloff reduced following, and phase lag delayed response.
- Booster: negative output-voltage change / added load-current change, in
  ohms. Lower magnitude means a stiffer rail. The saved response at 12.5 mA
  is 0.000427 Ω at 1 Hz and peaks at 0.301685 Ω at 2.661 kHz. A small 1 mA
  sinusoidal load at that frequency would produce about 0.302 mV amplitude.

AC analysis is a local linearization, not a large-step simulation. Channel
AC bias records report only 0.029576 V for P's 0.6 V command and 1.446853 V
for T's 2.6 V command, inconsistent with their transient behavior. Those
response/loop runs cannot establish intended operating-point performance.
Investigating bias extraction/initialization is separate framework work.

## Power scope

Over the sweep acquisition interval (20–119.833 ms), recorded 3.3 V channel
power averages 0.324334 mW P and 0.324662 mW T. Adding the ideal 250 mV return
supply gives 0.774757 mW P and 2.872479 mW T. These do not include the real
booster's input losses, ADC/DAC/digital activity, or actual reference supplies.

The separately modeled booster draws 50.053 mW at its 12.5 mA AC operating
point, about 91.303 mW at the end of the 25 mA load-on interval (40 ms), and
8.803 mW unloaded before the load step (20 ms). These are plausible for a
linear stage: input power scales approximately with 3.3 V times output
current, plus bleed and quiescent current. The ideal 0.25 V return-power
measurement is output-side power and must be replaced by booster input
power in a board budget, not counted twice. Shared-channel coupling and a
complete board power conclusion remain unavailable.

## Proposed next experiments

1. Compare paired nonzero tandem RZ/RZ_PLUS candidates using the existing
   sweep and step fixtures, retaining the same source, seed, timing and
   numerical settings. Inspect every low-voltage transition, paired readout
   samples and reverse excursions. Follow with integration-time or source
   degeneration changes separately if needed; check the settling tradeoff.
2. Use existing dwell options for a 3/4 ms diagnostic comparison to confirm
   dynamic error reduction. Those curves would take about 180/240 ms for
   60 points and do not meet the current 100 ms fast-curve requirement.
   Large-step settling allowances are separate from adjacent-step timing.
3. Discuss and resolve the AC bias evidence problem as framework work before
   using channel phase margins to choose compensation.
4. Recover coupled-channel runs and account for real booster input power
   before concluding that the full board power budget is demonstrated.

No circuit values, measurement definitions, observation windows or
requirements were changed by this analysis. The viewer now explains each
experiment and displays AC bias tables. Its three reader tests, JavaScript
syntax checks and whitespace check pass.
