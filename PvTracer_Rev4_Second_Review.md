# Second review of the Rev 4 two-channel schematic

Revised 22 October 2026 after the pinout, ground, compensation, and input-filter changes. This replaces the same-day draft of this file. Checked against the updated sheets, `hardware/design-intent.json`, the TS5A3159 symbol, `R_Kelvin_0805_4Pad.kicad_mod`, `NetTie-2_SMD_Pad0.5mm.kicad_mod`, and `simulation/testbenches/tb_channel_p.cir`. The diff-amp numbers below are from a fresh ngspice-47 AC run of the TI OPAx333 model, not from the draft.

Do not fabricate yet. Two layout-level errors are still in the files, and the servo is not yet shown to meet DYN-01.

## What the revision fixed

The TS5A3159 symbol now matches the DBV pin table. Pin 1 NO is `GND_SWEEP`, pin 2 GND is ground, pin 3 NC is VCOMP, pin 4 COM is the MOSFET source, pin 5 V+ is 3.3 V, and pin 6 IN is the sweep GPIO with a 100 kΩ pull-down on the switch side of the series resistor. Powered and undriven, IN is low and COM connects to NC, which is hold. An unpowered switch does not make that connection. With V+ at 0 V the analog FETs are off; the gate-to-source 100 kΩ is what keeps the load MOSFET off.

`GND_SWEEP` is a separate schematic net. NT1 is the only intended join to ground, at the booster capacitors. The switch's own ground pin stays on quiet ground, which is where it belongs. R30–R40 put 100 Ω in series with the eleven inbound J3 signals. The reset pull-up and the sweep pull-downs are on the IC side of those resistors, so an open connector still releases reset and selects hold.

C100 and C200 are 100 nF on the schematic. That moves the local R-C corner from 72 kHz to 1.6 kHz. It does not by itself close the stability requirement. See below.

## 1. The inverting filter capacitors collapse the measurement

C104 and C204, from the non-inverting inputs to VBIAS, are the right half of the filter. C105 and C205 are the wrong half: they go from the inverting inputs to VBIAS, in parallel with the feedback network rather than across it. `verify_connectivity.py` now asserts that connection, so a corrected schematic will fail the script until the assert is updated.

The noise-gain story in the draft is the right mechanism. A capacitor from the summing node to VBIAS is a zero in the noise gain. Above that zero the noise gain rises at 20 dB/decade while the OPA2333 open-loop gain is falling at 20 dB/decade. For the perovskite resistors the intersection is near 28 kHz. That is a 40 dB/decade closure, and an ideal infinite-gain op-amp hides it: matched capacitors to VBIAS on both inputs cancel in the differential gain and leave it at R2/R1 at every frequency. The OPA2333 does not have that gain.

What the TI model actually does, perovskite, differential gain, both 100 pF capacitors to VBIAS:

| Frequency | Gain as drawn | Gain with C105 across R104 |
| --- | --- | --- |
| 10 Hz | +2.89 dB | +2.92 dB |
| 100 Hz | +1.31 dB | +2.91 dB |
| 300 Hz | −4.1 dB | +2.84 dB |
| 1 kHz | −13.8 dB | +2.14 dB |
| 28.8 kHz | −56 dB | −19.3 dB |

DC gain of +2.9 dB is 698/499. The as-drawn amplifier is already 1.6 dB low at 100 Hz and about 17 dB low at 1 kHz. There is no +15.7 dB peak at 28.8 kHz in this model, including the case with only the inverting capacitor fitted. The tandem connection is the same with 174 kΩ feedback, so the corner is higher and the same run is still falling at 60 kHz (−68 dB as drawn). The draft's peak numbers should not be used as the pass criterion.

Move C105 to sit across R104, from `DIFF_N_P` to `VMEAS_P`, and C205 across the tandem feedback pair, from `DIFF_N_T` to `VMEAS_T`. Leave C104 and C204 where they are. Within a channel the two 100 pF capacitors then sit across equal resistors, which is the matched filter. The perovskite measurement pole is `1/(2π × 698 kΩ × 100 pF) = 2.3 kHz`. The tandem pole, with the two 348 kΩ resistors in parallel, is 9.2 kHz. Both are usable on a 100 ms sweep, and both are well below the 8 µs auto-zero. The corrected column above is that circuit: still +2.1 dB at 1 kHz, rolling off instead of collapsing.

Until that move, the servo is regulating a voltage that has already left the cell voltage at a few hundred hertz. Slowing C100 does not repair it.

## 2. The Kelvin footprint shorts the shunt

`R_Kelvin_0805_4Pad.kicad_mod` places the force pads on one end and the sense pads on the other:

| Pad | Net | Position |
| --- | --- | --- |
| 1 | FORCE+ | (−0.85, −0.35) mm, left |
| 4 | drain | (−0.85, +0.35) mm, left |
| 2 | INA190 IN+ | (+0.85, −0.35) mm, right |
| 3 | INA190 IN− | (+0.85, +0.35) mm, right |

An 0805's resistive element runs from the left end cap to the right end cap, and each end cap shorts the two pads that land on it. As drawn, pad 1 and pad 4 are the same terminal, so force current never crosses the element, and pad 2 and pad 3 are the other terminal, so the amplifier measures about zero.

Swap the positions of pad 2 and pad 4, not just their X coordinates. X-only moves land pad 4 on top of pad 3 and pad 2 on top of pad 1.

| Pad | Net | Position |
| --- | --- | --- |
| 1 | FORCE+ | (−0.85, −0.35) mm |
| 2 | INA190 IN+ | (−0.85, +0.35) mm |
| 4 | drain | (+0.85, −0.35) mm |
| 3 | INA190 IN− | (+0.85, +0.35) mm |

Current then crosses the body, and each sense pad shares an end cap with its force pad. That removes trace resistance from the reading. It does not remove the end-cap resistance itself, which is a few milliohms and is acceptable beside 0.511 Ω and 3.01 Ω. The two pads on one end are 0.2 mm apart; they are meant to be joined by the end cap. The left-to-right gap stays about 1 mm, which is what must not fill with solder.

## 3. The net-tie footprint does not yet join the copper

The schematic side of NT1 is right: pin 1 is `GND_SWEEP`, pin 2 is ground, and the connectivity check keeps those nets apart. The footprint's copper bridge does not overlap the pads. The pads are 0.5 mm squares centered at x = ±0.5 mm, so they end at x = ±0.25 mm. The F.Cu polygon runs from x = −0.25 mm to x = +0.25 mm and only meets each pad on that line. A shared edge with no overlap is an open after etch.

The footprint also has no `net_tie_pad_groups`. Without that, KiCad treats a copper join between pad 1 and pad 2 as a short between two nets. The connectivity report still lists "no PCB layout or DRC" as a limitation, so the draft's DRC confirmation is not in the repository. Extend the polygon into both pads by a couple of tenths of a millimetre, and add the net-tie pad group, before this is called a star ground.

At 17 mA the bridge resistance is not the issue. A 0.3 mm trace a fraction of a millimetre long is under a milliohm.

## 4. The 100 nF servo capacitors are not a finished compensation

`1/(2π × 1 kΩ × 100 nF)` is 1.59 kHz. That is the corner of R106 and C100, the same kind of number as the old 72 kHz corner. The loop crossover still depends on the diff-amp, the MOSFET, and the cell. DYN-01 asks for 45° at Isc, mid-curve, and near open circuit, on both gains, into the cell capacitance range.

`tb_channel_p.cir` is not that run. It still has `C100 ... 2.2n`, it holds `SWEEP_EN` low, and it has neither C104 nor C105. There is no saved transient from it in `simulation/output`. A settling time quoted from that file does not describe the schematic now on disk.

100 nF, C0G, in the assigned 0603 footprint is not a part that exists. SPACE-02 asks for C0G on signal-path capacitors. An X7R 100 nF will move with bias and temperature in the integrator. If the simulation settles on this time constant, either record the X7R shift or get the same time constant from a real C0G and a larger R106. Do that after C105 is moved. With the diff-amp as drawn, VMEAS has left the cell voltage by 100 Hz, and the servo bandwidth is not the first error.

## 5. 560 Ω does not hold an unpowered rail under 0.1 V

R30–R40 limit clamp current. They do not meet the unpowered-rail requirement. One GPIO at 3.3 V, a diode drop, and 560 Ω into the 2.2 kΩ bleed balances at about 2 V on the rail:

`(3.3 − 0.7 − V) / 560 = V / 2200`, so `V ≈ 2.1 V`.

Holding the rail under 0.1 V against that bleed takes about 55 kΩ per driven pin, which will not pass the SPI edges. The buffer powered from the switched 3.3 V rail is still the circuit in the plan. This sheet still has no load switch, only the 0 Ω link. The 200 ms discharge estimate from the previous review applies once a switch exists in front of the roughly 25 µF on 3.3 V.

## 6. Items that correctly stayed open

The booster is unchanged: R2 is 0 Ω, the 1 nF local feedback and the inverting input sit on about 57 µF, and R12 sinks 250 µA. A positive overshoot recovers as `C × ΔV / 250 µA`, so about 4 mV already takes 1 ms. Simulate the 17 mA release before stuffing 100 Ω. That bleed would draw about 8 mW from 3.3 V for the whole hold. If a series damper is added, DC feedback has to stay on the capacitor side of it. Feedback taken on the emitter side of 0.33 Ω leaves 5.6 mV on VCOMP for the whole tandem sweep.

Q100 and Q200 are still `NMOS TBD`. The acceptance check is drain current at Vgs = 100 mV, because the OPA2333 output is as far as 70 mV from the rail over temperature into 10 kΩ, and in sweep the source is at ground. A 1.0 V threshold-voltage minimum is a different specification. The gate ARM jumpers are still open in the default stuffing, so the servo is disconnected until they are fitted.

Zero and −10 mV remain sweep-mode behavior. Hold still bottoms out at the force-path drop.

## What to run next

1. Repeat the diff-amp AC after C105 and C205 move across the feedback resistors. The perovskite gain should stay near +2.9 dB through a few hundred hertz and be down about 3 dB near 2.3 kHz, with no collapse at 1 kHz. Update the connectivity assert to the new nets in the same change.
2. Loop gain at the gate only after that, with C100 at 100 nF and at one alternate time constant, at Isc, mid-curve, and near open circuit, both channels, cell capacitance from about 1 nF to 10 µF. Pass is 45° and a crossover near or below 1 kHz. The 1.59 kHz R-C corner is not that measurement. Point the testbench at the schematic values; the copy in `tb_channel_p.cir` is still the A0 capacitor.
3. VCOMP step of 17 mA on and off, recorded against the 1 ms / 1 mV limit, before changing R12.
4. After the pad swap, a continuity check on a bare footprint: force pads on opposite ends, sense pad common with its force pad, sense pads not common with each other. After the net-tie copper overlaps, `GND_SWEEP` and ground read short only through NT1.
