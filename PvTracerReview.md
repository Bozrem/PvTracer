# PEROVSAT PV tracer: early architecture review

Reviewed 15 October 2026 against `PvTracerPlan.md`, Rev 3. This is a document and datasheet review, with hand calculations; no schematic, SPICE simulation, prototype, or flight qualification was available or performed.

## Recommendation

Keep the core idea: eight continuously active, DAC-set analog loads with shared measurement electronics. A voltage-holding MOSFET load needs little control power, and fits the stated aim much better than repeatedly powering complete AMUs and switching the cells to separate loads.

**Rev 3 needs an architecture correction before schematic/layout work.** The important problems are real Kelvin sensing, the return switches, and the shared pedestal's active-sweep power and fault behavior. Several component descriptions also disagree with their datasheets.

The user's clarified requirements are true **0 V / Isc** measurement, low spacecraft-bus power, simpler electronics, and integrated continuous hold. Near-short-circuit extrapolation is therefore excluded as the baseline. A −50 mV endpoint is useful compliance margin, but has not separately been established as a science requirement. Specify how close to true terminal zero the Isc sample must be, and provide enough negative compliance to cross that zero under worst-case current and harness resistance.

My preferred next step is a two-channel engineering prototype: one high-current tandem channel and one perovskite channel, with independently selectable measurement and sweep mode. Compare a corrected version of the present arrangement against the shared-sweep option below before replicating eight channels.

## Alternatives worth considering

### A. Correct the present eight-load architecture — lowest change

Retain eight DAC-controlled CV sinks, per-channel current shunts, and a shared ADC. Replace the underrated return switches with a properly rated low-resistance implementation. Sense each cell's actual differential Kelvin voltage; do not merge the negative sense leads. Separate readout selection from sweep/compliance selection. Use a lower-power ADC and a valid eight-channel DAC.

This avoids a second precision load and load-transfer handoff, and is probably the shortest development path. It still needs a shared pedestal whose transients and failure can affect every channel. Its low idle power does not imply low sweep power. Do not remove the true-zero capability to simplify it.

An optimization to investigate is enabling the extra compliance only for the Isc/low-voltage measurement segment. Demonstrate the transition on the bench: do not assume that switching the source by 250 mV under load is benign, or insert repeated Voc excursions without considering the science protocol.

### B. Eight simple hold loads + one shared precision sweep frontend — strongest competing architecture

Each cell keeps a small analog CV load for continuous hold. A high-current selector and separate Kelvin selector transfer one cell to a shared precision force-voltage/measure-current circuit for its sweep, including true 0 V. The other seven cells remain on their own hold loads. Power or enable the sweep frontend only when needed.

This preserves the useful feature that motivated the design while concentrating precision current measurement, special zero-crossing compliance, and their calibration in one frontend. The plan's rejection of a single shared load applies to a shared load **without** local hold loads; it does not rule out this hybrid.

Costs: high-current switching, additional routing, and a carefully controlled handoff. Two voltage servos connected to the same cell can fight; break-before-make can briefly leave it at Voc. Preposition setpoints, bound transition duration, and measure the actual cell-voltage excursion. Kelvin sensing can correct selector voltage drops at the cell, but cannot eliminate their required voltage headroom, heating, or leakage. A tiny negative charge pump is not automatically sufficient: a negative load-return rail may have to handle the entire 350 mA photocurrent.

**Choose B if it measurably simplifies and isolates the precision/compliance circuitry enough to justify the selector and transfer sequence.** It is an architecture candidate, not a completed or proven schematic.

### C. Per-cell switching converters with programmable input-voltage regulation — only if thermal recovery matters

Instead of dissipating cell power in linear loads, a converter can regulate each cell's operating voltage and transfer energy to an accepting bus or storage element. That could reduce much of the plan's 1.50 W of load heat.

It introduces eight switching power stages, ripple and measurement timing concerns, a receiving-bus requirement, and additional failure paths. Ordinary harvesting MPPT behavior does not itself provide arbitrary setpoint holding or true Isc sweeps; many implementations would still need a separate measurement load. Given that the main complaint is AMU complexity, I would not select this unless the spacecraft thermal/power budget makes energy recovery valuable.

### Options I would deprioritize

Switched resistor banks have almost no static control power but hold resistance, so cell voltage changes with illumination and temperature. A capacitor-charge sweep can be simple, but gives less direct control over sweep rate and measurement history. A multiplexed DAC with analog sample-and-hold reduces DAC channel count but adds leakage, droop, and refresh requirements. None is an obvious improvement for precise, continuous perovskite voltage hold plus true Isc.

## Findings that affect the architecture

### 1. Merging eight SENSE− leads destroys independent Kelvin correction

Plan locations: [pedestal and Kelvin merge](/Users/remybozung/PerovSat/PvTracer/PvTracerPlan.md:138), [measurement equations](/Users/remybozung/PerovSat/PvTracer/PvTracerPlan.md:171).

Eight equal 100 Ω resistors feeding one high-impedance node produce approximately the average of the eight remote negative-terminal voltages. They limit circulating sense current; they do not eliminate it or make those terminal voltages identical. A shared feedback amplifier cannot independently regulate eight different remote points.

For example, 350 mA through 100 mΩ of return wiring gives 35 mV of drop. That is far larger than the ±1.5 mV holding target. Subtracting the averaged pedestal from every positive sense reading leaves the individual return-drop error. The same error contaminates the control loop, not just the reported voltage.

Use a real differential sense path for each holding loop, or explicitly accept and budget a board-referenced hold error. Independently multiplex each SENSE− for true terminal-voltage measurement. Sharing the FORCE− conductor is possible; merging the Kelvin measurements is the problem.

### 2. The return-switch specification does not support the design

Plan location: [TS5A23159 compliance calculation](/Users/remybozung/PerovSat/PvTracer/PvTracerPlan.md:143).

TS5A23159 is limited to ±200 mA on-state; ±400 mA is a peak rating with pulse restrictions. The 350 mA tandem channel is outside its continuous rating, including during continuous hold. Its 3 V supply table specifies 1.2 Ω typical on resistance at the stated test point and up to 2 Ω peak resistance over signal and temperature conditions, not a guaranteed 0.35 Ω. [TI datasheet, sections 6.1 and 6.6](https://www.ti.com/lit/ds/symlink/ts5a23159.pdf).

Ignoring harness drops, the −50 mV requirement at 350 mA with a 250 mV pedestal allows at most `(0.250 − 0.050)/0.350 = 0.571 Ω` total series resistance, including shunt, conducting MOSFET, return selector, and connections. True zero alone allows 0.714 Ω. The proposed part cannot guarantee either requirement. Use current-rated switches/discrete FETs with worst-case resistance at the actual gate drive and temperature.

### 3. Decoder polarity reverses the intended return selection

Plan location: [return wiring and active-low decoder](/Users/remybozung/PerovSat/PvTracer/PvTracerPlan.md:144).

The SN74LVC138A selects one LOW output and forces all outputs HIGH when disabled. With the documented TS5A23159 wiring, LOW connects COM to NC/FORCE−, while HIGH connects COM to NO/GND. Thus idle puts all eight sources on GND, and selection puts the selected channel on FORCE− while the other seven remain on GND. This is the opposite of the intended behavior. [Decoder description](https://www.ti.com/lit/ds/symlink/sn74lvc138a.pdf), [switch function table, section 8.4](https://www.ti.com/lit/ds/symlink/ts5a23159.pdf).

Correct polarity/throw assignment in the replacement circuit and verify a complete truth table including reset, disabled decoder, and unpowered states. The all-GND error also turns hold photocurrent into pedestal supply demand.

### 4. The pedestal consumes high bus power during a sweep

Plan location: [NPN booster](/Users/remybozung/PerovSat/PvTracer/PvTracerPlan.md:137).

With the selected sink returning to GND, the pedestal must source approximately the selected cell current into its negative terminal. At 350 mA, the proposed linear circuit draws approximately **1.155 W from 3.3 V**, excluding base current and the rest of the board. The 250 mV output power is only 87.5 mW; most bus power is lost in the feed resistor and pass transistor.

Hand calculation, approximating collector current as emitter current:

- 4.7 Ω resistor: `I²R = 0.576 W`, with a 1.645 V drop.
- NPN: `(3.3 − 1.645 − 0.250) × 0.350 ≈ 0.492 W`.
- Pedestal output: `0.250 × 0.350 = 0.0875 W`.

A generic 0805 power rating cannot be assumed sufficient. Check a chosen resistor's pulse curve, repetition rate, and derating, plus NPN base drive and safe operation. Average power depends on sweep frequency and measured current throughout each sweep. Separate the low-current analog rail from the high-current compliance supply so protection can detect small analog faults.

The no-bus-photocurrent argument in **correctly implemented hold mode** is sound. It does not remove the approximately 1.50 W of solar power dissipated in the loads, shunts, switches, and wiring. The spacecraft thermal model needs both solar dissipation and active bus losses.

### 5. Measurement selection must not automatically change the power circuit

Plan location: [shared mux address and return decoder](/Users/remybozung/PerovSat/PvTracer/PvTracerPlan.md:166).

Selecting a channel for measurement currently also changes its source return. You cannot simply inspect all eight cells at their normal hold operating points; address changes can also switch a previously selected, still-loaded cell without following the stated zero-current sequence. GPIO address skew can select intermediate channels.

Use an independently controlled, hardware-default-disabled sweep enable and a latched channel select. Readout selection should be independent. Require a bounded sweep timeout or other recovery path if the OBC stops while a channel is in active compliance mode.

## Component and implementation corrections

### 6. DAC channel count and readout parts

Plan locations: [DAC](/Users/remybozung/PerovSat/PvTracer/PvTracerPlan.md:59), [ADC/interface](/Users/remybozung/PerovSat/PvTracer/PvTracerPlan.md:173).

AD5686R is a **quad** DAC. AD5676R is an actual octal candidate; check footprint, grade-specific errors, reset state, command framing, and reference loading. [AD5686R](https://www.analog.com/en/products/ad5686r.html), [AD5676R](https://www.analog.com/en/products/ad5676r.html).

ADS8353 requires **4.5–5.5 V AVDD**. Its normal-operation power is approximately 45 mW at the specified high throughput. It cannot be powered as drawn from a 3.3 V-only rail. Its named 32-CLK single-SDO mode requires **48 SCLK edges per complete frame**, including conversion overhead; sampling is associated with CS falling, not rising. `0x8400` selects the intended single-SDO/external-reference configuration, but does not create a 32-clock complete read. [TI product specifications](https://www.ti.com/product/ADS8353), [datasheet, sections 8.5 and Figure 92](https://www.ti.com/lit/ds/symlink/ads8353.pdf).

A pair of lower-power SARs with a shared conversion trigger is worth evaluating. For example, ADS8866 supports a 2.7–3.6 V analog supply, daisy chaining, and specifies 0.7 mW at 100 kSPS. Work through its common-trigger/daisy-chain timing and reference driver before selecting it; it is not a pin-compatible substitution. Alternatively, sequential V/I acquisition may suffice on settled plateaus if measured skew error is acceptable. [ADS8866 specifications](https://www.ti.com/product/ADS8866).

I could not identify an official TI `TMUX1116` 16:1 part. Confirm the intended orderable number before drawing its symbol. An actual 16:1 candidate is ADG706; TMUX1108 is an 8:1 part and would need additional selection for calibration inputs. Neither is automatically a drop-in replacement. [ADG706](https://www.analog.com/en/products/adg706.html), [TMUX1108](https://www.ti.com/product/TMUX1108).

### 7. The claimed 14 mW idle figure needs rebuilding

Plan location: [idle power target](/Users/remybozung/PerovSat/PvTracer/PvTracerPlan.md:216).

An illustrative corrected subtotal is already about **19.6 mW**, before ADC, digital activity, some reference-divider loads, and margins:

- 18 op-amp channels at the plan's 165 µA assumption: 2.970 mA.
- Eight INA190s at 50 µA typical: 0.400 mA.
- AD5676R with reference enabled: 1.800 mA typical.
- TPS25947: 0.426 mA typical.
- 1 kΩ pedestal bleed at 250 mV: 0.250 mA.
- 25 kΩ pedestal divider across 2.5 V: 0.100 mA.

Total: 5.946 mA at 3.3 V. This is an engineering subtotal, not a validated board prediction. Lower-Iq protection, disabling current-sense amplifiers between measurements, and reducing continuously powered buffers could help. Keep hold, active acquisition, wakeup, and compliance energy as separate operating modes. [OPA4310](https://www.ti.com/product/OPA4310), [INA190](https://www.ti.com/product/INA190), [AD5676R supply-current table](https://www.analog.com/media/en/technical-documentation/data-sheets/AD5672R_5676R.pdf), [TPS25947](https://www.ti.com/product/TPS25947).

### 8. MOSFET package, pad net, and heat flow need correction

Plan locations: [MOSFET selection](/Users/remybozung/PerovSat/PvTracer/PvTracerPlan.md:127), [thermal layout rule](/Users/remybozung/PerovSat/PvTracer/PvTracerPlan.md:240).

DMN2024UFDF is **U-DFN2020-6**, not DFN3333-8. Its maximum on resistance is 26 mΩ at 2.5 V gate drive; the plan's generic 12 mΩ value is unsuitable for guaranteed compliance calculations. The datasheet gives 16 °C/W junction-to-case and board-dependent 75/130 °C/W junction-to-ambient figures. [Manufacturer datasheet](https://www.diodes.com/datasheet/download/DMN2024UFDF.pdf).

Do not implement the blanket instruction to stitch every exposed MOSFET pad to GND. The copper must follow the chosen package's electrical pad net; grounding a drain-connected pad would short that channel. Verify the actual pinout and footprint of either proposed device.

A small junction-to-case temperature rise is not junction-to-spacecraft-rail rise. The PCB, mounting contacts, and rail connection still carry all the heat. Select the device for continuous linear-mode safe operation and actual thermal boundaries, not just low switching resistance. The <6 °C rise claim is not established.

### 9. Latchup clearing is not established by the chosen eFuse

Plan location: [current-limit sizing](/Users/remybozung/PerovSat/PvTracer/PvTracerPlan.md:180).

TPS25947 has a **0.5 A minimum specified current-limit setting**, so the stated 150/450 mA configurations are outside its specified range. A high shared limit also cannot automatically identify a persistent fault drawing tens of milliamps in an otherwise few-milliamp analog circuit. [TI specifications](https://www.ti.com/product/TPS25947).

Separate compliance current from analog current monitoring/protection. Define detection threshold, fault indication, discharge, reset timing, and startup retry behavior. A load switch/eFuse is a mitigation; it does not itself demonstrate radiation tolerance. Audit every illuminated-cell and digital-pin path during shutdown, including current-sense inputs/REF, muxes, and pass-device junctions. Ordinary SPICE macromodels often omit the relevant off-state paths.

## Measurement claims that need refinement

### 10. Constant voltage holding is not autonomous maximum-power tracking

The DAC retains a **voltage setpoint**. It does not find a new MPP as temperature, illumination, degradation, and cell history change. Label the function accurately and update it periodically from stabilized power measurements. The OBC can sleep between updates; a second MCU is not inherently required.

A sink also cannot impose an arbitrary positive voltage above the cell's available Voc, or keep positive bias in darkness. Near Voc it has little upward-control authority. If forward-bias/dark characterization is required, add a source capability explicitly. A bidirectional current amplifier alone does not give the load that capability.

### 11. Rapid electrical settling does not prove a meaningful perovskite MPP

The 150 µs electrical settling target and rapid forward/reverse scans may be useful, but they do not establish stabilized photovoltaic power. Scan direction, rate, prebias, and ionic response can change the apparent IV curve. Keep fast diagnostic scans distinct from stabilized power/MPPT measurements; validate several dwell times on actual coupons and log temperature and illumination/context. Avoid attributing every Isc change to degradation without those controls. [ISOS consensus](https://www.nature.com/articles/s41560-019-0529-5), [primary measurement-protocol study](https://arxiv.org/abs/1803.00285).

### 12. Calibration channels do not calibrate the entire instrument

The pedestal channel helps subtract a common voltage offset. It does not remove each INA's offset/gain, shunt tolerance/drift, DAC errors, or each voltage buffer's offset. A midpoint derived from the same reference as the ADC cannot independently identify absolute reference drift. Measuring pedestal drift also does not correct a held voltage unless the DAC command is updated.

INA190A4 is a valid gain-200, REF-capable part. At a 10 mV full-scale shunt signal, its ±15 µV maximum input offset corresponds to 0.15% FS; ±0.3% gain error plus 0.1% shunt tolerance already gives 0.55% worst-case before temperature and ADC errors. Budget worst-case errors or justify statistical distributions; a Monte Carlo 3σ criterion is not equivalent to an unconditional ±0.5% guarantee. [INA190 electrical characteristics](https://www.ti.com/lit/ds/symlink/ina190.pdf).

Each OPA4310 has up to 1.3 mV input offset at 25 °C. Two relevant amplifiers can already exceed the ±1.5 mV hold budget before DAC and other errors; optional 2:1 scaling amplifies the cell-referred error. Using the same offset voltage buffer for both feedback and readout can hide its error from software. Provide traceable per-channel calibration or select an accuracy budget/parts that work. [OPA4310 specifications](https://www.ti.com/product/OPA4310).

### 13. Compensation and timing are hypotheses to test

The stated sense-to-gate transfer `1 + 1/(sRC)` describes one idealized part of the loop; it does not establish stability of the MOSFET, PV cell, harness, buffers, or shared pedestal. Include cell dynamic resistance, gate/Miller capacitance, source resistance, operating point, transistor saturation, and low-light recovery. Test near Isc, MPP, and Voc at current/temperature/capacitance extremes. Give the NPN pedestal and SAR reference driver their own stability checks. A capacitor attached to a directly wired feedback node is not by itself a demonstrated compensation design.

For the present ADC and serial schedule at 4 MHz, 24 DAC bits + 48 ADC clocks + 150 µs dwell gives at least **168 µs per point**. Two hundred points **in each direction** across eight cells require **537.6 ms**, before calibration, mode changes, and software overhead. Two hundred points total per cell require 268.8 ms. Resolve that ambiguity in REQ-DYN-03. These are hand timing bounds, not emulator results.

At 10 µF cell capacitance, raising voltage by 15 mV in 150 µs needs 1 mA net charging current. The sink cannot supply that charging current in dim light; use a settling/validity rule rather than assuming identical timing everywhere.

## Prototype and verification priorities

1. **Prove true Isc.** Use a calibrated solar simulator/representative cells and a reference SMU to compare the entire IV curve, especially the independently measured Kelvin terminal zero crossing. Exercise maximum current, worst-case harness resistance, cold/hot conditions, and low illumination. Define the allowed residual voltage and resulting Isc uncertainty.
2. **Prove quiet continuous hold.** Keep one real perovskite cell at its commanded voltage while the tandem channel sweeps. Observe each cell's own differential Kelvin voltage, shared rails, and current. Repeat for mode handoff, interrupted firmware, and reset.
3. **Measure power by mode.** Measure hold current, acquisition power, active compliance current, and integrated energy per eight-channel sweep. Include all references, protection, dividers, and interface buffers. Use the intended mission sweep cadence for average power.
4. **Prove measurement usefulness.** Compare fast scans with longer dwell/stabilized power and characterize scan-history effects on the actual perovskite cells. Record cell temperatures, illumination/attitude context, prebias, direction, and timing alongside IV data.
5. **Then validate thermal and failure behavior.** Verify linear-device temperatures and heat flow under realistic mounting/vacuum boundaries; audit power-off paths and simulate/test open or shorted force/sense leads, wrong addresses, reset, and missing supply. Radiation/outgassing claims require the applicable parts/material and mission evidence, beyond a normal SPICE/BOM check.

Also resolve the interface description: ten listed pins are ten **signals**; bus power and ground need additional contacts unless supplied separately. Add defined hardware pull states for chip selects, decoder enable, and MOSFET gates; firmware idle values do not cover reset or unpowered operation.

## Decision

There is no reason to abandon the low-power analog-hold idea. **A corrected eight-load design and the hybrid shared-sweep design are both credible candidates.** Keep true Isc, fix the Kelvin architecture, and compare them using measured bus energy, cell-voltage disturbance, component count, and calibration effort. The current plan's exact component set and numerical performance claims should not be carried into a PCB unchanged.
