# PvTracer eight-channel plan, Rev 4

> Superseded for requirements and release decisions by [PvTracer specification, Rev 5](PvTracerSpecRev5.md), dated 22 October 2026. Retained as historical design rationale; its status statements and open-item list describe the earlier revision.

19 October 2026. This replaces the electrical sizing in `PvTracerPlan.md` (Rev 3). The October architecture review and the two-channel A0 schematic still stand as the reasons for the measurement topology below. Rev 3's currents, merged sense leads, and part numbers do not.

**22 October 2026.** The always-on shared return is rejected. Holding every cell through that return draws about 0.23 W from the battery for the whole sunlit pass, against about 0.025 W when hold current circulates locally. The battery budget cannot take the difference. Each channel gets a return switch again. The Rev 3 decoder polarity bug is corrected below rather than avoided by deleting the switch. The next build is a two-channel schematic and PCB, one perovskite channel and one tandem channel.

The cell limits live in `cell-ranges.json`. That file is the record of what was stated. The stuffing table in this plan is a design choice on top of those limits.

Nothing here has been simulated, built, or measured. Requirements are written so a later schematic can be checked against them. Estimates are labeled as estimates.

## What changed

The instrument is no longer a high-current problem. The largest cell is 17 mA. The difficult cell is the tandem, because it reaches 5.2 V, and the zero has to land within a few millivolts.

| | Rev 3 plan | Cells as stated 19 Oct 2026 |
| --- | --- | --- |
| Perovskite | 100 mA full scale, about 2.25 V | 3.0 mA, 1.2 V |
| Silicon | 200 mA full scale | 8.5 mA, 1.9 V |
| Tandem | 350 mA full scale, about 2.25 V (3.1 V with a divider) | 17 mA, 5.2 V |
| Zero | −50 mV of compliance, treated as the sweep end | Commanded 0 V within ±5 mV at the Kelvin terminals, plus a −10 mV point |

Consequences that drive the circuit:

- An analog switch or a small MOSFET can carry the current. The TS5A23159 rating problem is gone. So is the 1.5 W vacuum heat problem in the cell loads.
- A 5.2 V cell does not fit in a 3.3 V amplifier input or a 2.5 V DAC. The tandem path has to attenuate. Unity gain, as drawn on A0, cannot command or measure it.
- Getting to 0 V is easy on compliance and strict on offset. A 250 mV return still has about 200 mV of spare headroom at 17 mA. A general-purpose op-amp offset, multiplied by the tandem attenuation, can spend the whole ±5 mV budget. The voltage amplifiers are zero-drift for that reason.
- Eight continuous holds are electrically cheap at these currents. They stay in the design because of the perovskite recovery time, not because a shared load would overheat a switch.

## Cell limits and print-time ranges

Stated maxima, from `cell-ranges.json`:

| Group | How many | Voltage max | Current max |
| --- | --- | --- | --- |
| Perovskite | 4, carried forward from Rev 3 | 1.20 V | 3.0 mA |
| Silicon | 2, carried forward | 1.90 V | 8.5 mA |
| Tandem | 2, carried forward | 5.20 V | 17 mA |

The four-plus-two-plus-two mix was not restated when these voltages were given. Every channel footprint is identical, so a different mix is a stuffing change.

Full scale sits about 15% above the stated maximum, on common 0.1% resistors, with the stated maximum producing less than 2.40 V at the ADC. VBIAS is 0.250 V. The current-sense gain is the INA190A4's fixed 200 V/V.

| Group | Voltage full scale | Current full scale | R1 | R2 | Gain R2/R1 | Shunt |
| --- | --- | --- | --- | --- | --- | --- |
| Perovskite | 1.50 V | 3.5 mA | 499 kΩ | 698 kΩ | 1.399 | 3.01 Ω |
| Silicon | 2.20 V | 10 mA | 499 kΩ | 475 kΩ | 0.952 | 1.07 Ω |
| Tandem | 6.00 V | 20 mA | 499 kΩ | 174 kΩ | 0.349 | 0.511 Ω |

R2 on a tandem channel is two 348 kΩ resistors in parallel. If one opens, the gain changes and a calibration check can see it, but the amplifier pin stays inside the 3.3 V rail. A single open 174 kΩ would connect the pin toward 6 V through 499 kΩ and past the amplifier's absolute maximum. The extra pad is on every channel because the footprint is shared. Perovskite and silicon may leave the second pad empty; their open-circuit voltage cannot pull a pin through the rail.

To retarget a channel at assembly:

- Set the gain so `gain * V_full_scale + 0.250 V` is at most 2.35 V.
- Set the shunt so `200 * Rshunt * I_full_scale` is about 2.05 to 2.15 V.
- Keep R1 near 499 kΩ unless a measured leakage or loading number says otherwise. Lower R1 loads the cell. Higher R1 makes surface leakage a larger voltage error.

At the stated maxima the ADC codes land near 2.0 V, using most of the 2.5 V DAC span without sitting on the rail:

| Group | Voltage at stated max | Current-sense output at stated max |
| --- | --- | --- |
| Perovskite, 1.20 V and 3.0 mA | 1.93 V | 2.06 V |
| Silicon, 1.90 V and 8.5 mA | 2.06 V | 2.07 V |
| Tandem, 5.20 V and 17 mA | 2.06 V | 1.99 V |

## What the circuit is

Eight cells. Each cell has its own four-wire Kelvin connection, its own shunt, its own current-sense amplifier, and its own dual op-amp. One half measures the cell voltage. The other half holds that voltage at a DAC setpoint by driving an N-channel MOSFET sink. All eight holds run at once. The OBC sweeps one cell by writing a new setpoint; it does not move the others.

Each cell negative (FORCE−) is tied to a shared 0.250 V compliance rail, VCOMP. The load MOSFET source is not tied there permanently. A per-channel switch selects it:

- Hold, which is the idle and the power-up state: source connected to VCOMP. Cell current circulates locally, FORCE+ through the shunt and MOSFET and back into FORCE−. The battery does not supply that current.
- Sweep, one channel at a time: source connected to ground. VCOMP then sources only that channel, about 17 mA and about 60 mW from 3.3 V for the length of the sweep.

```text
FORCE+ -- shunt -- MOSFET drain
MOSFET source -- switch -- VCOMP in hold, GND in sweep
FORCE- -------- VCOMP (0.250 V, boosted buffer, sized for one channel)

SENSE+ -- R1 -- diff-amp (+) -- R2 -- VBIAS
SENSE- -- R1 -- diff-amp (-) -- R2 -- VMEAS
VMEAS = VBIAS + (R2/R1) * (SENSE+ - SENSE-)
VSET  = VBIAS + (R2/R1) * commanded cell voltage

INA190 REF = VBIAS
IMEAS = VBIAS + 200 * Rshunt * I_force
```

VBIAS and VCOMP are separate nets, as on A0. VBIAS is a quiet 0.250 V used by the diff-amps, the DAC comparison, and the current-sense reference. VCOMP is the same nominal voltage and carries the photocurrent. Sharing one buffer for both would put the cell current into the measurement reference.

A0's per-channel difference amplifier stays. Rev 3's merged SENSE− does not. A shared negative sense reports the average return, and a few tens of milliohms of harness at even 17 mA is already comparable to the 5 mV zero.

The servo is the A0 arrangement: the MOSFET inverts, so the cell measurement goes to the non-inverting input and the DAC voltage goes to the inverting input, with the compensation capacitor from the op-amp output back to the inverting input. The 2.2 nF and 47 Ω values on A0 were for a different amplifier and a different current. They are not the Rev 4 network. Crossover needs to be designed for the OPA2333 and kept well below its internal switching, then checked near Isc, maximum power, and open circuit.

### Return switch

Local circulation is the baseline because of the battery, not because of heat. Summed across the stated maxima, all eight cells make 63 mA. Fed continuously from 3.3 V, that is 0.21 W on top of about 25 mW of electronics, for the entire sunlit hold. With the switch in hold, the sunlit idle is the electronics floor, about 0.025 W. The rejected always-on return stays in this file only as that comparison.

Rev 3's switch wiring was backwards, and it must not be copied. The SN74LVC138A idles with every output high, and the TS5A23159 was wired so high connected the MOSFET source to ground. Idle therefore put all eight cells on the sweep return and pulled their photocurrent from the battery. Do not use that decoder. On the two-channel board, one GPIO per channel is the control, with a resistor that defines the undriven level as hold. An analog SPDT is acceptable at 17 mA, provided its on resistance over temperature is budgeted (2 Ω at 17 mA is 34 mV, and the 250 mV rail can afford it) and its function table is checked for the idle level, reset, and the powered-off pin state. The idle level selects VCOMP. The asserted level selects ground.

Break the hold path before making the ground path, so VCOMP is never shorted to ground. Do not park the cell at open circuit in order to switch. The source step is 250 mV and the loop has to ride through a short transient; measure that glitch. A required open-circuit dwell is the ionic disturbance the hold exists to avoid. The measurement-mux address is not the switch control.

The compliance booster is sized for one sweeping channel, about 25 mA, not for 74 mA continuous. Dissipation during a tandem sweep is about 50 mW, which a SOT-23 can carry. The cell MOSFETs see the cell's own power, about 60 mW on a tandem near maximum power and a few milliwatts on a perovskite. A SOT-23 is enough there too. Sweep current returning to ground at the switch has to reach the booster's local ground capacitor without sharing the sense or ADC reference path. At 17 mA, 0.3 Ω of shared ground is 5 mV, which is the entire zero budget.

VCOMP at 0.250 V is more headroom than the drop requires. It is kept because the harness resistance is still an assumption, and because a later switch would consume some of it. Force-path drop at the stated maximum current, using a deliberately loose 1 Ω MOSFET allowance, 0.50 Ω round-trip harness, and 0.10 Ω of connectors:

| Group | Shunt | MOSFET at 1 Ω | Harness 0.50 Ω | Connectors 0.10 Ω | Total | Left of the 250 mV rail |
| --- | --- | --- | --- | --- | --- | --- |
| Perovskite, 3.0 mA | 9.0 mV | 3.0 mV | 1.5 mV | 0.3 mV | 14 mV | 236 mV |
| Silicon, 8.5 mA | 9.1 mV | 8.5 mV | 4.3 mV | 0.9 mV | 23 mV | 227 mV |
| Tandem, 17 mA | 8.7 mV | 17 mV | 8.5 mV | 1.7 mV | 36 mV | 214 mV |

True zero at 17 mA stops being possible only if the force path exceeds `0.250 / 0.017 = 14.7 Ω`. The requirement on the MOSFET is `Rds(on) ≤ 1 Ω` at the gate voltage the loop actually uses, across temperature. That is a loose bar and any small logic-level 20 V FET meets it. The FET still has to be chosen for linear service at about 60 mW, and its gate pull-down must hold it off while the op-amp is unpowered.

The compliance rail has to be stiff. A 17 mA step into a slow or resistive regulator moves every other cell's negative terminal until that cell's own loop corrects it. Requirement: a step from hold current to Isc on the tandem channel moves any other channel's Kelvin voltage by less than 1 mV after 1 ms. Local ceramic capacitance on VCOMP is expected, on the order of 47–100 µF, voltage rating well above 0.25 V so the capacitance is actually there. This is a simulation and bench item, not a result.

### Amplifiers

Per channel, one OPA2333 dual:

- Offset 10 µV maximum, drift 0.05 µV/°C maximum, about 17 µA per amplifier.
- Supply 1.8 V to 5.5 V. Inputs exist only inside that range. There is no fail-safe claim: pins past the rails must be current-limited to 10 mA, which the 499 kΩ series resistors do.
- The internal auto-calibration can mix with a fast servo or with RF. Loop bandwidth stays low (the sweep is 100 ms, so a crossover near or below 1 kHz is the right neighborhood). Input resistors plus a small capacitor to the quiet reference are the RF filter. If a bench loop shows chopper tones in the cell voltage, the fallback is an OPA2310 servo and a fresh look at the tandem zero budget. Do not take that fallback on paper; the tandem attenuation turns 1.3 mV of OPA310 offset into about 5 mV at the cell.

Shared OPA2310 sections buffer the DAC reference and VBIAS, and drive the VCOMP booster. Those nodes are calibrated by reading them. They do not need zero-drift. Keep the booster transistor; the OPA310's guaranteed short-circuit current is specified at 5.5 V and is not a 3.3 V guarantee for a continuous 25 mA.

INA190A4, gain 200, reference at VBIAS, supply 3.3 V. Its specified common-mode range is −0.2 V to 40 V, which covers a 5.2 V cell sitting on a 0.25 V return. Enable is tied on. The SPICE model is not valid as an accuracy proof at 3.3 V; the datasheet table used here is specified from 1.8 V to 5.0 V.

### Reaching 0 V, and the ±5 mV claim

The lab sweeps use a Keithley 2400 with Vmin set to 0, and the lowest reported voltage sits around 3–5 mV. The flight requirement is stricter in one direction and honest in the other:

- The servo shall be able to hold the four-wire terminal voltage at a command of 0.000 V and at −0.010 V while the cell is producing its stated maximum current.
- After a room-temperature two-point voltage calibration, a command of 0.000 V shall read back within ±5 mV on an independent meter at the cell terminals, at that current, over the temperature span later agreed for the payload. The paper estimate inside that span is about 1 mV, not 5 mV. The 5 mV number is the pass/fail bar against the lab curves.

Paper budget at a commanded 0 V, tandem channel, cell-referred. Gain error does not move a zero. Offset does.

| Term | Uncalibrated | After cal, 40 °C away |
| --- | --- | --- |
| Diff-amp offset, 10 µV times (1 + 1/0.349) | 39 µV | drift 8 µV |
| Servo offset, 10 µV / 0.349 | 29 µV | drift 6 µV |
| Bias current, 200 pA in the 129 kΩ divider impedance | 0.10 mV | rises with temperature; still sub-millivolt on the datasheet |
| 1 nA of board leakage in that same impedance | 0.5 mV | assembly-dependent |
| DAC linearity, a few LSB into a gain of 0.35 | a few hundred microvolts | grade-specific; confirm before layout |

The term that can actually approach 5 mV is leakage across a dirty 499 kΩ network, or a loop that has run out of compliance because a harness is far worse than 0.5 Ω. Amplifier offset is no longer the term. That is why the zero-drift part is worth the loss of fail-safe inputs.

Away from zero, the gain resistors dominate. Four independent 0.1%, 25 ppm/°C resistors can be several tenths of a percent adverse before calibration, which is about 10–20 mV at 5.2 V. A two-point calibration removes the room-temperature gain error. What remains is how well the ratio tracks temperature. Proposed acceptance target, after that calibration, over a 40 °C span:

- Voltage: ±(0.2% of reading + 1 mV)
- Current: ±(0.25% of reading + 0.2% of that channel's full scale)

On the 3 mA channel, 0.2% of full scale is 7 µA, so the current bar is on the order of ±15 µA near full scale. The INA190A4's 15 µV maximum offset across 3.01 Ω is 5 µA, and its gain error is ±0.3% before calibration. The target fits the part only after a per-channel zero and gain calibration. It is not a claim that an uncalibrated board meets it.

A matched resistor network (ratio drift on the order of 1 ppm/°C) is the upgrade if the tandem voltage has to stay inside about 1 mV over temperature without trusting discrete-resistor tracking. It is not the baseline. Discrete 0.1% thin film is.

The sense network loads the cell by about `V_cell / (R1 + R2)`. That is roughly 1 µA on a perovskite at 1.2 V and about 8 µA on a tandem at 5.2 V. It bypasses the shunt. Subtract it in the current equation, using the measured cell voltage and the stuffed resistor values.

### DAC, ADC, and the reference

AD5676R, all eight outputs used. This is the correction from the review: the AD5686R is a quad. GAIN strapped for the 2.5 V span, not the 5 V span, because the supply is 3.3 V. RSTSEL strapped so reset is midscale, not zero. Zero scale would command a negative cell voltage at power-up. Midscale commands about 0.71 V, 1.05 V, and 2.86 V on the perovskite, silicon, and tandem gains. All three sit between a short and open circuit, so a reset hold is a reasonable voltage until the OBC writes a real setpoint.

The OBC rewrites all eight DAC channels on a regular cadence, about once a second, whenever it is awake. A radiation bit flip in a DAC register then lasts one cadence, not until the next sweep day.

Two ADS8866 converters, shared conversion trigger, separate data pins, as on A0. The ADS8353 does not run from 3.3 V; that finding stands. The ADS8866 reference pin is specified from 2.5 V to 5 V. The DAC's 2.5 V output can sit slightly below 2.5 V, so the ADC reference is the DAC reference buffered at a gain of 1.024, nominally 2.560 V, with the A0 2.40 kΩ / 100 kΩ pair or an equivalent 0.1% pair. Signals are scaled to stop at 2.40 V, below both the DAC full scale and the ADC reference.

Readout muxes are TMUX1108, two banks per measurement so eight cells and the calibration inputs fit. On the two-channel board one TMUX1108 per measurement is enough. Address and bank select are independent of the return switch. Calibration inputs on both the voltage mux and the current mux: ground, VBIAS, the buffered ADC reference divided by two, and VCOMP. Ground and VBIAS check the ADC zero. The divided reference checks gain against the same raw reference the DAC uses; it is not an independent volt. VCOMP is a health reading. Per-channel gain and offset still need a ground calibration with a meter on the Kelvin pins. These four inputs do not replace that.

### Power, from the 3.3 V rail only

The bus offers 3.3 V, 5 V, and 12 V, each up to 10 W. Rev 4 uses 3.3 V only. Attenuating the 5.2 V cell into a 2.5 V DAC is still required if the analog rail is 12 V, because the DAC full scale does not become 12 V. A higher rail would add a regulator or a second power domain for a problem the divider already solves.

Estimated draw from the battery:

| Path | When | Power from 3.3 V |
| --- | --- | --- |
| Electronics: amplifiers, DAC, ADCs, muxes, bleed | always | about 25 mW |
| Photocurrent | hold, local loop | about 0 |
| Photocurrent | one channel swept at 17 mA | about 60 mW, for that sweep only |
| Eclipse | cells dark | about 25 mW |

The rejected always-on return would have been about 0.23 W for every sunlit hold. That figure is the reason it was scratched. The 10 W rail limit was never the constraint. The battery is.

A load switch sits between the bus and the payload rail. The OBC can open it. The trip point has to sit above normal operation plus capacitor inrush and below a hard fault: 200 mA is the working target. A sustained latchup of a few tens of milliamps will not trip a 200 mA limit. That is accepted for this pass; the OBC's ability to power-cycle, and a current telemetry resistor the OBC can read if a pin is free, are the detection path. The TPS25947 from Rev 3 is not the part. Its specified limit starts at 0.5 A.

The 2.2 kΩ bleed keeps an unpowered rail from rising when illuminated cells push current through the amplifier protection diodes. Worst-case injection with every cell at its stated open-circuit voltage is about 40 µA through the 499 kΩ input resistors, which would lift an open rail. Into 2.2 kΩ the rise is under 0.1 V. The bleed also discharges the rail when the load switch opens; the off time has to be long enough for the actual capacitance, not a copied 50 ms.

Outbound OBC signals go through a buffer powered from the switched payload rail, with series damping. The ADC data line returns through about 330 Ω, as on A0. The payload connector grows past the old ten-signal list: SPI, DAC chip select, ADC conversion, four mux controls, power enable, and a fault or current-monitor return, plus 3.3 V and ground. Pinout is fixed at schematic time.

### Holding the cells, and what dropping that would change

Mobile ions in a perovskite move under the cell's own field. Left at open circuit, they rearrange, and the IV curve taken afterward is a different curve until they settle. A recommendation from a separate discussion was about 2 seconds of settling after an open-circuit dwell, for a sweep of about 100 ms. That time has not been measured on these coupons. Treat 2 s as a planning number, and measure it.

If each idle cell floats at open circuit and must settle before its own sweep, eight cells take

`8 * 0.1 s + 7 * 2 s = 14.8 s`

or 16.8 s if a recovery cannot overlap the previous sweep. The 10.8 s figure from that discussion is the same order. It is not the arithmetic of 2.0 s plus 0.1 s.

With a hold on every channel, the eight sweeps are `8 * 0.1 s = 0.8 s`, and no cell is parked at open circuit in between. A short visit to open circuit at the top of that cell's own sweep still happens if the sweep starts there. That is milliseconds on the cell being measured, not seconds on the other seven.

Illumination during the campaign depends on body rate. A nadir-fixed CubeSat follows the ISS orbital rate, about 0.065 °/s. A residual tumble can be 1 °/s or more. Flat-plate current goes as cos of the sun angle, and the fractional change is about `tan(θ)` times the angle change in radians. At 45° from normal:

| Body rate | Angle in 0.8 s | Intensity change in 0.8 s | Angle in 14.8 s | Intensity change in 14.8 s |
| --- | --- | --- | --- | --- |
| 0.065 °/s, ISS nadir | 0.05° | 0.1% | 1.0° | 1.7% |
| 1 °/s | 0.8° | 1.4% | 15° | 29% |
| 5 °/s | 4° | 7% | 74° | sun passes edge-on |

Near normal incidence the cosine is flat and even 15 s is a small change. Off-normal, or during a tumble, the long campaign mixes attitude into the IV curve. Hold removes that mix and removes the ionic wait. Both are reasons to keep eight servos.

Dropping the hold would change the circuit more than it first appears, and less than it would have at 350 mA. One shared servo, one current amplifier, and an analog mux in the force and sense leads would replace seven of the eight analog channels. At 17 mA that mux is a real part, inside its current rating, which it was not in Rev 3. The cost and the part count would fall. The transfer has to be break-before-make, or two servos fight, and the idle cells sit at open circuit for the whole campaign. That is the option to reopen if a measured ionic recovery on these coupons is actually milliseconds and the spacecraft is known to be sun-fixed and steady during the sweep. It is not the Rev 4 baseline.

The DAC holds a voltage, not a maximum-power point. The OBC computes a new voltage from settled measurements and writes it. Between writes the analog loop keeps the last voltage with no bus traffic. A sink cannot pull a cell above the open-circuit voltage the light is producing, and it cannot trace a dark curve. Dark and forward-bias characterization stays a lab measurement.

### Space environment

ISS orbit, inside a CubeSat, is a modest total-dose environment compared with higher orbits, and it is still a single-event environment. Commercial parts are not accepted here as radiation-hardened. What the board does provide:

- A load switch the OBC can cycle, so a latched-up rail can be removed.
- No path for an illuminated cell to power the rail through a protection diode except the current the 499 kΩ resistors allow, held under 0.1 V by the bleed.
- DAC codes refreshed on a cadence, so a bit flip has a bounded lifetime.
- Ceramic capacitors only, thin-film resistors, no wet electrolytics.
- A cell MOSFET rated for at least twice the 6 V a tandem can place on the drain. A 20 V or 30 V logic-level part.
- Component temperature rating −40 °C to +85 °C or wider. The payload's actual temperature range is not known.

What it does not provide: a total-dose lot guarantee, a latchup test, a conformal-coat spec, or a thermal model. Those remain open. With local circulation the continuous heat is the cell power in each load MOSFET, about 60 mW for a tandem near maximum power. The compliance transistor adds about 50 mW only while a tandem channel is sweeping.

A four-layer board is still the plan. The reason is a continuous ground under the Kelvin and reference circuitry. Heat no longer requires it. A two-layer board is the cost fallback if a layout trial shows the analog performance holds.

### Compared with the Keithley sweeps

The lab instrument will remain the more accurate voltmeter and the only instrument that can source a dark curve. Rev 4 is the better flight measurement for these cells if the checks below pass:

- Four-wire terminal voltage at a commanded 0 V, within ±5 mV, at 17 mA, which is at or inside the 3–5 mV floor of the existing curves, with an extra point at −10 mV.
- Per-channel ranges stuffed so a 3 mA cell and a 17 mA cell each use most of the converter.
- The other cells held at a defined voltage during a sweep, so the curve is not taken after an open-circuit soak and not taken across a tumbling sun angle.
- About 25 mW from the battery while holding in the sun, and about 60 mW extra only during a tandem sweep.

It is not yet shown to be any of those things. The next evidence, before an eight-channel layout, is a simulation of one tandem channel and one perovskite channel at these resistor values, with a nonideal cell and a four-wire harness, followed by the same two channels on the bench against the Keithley.

## Requirements

| ID | Statement |
| --- | --- |
| ELEC-01 | Each channel can hold its Kelvin voltage from −10 mV through 0.000 V to its stuffed full scale, at its stated maximum current, without the MOSFET, the compliance rail, the current-sense output, or the ADC saturating. |
| ELEC-02 | After room-temperature two-point calibration, a command of 0.000 V at the stated maximum current produces a Kelvin voltage within ±5 mV over the payload temperature span. |
| ELEC-03 | After the same calibration, voltage error stays within ±(0.2% of reading + 1 mV) and current error within ±(0.25% of reading + 0.2% of channel full scale) over a 40 °C span from the calibration temperature. These are proposed bars, not measured results. |
| ELEC-04 | A full-scale current step on a tandem channel moves any other channel's Kelvin voltage by less than 1 mV after 1 ms. |
| ELEC-05 | Payload electronics draw under 50 mW from 3.3 V during hold. Hold photocurrent comes from the cell, not the battery. A single swept channel at 17 mA draws under 100 mW from 3.3 V for the duration of that sweep. |
| DYN-01 | The voltage loop, with the OPA2333 and the stuffed gain, has at least 45° of phase margin at Isc, at a mid-curve point, and near open circuit, into the cell capacitance later measured or bounded. |
| DYN-02 | A sweep of one channel completes in about 100 ms for on the order of 60 points, comparable to the lab sweep. Eight held channels complete in under 2 s, including calibration-mux readings. |
| SPACE-01 | With the payload rail switched off and every cell at its stated open-circuit voltage, the payload rail stays under 0.1 V. |
| SPACE-02 | No wet electrolytic capacitors. Signal-path capacitors are C0G or a similarly stable dielectric. Bulk capacitors are X7R. |
| SPACE-03 | Each tandem load MOSFET has a drawn thermal path for about 60 mW of cell power. The compliance transistor is sized for one channel, about 50 mW during a sweep. |
| SAFE-01 | DAC reset state is midscale. An unpowered servo leaves every load MOSFET off. |
| SAFE-02 | Mux address and bank select do not change the return switch. An undriven, reset, or unpowered switch control leaves every channel in hold. |
| SAFE-03 | Tandem gain-set R2 is two resistors in parallel. |

## What A0 already settled

Keep these. They were the corrections that survived contact with the datasheets.

- Separate SENSE− per cell. No averaged pedestal feedback.
- VBIAS quiet, VCOMP the current return.
- AD5676R as the eight-channel DAC. Two ADS8866 on 3.3 V. TMUX1108 for readout.
- ADC reference buffered a little above the DAC's 2.5 V so the converter's 2.5 V minimum is not the operating point.
- Measurement selection does not operate a power switch.
- Gate pull-down so a floating gate cannot turn a MOSFET on.
- Four-wire connectors, cell negatives not tied to the chassis.

Leave these behind. They belonged to the 100 mA and 350 mA sizing, or to the bench article.

- 0.100 Ω and 0.030 Ω shunts, and unity-gain voltage sensing.
- Manual HOLD/SWEEP headers and gate-arm jumpers as the only return. The two-channel board uses a real switch so the idle state can be tested.
- The external bench compliance supply as the flight VCOMP implementation. The booster on this board is sized for one channel.
- DMN2024UFDF in a package the Rev 3 text mis-identified, and the 1.5 W thermal story.
- ADS8353, AD5686R, the SN74LVC138A wired as the return selector, and TPS25947. An analog SPDT is allowed if its idle level is hold and its on resistance is in the compliance budget.

## Corrections for the two-channel schematic and PCB

One perovskite channel and one tandem channel, stuffed from the table above, on identical footprints. This is the list of things that are easy to copy from A0 or from Rev 3 and that would make the board wrong.

1. **Switch idle level is hold.** Undriven, reset, and payload-rail-off all leave the MOSFET source on VCOMP, or the load MOSFET off. They do not leave it on ground. One GPIO per channel with a resistor pull to the hold level. No 3-to-8 decoder. Break the hold connection before making ground. Do not insert an open-circuit dwell as a switching step.
2. **Do not copy the A0 gain network or shunts.** A0 is unity gain with 1 MΩ resistors, a 0.100 Ω shunt, and a 0.030 Ω shunt, sized for 100 mA and 350 mA. This board is the Rev 4 stuffing: 499 kΩ / 698 kΩ and 3.01 Ω on the perovskite channel, 499 kΩ / 174 kΩ (two 348 kΩ in parallel) and 0.511 Ω on the tandem channel.
3. **Keep the two sense leads separate, and keep VBIAS separate from VCOMP.** SENSE− meets FORCE− only at the cell. The INA190 reference pin is VBIAS. On the DDF and RSW packages, ENABLE is tied to the supply. A floating enable pin is off, and the current reading is gone.
4. **The ADC filter hangs on a buffer, not on VMEAS.** The OPA2333 output is inside the hold loop and is specified into 10 kΩ. A mux plus 1 nF tied straight to that pin changes the loop of whichever channel is being read. A0's buffer after the mux is the right arrangement.
5. **DAC and ADC straps.** AD5676R, not the quad AD5686R. GAIN strapped for the 2.5 V span. RSTSEL strapped for midscale. Unused DAC outputs left open. Two ADS8866 on 3.3 V, not an ADS8353. ADC reference buffered to about 2.56 V so a low DAC reference does not sit under the converter's 2.5 V minimum. Copy the SPI mode from the datasheet figure after checking it; A0 tied DIN high for three-wire operation.
6. **Load MOSFET.** 20 V or 30 V, SOT-23, firmly off at 100 mV Vgs, because the OPA2333 output stops 50–70 mV above its negative rail. If the package has a thermal pad, the pad follows that device's pin net. It is not automatically ground.
7. **Layout paths that can spend the 5 mV budget.** Four-terminal shunt footprint. Sense and force copper join only at the connector. Sweep current from the ground throw of the switch returns to the booster capacitor without sharing the ADC and sense reference. Guard the OPA2333 input nodes; at 499 kΩ, 1 nA of leakage is a few hundred microvolts at the cell. No TVS on a sense pin. The two diff-amp input networks stay identical, including any capacitor. Compensation parts are footprints with a starting value, marked unvalidated for the OPA2333. The 2.2 nF and 47 Ω on A0 are not that value.
8. **Polarity and protection.** Current leaves FORCE+. Mark it on the connector. A reversed cell is not regulated by this sink. Rail bleed and the series input resistors stay, so an illuminated cell cannot lift an unpowered rail. Do not use a TPS25947. Bring-up test points on VCOMP, VBIAS, the ADC reference, both gates, both sources, and both Kelvin pairs. A 0 Ω link in series with 3.3 V and with VCOMP so the first article can be powered in pieces.

## Open items

1. Measure the actual force-lead resistance. The 0.50 Ω budget is a guess, and it is the largest uncertain term in the zero headroom.
2. Measure how long these perovskite coupons take to become repeatable after an open-circuit dwell. The eight-servo decision rests on that being seconds rather than milliseconds.
3. Confirm the payload temperature range. Continuous heat is now about 60 mW in a tandem load MOSFET, not 0.2 W in the compliance transistor.
4. Pick the exact OPA2333, INA190A4, AD5676R, and ADS8866 orderable numbers and check pinouts, reset straps, and grades against this text before drawing them.
5. Simulate one perovskite channel and one tandem channel at the stuffed values, including harness resistance, then repeat on the bench against the Keithley with the zero point read by an independent meter.
