# Tandem voltage-sense impedance study

Keep 499 kΩ as the adopted tandem sense input. The 249.5 kΩ diagnostic
halved the voltage shift from injected leakage and held a 4.3 V command at
1% modeled photocurrent, but its adverse hot zero-command sample was still
negative. The 99.8 kΩ diagnostic reduced the leakage shift fivefold and
lost regulation at 4.3 V in the same low-light hold test.

The variants scale both matched input and feedback resistances together
and scale the feedback capacitors inversely. At 499, 249.5, and 99.8 kΩ
input resistance, the effective feedback values are 174, 87, and 34.8 kΩ,
and the feedback capacitors are 100, 200, and 500 pF. Each current decoder
uses its corresponding nominal sense bypass correction. All results use
the diagnostic ideal gain-200 current monitor and ideal 250 mV bias, with
the existing OPAx333 and DMN2024 models. The source is the linear Norton
fixture with 5.2 V open-circuit voltage, nominal harness, 3.3 V supply,
65 °C and seed 0. Readout errors use the raw analog decode. Hardware
accuracy also depends on temperature drift, converter behavior and
calibration. [Thermal measurement accuracy](thermal-measurement-accuracy.md)

## Hot leakage, 17 mA and 1 µF

The positive fixture injects 1 nA into the positive sense amplifier input
and draws 1 nA from the negative input. The negative fixture reverses both.
Point 59 averages four samples 1.2–1.5 ms after the 0 V update. The terminal
minimum is the lowest trace value after that update, at about 0.436 ms in
all six runs.

| Sense input | True V at point 59, positive / negative (mV) | Raw V readout error, positive / negative (mV) | Terminal minimum, positive / negative (mV) |
| --- | ---: | ---: | ---: |
| 499 kΩ | −0.647 / +1.349 | +0.978 / −1.018 | −14.743 / −12.747 |
| 249.5 kΩ | −0.183 / +0.815 | +0.514 / −0.484 | −14.273 / −13.275 |
| 99.8 kΩ | +0.096 / +0.495 | +0.235 / −0.164 | −13.975 / −13.576 |

The two leakage signs span 1.996, 0.998, and 0.399 mV in terminal truth.
The raw readout stays near +0.331 mV at point 59 for both signs and all
three impedances. Checking readout against command would miss the shift.

## Low-light loading and power

The clean 1% hold step uses 170 µA photocurrent, 100 nF and a 3.0→4.3 V
command. Mean errors cover 15–20 ms after the update. End values are at
20 ms. The positive sense branch current comes from the voltage across
its input resistor, logged on a replay of the same staged deck.

| Sense input | Mean command error (mV) | Mean raw V readout error (mV) | End terminal V (V) | End terminal / sense branch current (µA) |
| --- | ---: | ---: | ---: | ---: |
| 499 kΩ | +0.103 | −0.087 | 4.300104 | 29.42 / 6.39 |
| 249.5 kΩ | +0.069 | −0.054 | 4.300071 | 29.42 / 12.78 |
| 99.8 kΩ | −67.620 | −0.049 | 4.233290 | 31.59 / 31.45 |

At 99.8 kΩ the sense branch takes 99.6% of the available terminal
current at the end of the hold step, with the MOSFET near cutoff. The
analog voltage reading still follows terminal truth. This hold step
characterizes behavior below the REG-01 minimum of 200 µA through the
sink. At 3.0 V before the update, with terminal current near 71.92 µA for
all three, sense current is 4.46, 8.92, and 22.29 µA, and modeled 3.3 V
rail draw is 143.32, 148.44, and 163.83 µW, respectively.

The full 1% sweeps were unavailable due to ngspice convergence errors.
In the clean 2% sweep (340 µA, 100 nF), the average sum of measured
3.3 V and 250 mV source power was 195.37, 197.80, and 207.15 µW from
20.000 to 119.833 ms. Those measurements cover the fixture sources and
exclude the private ideal bias and omitted electronics. The final trace
reached −21.929, −21.931, and −21.847 mV, respectively, about 0.179 ms
after the 0 V update, past the −20 mV floor in DYN-03.
[Engineering specification](specification.md)

## Reproduction

Run from the repository root. These are matched comparisons using
ngspice 47, Gear, `reltol=1e-4`, 2.5 µs maximum timestep, `abstol=1e-10 A`
and `vntol=1e-5 V`. Repeating at 1.25 µs, `1e-11 A` and `1e-6 V` changed
the hot endpoints by less than 0.1 µV, the 1% hold end voltages by less
than 0.1 µV, and the 2% reverse minima by less than 0.015 mV.

```sh
runs=simulation/runs/sense-impedance/repeats
inputs=$runs/inputs
python3 simulation/circuits/prepare_thermal_diagnostics.py "$inputs"

for circuit in "$inputs/tandem-linear-1.json" \
    simulation/circuits/candidates/tandem-sense-249k5.json \
    "$inputs/tandem-linear-5.json"; do
  for fixture in positive negative; do
    python3 -m simulation.characterize.cli "$circuit" sweep \
      --cell tandem --temperature 65 --isc-ma 17 --capacitance-nf 1000 \
      --seed 0 --max-step-us 2.5 --abstol-a 1e-10 --vntol-v 1e-5 \
      --fixture "$inputs/$fixture.json" --output "$runs"
  done
  python3 -m simulation.characterize.cli "$circuit" step --mode hold \
    --from-v 3.0 --command-v 4.3 --cell tandem --temperature 65 \
    --isc-ma 0.17 --capacitance-nf 100 --seed 0 --max-step-us 2.5 \
    --abstol-a 1e-10 --vntol-v 1e-5 --output "$runs"
  python3 -m simulation.characterize.cli "$circuit" sweep \
    --cell tandem --temperature 65 --isc-ma 0.34 --capacitance-nf 100 \
    --seed 0 --max-step-us 2.5 --abstol-a 1e-10 --vntol-v 1e-5 --output "$runs"
done
```

To log the positive sense branch current in a copy of a hold-step deck,
add `let sense_p_i = real((v(sense_p)-v(leak_sense_amp_plus))/Rin)` before
`wrdata`, substitute the circuit's input resistance in ohms for `Rin`,
and append `sense_p_i` to the `wrdata` vectors.
