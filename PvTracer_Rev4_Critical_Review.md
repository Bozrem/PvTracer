# Critical review of the Rev 4 two-channel schematic

Revised 22 October 2026. This replaces the same-day draft after checking the schematic symbols and `hardware/design-intent.json` against the TS5A3159, TMUX1108, AD5676R, INA190, ADS8866, and OPA2333 datasheets. No SPICE run and no layout review were done.

Scope is the two-channel Rev 4 schematic: `Channel_P`, `Channel_T`, `Power_Reference`, `DAC_Control`, and `Readout`, compared with `PvTracerPlanRev4.md`. `hardware/README.md` still describes the A0 bench article (unity gain, 0.100 Ω and 0.030 Ω shunts, manual return headers). Firmware and bring-up should follow this review and the Rev 4 plan, not that README.

## Verdict

The channel architecture matches Rev 4. Each cell has its own Kelvin pair, its own shunt and INA190, and an OPA2333 diff-amp plus servo. Hold current is meant to circulate locally. Sweep is a per-channel GPIO, pulled down to hold, independent of the mux address. VBIAS and VCOMP are separate nets. The tandem gain is two 348 kΩ resistors in parallel on both sides of the diff-amp. The DAC is an AD5676R with GAIN low and RSTSEL high. The ADCs are ADS8866s on 3.3 V, with the reference buffered to 2.56 V and the sample filter after a mux buffer.

Do not fabricate this schematic. The TS5A3159 symbol uses pin numbers that are not the SOT-23-6 pinout. Built as drawn, both return switches short VCOMP to ground and power the switch backwards. The connectivity check cannot catch this: `design-intent.json` and `verify_connectivity.py` repeat the symbol’s pin numbers, and the reported pass only means the sheets match that file. The 206 ERC warnings are all missing-library notices from the headless KiCad run (`footprint_link_issues`, `lib_symbol_issues`), not electrical clearance.

After the pinout is corrected, three things still have to be settled before a board is ordered: the servo compensation (still the A0 2.2 nF / 1 kΩ network), the compliance booster into 57 µF, and a real 4-terminal shunt footprint. Commanded 0 V and −10 mV are sweep-mode behavior. The idle hold connection cannot reach them.

## What already matches the plan

These were checked against the nets and the datasheet pin tables. They do not need to be re-opened unless the sheets change.

- Perovskite gain is 698 kΩ / 499 kΩ = 1.399. At 1.20 V, VMEAS is 1.93 V. Tandem gain is 174 kΩ / 499 kΩ = 0.349. At 5.20 V, VMEAS is 2.06 V. With the sense pins at 5.45 V and 0.25 V absolute, the tandem OPA2333 input pin sits near 1.59 V.
- INA190A4DDF matches Rev D: pin 1 VS, pin 2 ENABLE tied to 3.3 V, pin 3 REF at VBIAS, pin 5 OUT, pin 7 IN+ on the cell side of the shunt, pin 8 IN− on the drain side. At the stated maxima the outputs are 2.06 V (perovskite, 3.0 mA, 3.01 Ω) and 1.99 V (tandem, 17 mA, 0.511 Ω).
- AD5676RBRUZ matches Rev E Table 9. Pin 8 GAIN is grounded, so the span is 0 to VREF. Pin 14 RSTSEL is tied to 3.3 V, so reset is midscale, about 0.71 V and 2.86 V at the two cells. Pin 15 LDAC is grounded. VOUT0 (pin 2) is the perovskite setpoint. VOUT1 (pin 1) is the tandem setpoint.
- TMUX1108PWR matches Rev B Table 5-1, including S5 on pin 12 and S8 on pin 9. With EN high the address map is:

  | A2 A1 A0 | Source | Both muxes |
  | --- | --- | --- |
  | 000 | S1 | Perovskite VMEAS or IMEAS |
  | 001 | S2 | Tandem |
  | 010 | S3 | GND |
  | 011 | S4 | VBIAS |
  | 100 | S5 | VREF_DIV2, half of the 2.56 V ADC reference |
  | 101 | S6 | VCOMP |
  | 110 | S7 | GND |
  | 111 | S8 | GND |

  Address 4 is a half-scale gain check. It is not the 2.56 V reference, which would sit on the ADC rail.
- ADS8866 pinout matches Rev C. DIN is tied high for 3-wire mode. CONVST is common. The two DOUT pins stay separate, each through 330 Ω. The 100 Ω / 1 nF filter is on the buffer output, so a conversion does not land on VMEAS. At the 100 kSPS limit the acquisition window is 1.2 µs, twelve time constants of that filter. This sweep is much slower than that.
- U1A gain is 1 + 2.40 kΩ / 100 kΩ = 1.024, so a 2.500 V DAC reference becomes 2.560 V. U8B buffers the 10 kΩ / 10 kΩ half of that rail onto the calibration inputs.
- The booster polarity is right: BIAS_DIV on the non-inverting input, emitter on the inverting input, NPN sourcing from 3.3 V. The gate-source 100 kΩ pull-down is present. SENSE− is not merged with ground or with the other channel.

## Findings

### 1. The return-switch symbol will short VCOMP to ground

TS5A3159 DBV and DCK, datasheet Rev D pin table:

| Pin | Datasheet | This symbol | Net on the symbol |
| --- | --- | --- | --- |
| 1 | NO | IN | SWEEP_EN |
| 2 | GND | V+ | 3V3_A |
| 3 | NC | GND | GND |
| 4 | COM | NC | VCOMP |
| 5 | V+ | COM | MOSFET source |
| 6 | IN | NO | GND |

The footprint is the ordinary `SOT-23-6`, whose pad numbers follow that package. IN low connects COM to NC. On the real part that ties pin 4 to pin 3, which this schematic has wired as VCOMP and GND. Both channels do it, and pin 6 is tied to GND, so IN is held in that state. Pin 2 at 3.3 V and pin 5 at the MOSFET source also reverse the supply. Supply voltage below −0.5 V is outside the absolute maximum.

The logical intent on the symbol is the one the plan asked for: pull-down, break-before-make, IN low selects VCOMP, IN high selects ground. The fix is to renumber the symbol to the DBV table and point the connectivity contract at those numbers:

- Pin 4 COM to the MOSFET source
- Pin 3 NC to VCOMP
- Pin 1 NO to the sweep return
- Pin 6 IN to SWEEP_EN, with the 100 kΩ pull-down kept
- Pin 5 V+ to 3.3 V
- Pin 2 GND to ground

At 3 V the peak on-resistance over temperature is 2.1 Ω, not the 1.5 Ω value at the single 2 V test point. At 17 mA that is 36 mV. Continuous current of ±200 mA covers 17 mA. Break-before-make at 3.3 V is 1 ns minimum and 29 ns maximum. Charge injection is about 20 pC. None of those ratings rescue the pinout.

### 2. Servo compensation is still the A0 network

C100 and C200 are 2.2 nF from the servo output to the inverting input. R106 and R206 are 1 kΩ from the DAC to that input. The plan says those A0 values are not the Rev 4 network, and that crossover for the OPA2333 should sit near or below 1 kHz so the loop stays under the auto-zero.

`1 / (2π × 1 kΩ × 2.2 nF)` is 72 kHz. That is the corner of this R-C, where an ideal op-amp’s gain from VMEAS to the gate flattens toward 1. It is not a calculated loop crossover. The crossover also depends on diff-amp gain, MOSFET gm, cell dynamic resistance, and cell capacitance, none of which are in that 72 kHz figure.

Below the corner the ideal gain is about `1 / (2π f RC)`, which is about 70 at 1 kHz. The OPA2333 gain-bandwidth product is 350 kHz, only about five times 72 kHz, so the ideal number is high. A single-pole model of the amplifier still leaves a gain of order 60 at 1 kHz. A plant voltage gain of 1 then crosses over well above 1 kHz. DYN-01, 45° at Isc, mid-curve, and near open circuit, is not met by inspection of these parts.

The OPA2333 zero-corrects its 350 kHz signal path every 8 µs. A loop that still has gain near 125 kHz puts that correction on the gate. Slow the loop in simulation and keep the correction outside the bandwidth. Pick the capacitor from that result. A 100 nF or 470 nF guess is a starting point for the simulator, not a value to stuff because it appeared in a review.

The diff-amp inputs have the 499 kΩ series resistors and no capacitor to the quiet reference. The plan calls for that capacitor, the same on both inputs, because this amplifier will demodulate RF. Add the footprints with the compensation change.

### 3. The shunt symbol cannot be laid out on the assigned footprint

R100 and R200 are `Device:R_Shunt`, four pins, with the force path on pins 1 and 4 and the INA190 on pins 2 and 3. The footprint is `R_0805_2012Metric`, two pads. Pins 3 and 4 have nowhere to land. Power in the resistors is under a milliwatt; the problem is the Kelvin connection the plan requires. Assign a 4-pad footprint that exists in 3.01 Ω and 0.511 Ω, and keep force and sense joined at the component.

The sense network still bypasses the shunt. Subtract `Vcell / (R1 + R2)` from the reported current: about 1 µA on a perovskite at 1.2 V and about 8 µA on a tandem at 5.2 V.

### 4. The compliance booster can only source, and the bulk capacitance is inside the feedback

U8A plus the MMBT3904 regulates the emitter to BIAS_DIV. R2 is 0 Ω, so the inverting input and the 1 nF local feedback sit on C3 + C7 + C8, nominally 57 µF. Q1 can source the sweep current. The only DC sink is R12, 1 kΩ, 250 µA at 0.25 V.

The emitter resistance `VT / IE` is about 100 Ω at the 250 µA bleed and about 1.5 Ω at 17 mA. The open-loop time constants of that resistance into 57 µF are about 27 Hz and about 1.8 kHz. Those are not the closed-loop poles. They are the reason a 3 MHz amplifier wrapped around this follower has to be simulated at both currents: the plant moves by about 70× between idle and a tandem sweep.

A positive overshoot recovers only through the bleed until the loop turns Q1 back on. The time is `C × ΔV / 250 µA`. About 4 mV on 57 µF already takes 1 ms, which is the whole of ELEC-04. That is a real reason to simulate the release of 17 mA.

It is not a reason to treat switch charge as a 57 ms event. Twenty picocoulombs into 57 µF is under a microvolt. A few microhenries of harness at 17 mA stores enough energy to move 57 µF by a few millivolts at most. The charge that matters during break-before-make lands on the MOSFET source, which is a small capacitance while the switch is open, and that node can move a lot more than VCOMP can. See the simulation list.

Dropping R12 to 100 Ω would let the rail sink 2.5 mA and would draw about 8 mW from 3.3 V for the whole hold. That fits under the 50 mW hold limit and spends a large part of the 25 mW electronics estimate. Change R12 if the transient run shows the 250 µA bleed missing 1 ms. Otherwise leave it.

Putting 0.33 Ω in R2 and taking feedback from the emitter, before that resistor, leaves `0.33 Ω × 17 mA = 5.6 mV` on VCOMP for the whole sweep. A damper is worth trying. DC feedback has to remain from the capacitor side of it, or the sweep spends several millivolts of the stiffness ELEC-04 is about.

Q1 has no current limit. A VCOMP-to-ground short, including the short this pinout creates, turns the transistor on as hard as the op-amp can drive the 100 Ω base resistor. R2 is the 0 Ω link the plan wanted so the first article can be powered in pieces. Open it before the first sweep.

### 5. Zero and −10 mV are sweep-mode results

ELEC-01 asks for Kelvin voltages from −10 mV through 0 V up to full scale at the stated current. The sink can pull the cell positive terminal down toward the MOSFET source. In hold, that source is VCOMP, the same rail as FORCE−, so the cell voltage cannot go below the force-path drop and cannot go negative. In sweep, the source is ground and FORCE− is still at 0.25 V, which is what creates the negative range.

Tandem at 17 mA, using the datasheet peak switch resistance:

| Term | Drop |
| --- | --- |
| Shunt, 0.511 Ω | 8.7 mV |
| MOSFET allowance, 1 Ω | 17 mV |
| TS5A3159 peak at 3 V, 2.1 Ω | 36 mV |
| Harness allowance, 0.50 Ω | 8.5 mV |
| Connectors, 0.10 Ω | 1.7 mV |
| Sum | 72 mV |
| Left of the 250 mV rail | 178 mV |

Sweep mode can pass 0 V and −10 mV with that harness. Hold mode bottoms out near the 72 mV sum. A zero command in hold rails the gate and the cell sits at that ohmic floor. Firmware has to assert that channel’s SWEEP_EN before the low-voltage part of the curve. One channel at a time stays inside the booster’s 25 mA sizing. Both channels together are 20 mA on this board and were not given a separate requirement.

JP101 and JP201 are still in series with the gate, and the connectivity check requires them open. Until the jumper is fitted the servo is disconnected and the 100 kΩ keeps Vgs at 0. That is a bench interlock. It is not the flight gate path, and the idle switch state cannot be tested while it is open.

OPA2333 output swing from the rail, 10 kΩ load, is 50 mV maximum at 25 °C and 70 mV maximum from −40 °C to 125 °C. In sweep the source is at ground, so an “off” gate can still be at 70 mV. The FET has to be chosen so current at Vgs = 100 mV is negligible beside the current-sense floor. A threshold-voltage minimum of 1 V is a different number and does not say that. In hold the source is at 0.25 V, so the same output voltage is a negative Vgs. The unselected `Q_NMOS_GSD` symbol is gate-source-drain as a drawing, not a land pattern.

### 6. Sweep current returns on the global ground net

During a sweep the photocurrent comes out of the booster, through the cell, and back to ground at the switch’s ground throw. The plan’s limit is 0.3 Ω of that path shared with the reference and ADC ground: 17 mA × 0.3 Ω = 5 mV. A continuous plane is far below 0.3 Ω. A thin shared trace is not. On the tandem channel a ground error between the DAC and the diff-amp reference is divided by a gain of 0.35, so 1 mV at the reference becomes about 3 mV at the cell.

Give the switch ground throw its own net and tie it to ground at the booster capacitor with a net-tie. The 5 mV figure is the budget that tie has to protect. It is not a prediction that this board already has a 0.3 Ω plane.

### 7. The OBC connector can back-power an unpowered rail

J3 carries the SPI, mux, reset, and two sweep enables, and it does not carry a power-enable or a current monitor. There is no load switch. R1 is the 0 Ω link in 3.3 V, which is what the two-channel notes asked for so the article can be powered in pieces. The flight section of the plan still asks for a load switch and for outbound signals to pass through a buffer powered from the switched rail.

ADS8866 digital inputs are specified only up to DVDD + 0.3 V, so SCLK and CONVST clamp into the rail. AD5676R’s logic supply is the same 3.3 V rail. TMUX1108’s address and enable pins are the exception: that part’s control inputs are fail-safe. A 100 Ω series resistor limits clamp current. It does not keep a driven pin from holding the rail up. The 2.2 kΩ bleed cannot win against a forward-biased ESD diode fed from a GPIO. The buffer powered from 3V3_A is the circuit that meets the plan. The 330 Ω resistors already on the ADC data outputs cover the return direction only.

If a switch is added in front of the present capacitors, the 3.3 V rail is about 25 µF and the bleed is 2.2 kΩ. From 3.3 V to 0.1 V is about 3.5 time constants, about 200 ms. A 50 ms off interval leaves the rail near 1.3 V. Nominal capacitance overstates an X7R part under bias, which discharges faster. Recompute when the real capacitors are known. Cell injection through the 499 kΩ resistors remains the separate, smaller term the plan already budgeted at under 0.1 V into 2.2 kΩ.

### 8. The zero-voltage error table in the previous draft over-counts

At a commanded 0 V, with both Kelvin pins near VBIAS, resistor-ratio drift changes gain. It does not move the zero. The away-from-zero bar in the plan, ±(0.2% of reading + 1 mV) after a room-temperature two-point calibration, is where that term belongs. Four 0.1% resistors over 40 °C can be several tenths of a percent. That is a 5.2 V problem, on the order of 10 mV to 20 mV before calibration, and a tracking problem after it.

OPA2333 input bias is ±200 pA maximum at 25 °C, and ±150 pA typical from −40 °C to 125 °C. It is not a 2 nA term. One nanoamp of board leakage in the 129 kΩ divider impedance, referred through `(1 + 1 / 0.349)`, is about 0.5 mV at the tandem cell. That is the leakage term the plan already carries. Dividing the 129 µV by gain alone, without the `(1 + 1/G)` factor, understates it.

AD5676R relative accuracy at 16 bits is ±3 LSB maximum on the headline specification. One LSB of the 2.5 V span is 38 µV, so a few LSB referred through the tandem gain is a few hundred microvolts at the cell. It is inside the 5 mV bar. The grade on the schematic is BRUZ; confirm that orderable’s column in Rev E Table 1 before layout, and do not budget 1.5 LSB unless that column says so.

The plan’s own zero budget, about 1 mV on paper once leakage is controlled, is the number to carry. Amplifier offset itself is tens of microvolts at the cell. The 5 mV pass/fail bar is spent by leakage, a harness that uses up the compliance, or a ground error, not by the OPA2333 offset.

## Simulation

The pinout bug is a schematic fix. A subcircuit drawn from the symbol’s pin names will simulate the intended switch and hide the short.

1. Loop gain at the MOSFET gate, perovskite and tandem gains, at Isc, at a mid-curve point, and near open circuit. Sweep cell capacitance from about 1 nF to 10 µF. Compare the present 2.2 nF with a slower network. The pass is 45° of phase margin and a crossover near or below 1 kHz, with the 8 µs auto-zero outside that bandwidth.
2. VCOMP load step, 0 to 17 mA and back, with the booster, 57 µF, and 1 kΩ bleed. Record overshoot and the time to return inside 1 mV. Try a series damper only with DC feedback taken on the capacitor side of it. Decide on a smaller R12 from that waveform.
3. Break-before-make at the source node, with the switch capacitance and a few microhenries of harness, not with the 57 µF as the switched node. The source has to stay inside the switch’s analog range. The cell’s Kelvin voltage during the handoff is the measurement that says whether the glitch is acceptable. The plan forbids an open-circuit dwell as a switching step; a few tens of nanoseconds is that part’s break time, and the cell voltage during it is what has to be measured.
4. Command 0 V and −10 mV at 17 mA with the 0.5 Ω harness, once in sweep and once in hold. Sweep should land inside ±5 mV on a perfect model of the amplifiers. Hold should sit near the ohmic floor. That pair of runs is the check on finding 5.

## Before layout, still open in the plan

The force-lead resistance is still an allowance. The perovskite open-circuit recovery time is still the reason eight holds exist, and it has not been measured on these coupons. The payload temperature range is unset. The load MOSFET, the two shunt orderables, and the exact amplifier and converter orderables still need a pin and footprint audit. Nothing here is a radiation, latchup, or thermal-vacuum result. With the switch corrected, continuous heat is the cell power in each load MOSFET, about 60 mW on a tandem near maximum power, plus about 50 mW in the compliance transistor only while that channel is sweeping.
