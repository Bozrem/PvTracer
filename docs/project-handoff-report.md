# PvTracer project handoff

**Snapshot: 24 November 2026.** This report describes the working tree, including uncommitted design studies, at the time of writing. It is a handoff, not a new specification or verification record. The [specification](specification.md) defines requirements; [current iteration](current-iteration.md) and the linked studies describe current evidence. **Required**, **assumed**, **simulated**, and **unknown** below are different statuses. No result here establishes flight qualification or hardware compliance.

The active project is currently **SPICE characterization**, not a completed eight-channel instrument. A two-channel engineering prototype and bench-controller sources exist in Git checkpoint `edd152e`, but are not in the active tree and do not automatically match today's circuit. No fabricated, measured board or flight-ready firmware is established by the current records. The principal blockers are shared-return crosstalk, unknown channel stability at valid operating points, uncertain hot/low-current accuracy, incomplete current calibration, and missing mission/cell data.

## 1. Cell and mission electrical envelope

### Cell data

The only current coupon-specific figures in [cell-ranges.json](../cell-ranges.json) are user-stated **maximum voltage and maximum current**, not measured paired `Voc`/`Isc` values at a specified temperature and irradiance. The 4/2/2 count is a carried-forward mission assumption. Treating these maxima as `Voc` and `Isc` is a simulation convenience, not characterization of the cells.

| Cell | Assumed count | Stated max voltage | Stated max current | Electronics test range | Active area; measured Voc, Isc, Vmp, Imp, Pmp; temperature coefficients |
| --- | ---: | ---: | ---: | --- | --- |
| Perovskite | 4 | 1.20 V | 3.0 mA | 0–1.50 V; 0–3.5 mA | Unknown |
| Silicon | 2 | 1.90 V | 8.5 mA | 0–2.20 V; 0–10 mA | Unknown |
| Tandem | 2 | 5.20 V | 17 mA | 0–6.00 V; 0–20 mA | Unknown |

The voltage/current maxima are separate bounding values, not a realizable maximum-power point. The stated currents are used as full-light source currents in many simulations. The provisional **board** accuracy temperature is −15 to +65 °C, with safe startup/recovery at −40 and +85 °C; these are engineering screening limits, **not** an orbital or coupon temperature prediction. The actual cell temperature range and coefficients for each IV quantity are unknown. [ENV-01–05](specification.md#2-scope-and-operating-envelope)

**Perovskite dynamics:** No measured coupon capacitance, hysteresis curves, scan-rate dependence, ionic relaxation time, or validated forward/reverse protocol is available. The circuit screening calls for 1 nF, 10 nF, 100 nF, 1 µF and 10 µF terminal capacitance; a capacitor does not model slow ionic/hysteretic dynamics. The baseline requirement is a **descending fast dynamic IV curve**, with an initial planning hold of at least 2 s at an attainable hold target. Record actual prior voltage, duration, scan direction and timing, reset/open-circuit history, temperature and illumination where available. Measure both directions and scan-rate dependence on real coupons before defining a scientifically comparable protocol; neither 2 s nor the 1.2–1.5 ms sampling delay establishes ionic equilibrium. [ACQ-07](specification.md#6-dynamics-and-acquisition-protocol)

**Harness:** Four conductors per cell, FORCE+/− and SENSE+/−, with each sense wire joining its force terminal at the remote cell. No actual length, wire gauge, trace, contact, or harness resistance has been measured. ENV-04 uses **0.60 Ω total force loop nominal**, 0–1.2 Ω total including contacts for qualification, and 0–2 Ω per sense lead independently; it also calls for 50 nH–2 µH per force lead and 10–500 pF parasitics. These are test bounds, not estimates of the as-built harness.

**Operation:** One channel sweeps at a time while the other seven hold independently. The baseline calls for 60 descending points in ≤100 ms, nominal 1.667 ms per point, four simultaneous voltage/current pairs at 1.2, 1.3, 1.4 and 1.5 ms after each DAC update, averaged. In the fast-operation envelope, allow ≤10 ms each for entry and return, and ≤2 s for an eight-cell campaign including calibration checks; initial conditioning and endpoint discovery are excluded. **Campaign repetition cadence is unspecified.**

Between sweeps, the *requirement* is active MPPT, not a fixed setpoint: adaptive P&O with irradiance detection or incremental conductance with deadband; perovskite 5 mV and tandem 20 mV steps, nominal 1 s per-cell update, switching to 100 ms when relative current change reaches 5%, reverting after five stable samples. Sample 5 ms after a hold step. Silicon step size and dark/near-zero-current behavior need definition. Actual tracking and its impact on power/crosstalk are not demonstrated. [ACQ-01–08](specification.md#6-dynamics-and-acquisition-protocol)

## 2. Circuit architecture and component selection

### Signal chain and compliance

```mermaid
flowchart TD
    CELL["Cell, remote Kelvin terminals"] --> FORCE["Force: shunt and linear MOSFET sink"]
    CELL --> SENSE["Sense: differential voltage amplifier"]
    FORCE --> IA["INA190 current amplifier"]
    SENSE --> MUX["Shared voltage/current muxes"]
    IA --> MUX
    MUX --> ADC["Buffers and two simultaneous ADCs"]
    ADC --> CTRL["Controller: implementation open"]
    CTRL --> DAC["Octal DAC: per-channel setpoints"]
    DAC --> SERVO["Voltage servo and MOSFET gate"]
    SENSE --> SERVO
    SERVO --> FORCE
    CTRL --> BUS["Spacecraft interface: open"]
```

The diagram shows the intended readout and control path, not a complete approved schematic. Each channel has its own force path, shunt, voltage servo, MOSFET, return switch and DAC output. Voltage and current readouts share muxes, input buffers and two ADCs. A single octal DAC supplies the eight independent setpoints; eight cell inputs fill each 8:1 mux, so the eight-channel arrangement for reference/calibration inputs still needs a design. Feedback and force paths are **not** switched through the readout mux.

The load is a **linear MOSFET sink**, not a switching MPPT converter. A shared linear OPA2310/NPN booster raises the cell's negative force connection to nominal **VCOMP = +250 mV** relative to ground. In hold, the MOSFET source returns to VCOMP and cell current mostly circulates locally; in sweep, the selected source switches to ground while cell negative remains on VCOMP. This provides approximately 250 mV of headroom for the switch, shunt, source degeneration, harness and MOSFET near `Vcell = 0`. It is a **positive floating return**, not a negative-rail generator. VBIAS is a separate nominal 250 mV measurement offset. The sink cannot actively charge a cell upward to an arbitrary voltage; available photocurrent and cell dynamics govern recovery near Voc. [ARCH-01–04](specification.md#3-required-architecture-and-component-baseline), [circuit API](../simulation/CIRCUIT_API.md)

Grounding is intended to keep the sweep return away from sensitive references, with continuous analog reference planes, independent Kelvin returns, separate VBIAS/VCOMP and controlled shared return impedance. Those measures are **design intent**, not demonstrated isolation: the two-channel coupled model predicts disturbances well beyond the 5 mV peak / 1 mV after 1 ms requirements. The shared booster, supply, reference and readout create common failure and coupling paths. See §6.

**Actual simulated channel values** (the older specification's silicon ratio and generic compensation are starting requirements, not the current simulated stuffing):

| Build | Differential gain `R2/R1` | Shunt | Servo input / compensation per branch |
| --- | ---: | ---: | --- |
| Perovskite | 698 kΩ / 499 kΩ | 3.01 Ω | 100 kΩ / 47 nF / 9.1 kΩ |
| Silicon, provisional | 174 kΩ / 499 kΩ | 1.07 Ω | 20 kΩ / 100 nF / 1 kΩ |
| Tandem | 174 kΩ / 499 kΩ | 0.511 Ω | 20 kΩ / 100 nF / 1 kΩ |

Silicon uses tandem voltage scaling for now; its 475/499 candidate did not complete the prior sweep comparisons. A 1.05 Ω silicon shunt is being studied for ADC headroom and is **not adopted**. [Current iteration](current-iteration.md), [silicon shunt study](silicon-shunt-study.md)

### Parts and maturity

The order codes below come from the **historical two-channel checkpoint BOM**, not a released flight BOM. Temperature ranges are the manufacturers' listed operating ambient ranges, except where explicitly identified as junction limits; verify package, pinout, grade, electrical conditions, procurement and radiation suitability before selection. See the historical BOM with `git show edd152e:hardware/BOM_PvTracer_RevA.csv` and the [model register](../simulation/models/README.md).

| Function | Historical candidate / package | Temperature | Status |
| --- | --- | --- | --- |
| Controller / MCU | Unselected | Unknown | No active flight-controller selection; OBC/host partition open |
| ADC, 2× | [ADS8866IDGS](https://www.ti.com/product/ADS8866/part-details/ADS8866IDGS), 10-pin VSSOP | −40 to +85 °C | 16-bit SAR, two shared paths; design candidate |
| DAC / main 2.5 V reference | [AD5676RBRUZ](https://www.analog.com/en/products/ad5676r.html), TSSOP-20 | −40 to +125 °C | Octal DAC, internal reference, midscale reset in TSSOP; candidate |
| Voltage-sense / servo | [OPA2333AIDR](https://www.ti.com/product/OPA2333/part-details/OPA2333AIDR), SOIC-8 dual | −40 to +125 °C | One dual amplifier per channel; candidate |
| Current sense | [INA190A4IDDFR](https://www.ti.com/product/INA190/part-details/INA190A4IDDFR), SOT-23-8 | −40 to +125 °C | Gain 200; 3.3 V model accuracy and cutoff behavior open |
| Shared buffers / booster amplifier | [OPA2310IDR](https://www.ti.com/product/OPA2310/part-details/OPA2310IDR), SOIC-8 dual | −40 to +125 °C | Candidate; simulation model omits temperature effects |
| Readout mux, 2× | [TMUX1108PWR](https://www.ti.com/product/TMUX1108/part-details/TMUX1108PWR), TSSOP-16 | −40 to +125 °C | 8:1; extra reference inputs unresolved |
| Hold/sweep switch | [TS5A3159DBVR](https://www.ti.com/product/TS5A3159), SOT-23-6 | −40 to +85 °C | Starting part; active circuit uses simplified behavioral switches |
| Load FET | [DMN2024UFDF-7](https://www.diodes.com/datasheet/download/DMN2024UFDF.pdf), U-DFN2020-6 | −55 to +150 °C junction | Model and checkpoint BOM candidate only; linear SOA, exact part and footprint not frozen |
| Booster pass transistor | [MMBT3904LT1G](https://www.onsemi.com/pdf/datasheet/mmbt3904lt1-d.pdf), SOT-23 | −55 to +150 °C junction | Candidate; mounted thermal path and SOA open |
| Negative supply | None | — | Topology uses positive VCOMP instead |
| Load switch/eFuse, independent supervisor, temperature sensors | Unselected | Unknown | Required interfaces/protection remain design work |

The historical BOM also lists perovskite `RG2012P-3R01-B-T5` and tandem `WSLP0805R5110FEB` shunts. The latter's BOM description says 1% although the specification requires ≤0.1%; a four-pad PCB footprint does not make a two-terminal device a true four-terminal shunt. Both need an actual tolerance, terminal-resistance and footprint audit. Exact silicon shunt is open. [PCB-02](specification.md#11-pcb-and-assembly-requirements)

## 3. Power, thermal and spacecraft constraints

### Payload input power

Only a provisional 3.3 V payload input is defined: **3.135–3.465 V at the connector**. VCOMP, VBIAS and the 2.560 V ADC reference are internally derived nodes, not confirmed additional EPS rails. No flight EPS interface has been agreed. [Power budget](power-budget.md)

The following eight-channel **subtotals**, at 3.3 V, combine isolated ngspice 47 analog measurements with typical datasheet allocations, using 4/2/2 channels, 27 °C and Norton cells. They are not a complete measured board budget. In particular, they omit controller/OBC power, GPIO/control and interlock, load-switch and isolation current, real reference/digital activity and some transients. PWR-01 includes onboard control/isolation but excludes the separately powered OBC.

| Contribution | Hold subtotal (mW) | During a single sweep |
| --- | ---: | --- |
| VCOMP booster and 100 Ω bleed, no external load | 8.803 | Add approximately 3.3 mW per mA of selected average return current |
| Eight channel analog amplifiers | 2.584 | Nearly unchanged in isolated models |
| AD5676R including reference | 5.940 | Typical idle allocation; loaded/active power open |
| Five shared OPA2310 sections beyond booster | 2.723 | Dynamic loading open |
| 3.3 V discharge resistor | 4.950 | Approximately unchanged |
| Reference resistor loading | 0.587 | Approximately unchanged |
| Pair of ADCs | Not included as a separate idle term | +0.042 mW estimated analog/reference demand averaged over acquisition; digital activity open |
| Control, interlock, load switch, isolation and GPIO | Not allocated | Not allocated; sweep-enable pull ~0.109 mW |
| **Total: hold / sweep** | **25.59** | **31.68 perovskite; 42.57 silicon; 59.47 tandem** |

At 3.465 V the same hold and perovskite/silicon/tandem acquisition subtotals are **27.13 / 33.53 / 44.97 / 62.71 mW**; estimated tandem acquisition peak input current is **25.09 mA**. A sustained 17 mA tandem return instead gives ~86.2 mW at 3.465 V, before omitted loads; 20 mA gives ~96.6 mW. Actual MPPT activity and the entry/exit energy have not been fully accounted for. Requirements are **<50 mW hold** and **<100 mW averaged over a complete single-channel sweep**, with a ≤30 mW eight-channel hold design target. Neither is closed by these subtotals. A 270 Ω booster bleed saves 5.20 mW nominal idle in standalone simulation but is only a candidate; coupled behavior remains unacceptable. [PWR-01](specification.md#7-power-thermal-behavior-and-operating-states), [bleed study](booster-bleed-study.md)

### Thermal and mechanics

**Actual worst-case cell heat is unknown.** It requires coupon area, optical absorption, irradiance/albedo geometry, actual IV curves, temperatures and thermal coupling. Cell heat is absorbed optical and other heat **minus exported electrical power**, not simply `V × I`. As a loose bounding calculation for electrical output, applying each independent stated voltage and current maximum simultaneously to all assumed cells gives `4 × 1.2 × 3 mA + 2 × 1.9 × 8.5 mA + 2 × 5.2 × 17 mA = 223.5 mW`. This is a rectangular electrical bound, **not** actual Pmp, cell heat, or a validated albedo/cold BOL case.

For board dissipation, the nominal 1 µF Norton tandem sweep at 27 °C and 3.3 V gives **25.365 mW peak in the load FET** at 58.336 ms; a separate 6 V/20 mA artificial-source rectangular stress point gives about **123.29 mW** at 34.4–38 ms. The 0 V/20 mA point gives ~3.36 mW in that model. These include booster contribution and are not coupon thermal predictions. At 3.465 V and modeled +85 °C, booster Q1 is estimated at 62.35 mW at 17 mA, 71.91 mW at 20 mA and 87.84 mW at the end of a 25 mA load interval; the example package/board calculation leaves little margin. Linear SOA and physical cooling remain open. [Power and thermal analysis](power-budget.md#load-and-booster-dissipation)

The requirement is a **four-layer** board with continuous reference planes; copper weight, flight outline, keepouts, mounting, chassis interface, standoff conductance and face temperatures are unknown. The historical `edd152e` PCB file contains a 100 × 100 mm rectangular outline and four copper layers, but it is an unreleased engineering artifact; its archived README says no completed PCB layout. Neither that outline nor any PC/104 interface is an approved spacecraft constraint. A heat path through copper, mounts, harness and radiation must be established from the actual mechanical design and vacuum environment. No hot/cold Earth-aligned or rotating-face analysis exists. [Thermal plan](thermal-radiation-plan.md)

### Spacecraft interface

The only recorded nominal power input is the provisional 3.3 V above. The checkpoint has a 20-position host I/O header and uses SPI-style converter/control signals for bench work; this does **not** establish a spacecraft comms bus, flight connector or pinout. I²C, SPI, CAN or UART to the spacecraft, upstream current limit and reset authority are undecided. Requirements call for OBC-controlled load switching, isolation of externally driven digital inputs when unpowered, a rail discharge below 0.1 V in 250 ms, independent sweep timeout/inhibit and one-sweep ownership. Galvanic isolation and bus surge/EMC limits are not defined. Component selections and verification for the protection are open. [SAFE-01–05](specification.md#8-shutdown-and-fault-requirements)

## 4. Measurement accuracy and calibration

### Targets and resolution

All limits apply to calibrated readings across the qualified conditions, and remain **unverified**:

| Quantity | Requirement |
| --- | --- |
| Cell voltage | ±(0.2% of actual reading + 1 mV) |
| Total cell current | ±(0.25% of actual reading + 0.2% of channel electronics current full scale) |
| Voltage command when attainable | ±(0.2% of command + 5 mV) |
| Short-circuit endpoint | 0 V command; actual 0 to +3 mV at stated maximum current; within ±5 mV at electronics full-scale current |
| Repeated-point noise | σ ≤0.25 mV voltage and ≤0.05% current full scale, with specified averaging |
| Pre-fabrication margin | Predicted bounded error plus 3σ noise ≤75% of applicable ACC-01–04 limit |

At zero current, ACC-02's absolute terms are **7 µA perovskite, 20 µA silicon and 40 µA tandem**. These set a meaningful floor for degraded-current measurements: for example 0.2% FS alone is 20% of a 35 µA perovskite signal. Near zero voltage, ACC-01 allows ±1 mV, while the 0–3 mV endpoint is an independent **true terminal voltage** requirement.

The 16-bit ADC at nominal 2.560 V has 39.06 µV/LSB at its input. Nominal cell-referred voltage LSB is ~0.028 mV perovskite and ~0.112 mV for the current silicon/tandem scaling; nominal shunt-current LSB is ~0.065, 0.183 and 0.382 µA respectively, before noise, INL, offsets, bypass and other errors. These are code steps, **not ENOB or accuracy**. No measured system ENOB or complete ADC INL/noise budget exists. ADC reference, DAC, actual mux/driver settling and conversions are not in the active channel analog decode. [Acquisition review](acquisition-review.md)

### Existing error analysis

- At 499 kΩ input resistance, adverse changes of +1 nA and −1 nA at the two sense inputs shift cell-referred voltage by **0.998 mV**, almost the entire zero-voltage limit. Sense input leakage, board contamination and thermal change are major open items.
- Across a 40 °C excursion, independent 25 ppm/°C sense resistors can produce a 2,000 ppm ratio change, equivalent to **3.0 / 4.4 / 12.0 mV** at perovskite/silicon/tandem electronics full-scale voltage. A 5 ppm/°C tracked-ratio sensitivity gives 0.30 / 0.44 / 1.20 mV. These are individual scenarios, not a closed budget.
- Reference drift can be common to both command and measurement, making a shifted physical voltage look correct in ADC codes. The B-grade reference's 5 ppm/°C maximum is a temperature-range box specification; the thermal study uses a conservative **825 ppm** calibration-to-corner excursion. Separate ADC-reference drift, divider tracking, ADC INL/quantization and mux leakage remain to be bounded.
- Using 25 ppm/°C shunts and INA190 7 ppm/°C gain drift yields up to **1,000 + 280 ppm** of proportional change over 40 °C. Its 80 nV/°C input-offset drift gives **1.06 / 2.99 / 6.26 µA** over 40 °C for P/Si/T; a 1 µV shunt parasitic adds 0.33 / 0.93 / 1.96 µA. Full-scale modeled shunt dissipation is only 0.037 / 0.107 / 0.204 mW, but actual temperature rise and resistance change depend on the selected part, copper and neighbors.
- An illustrative adverse thermal subtotal with independently drifting resistors is **1.447 / 2.701 / 2.701 mV** at zero and **5.734 / 8.976 / 19.942 mV** at full-scale voltage, P/Si/T. It includes selected typical terms and injected leakage; it omits important contributors and is not a worst-case complete budget. The zero-voltage 75% allowance is 0.75 mV. [Thermal accuracy](thermal-measurement-accuracy.md)
- The present silicon 1.07 Ω shunt gives nominal 2.390 V at 10 mA; an illustrative adverse initial-tolerance combination gives **2.40310 V**, above the 2.400 V design ceiling. The 1.05 Ω candidate gives 2.36294 V for the same assumed errors, with ~1.9% coarser current LSB; it is not yet qualified. [Acquisition review](acquisition-review.md)

**Calibration/self-test:** The requirement is separate per-channel voltage, current and command transfer calibration against external traceable Kelvin references at 25 ±2 °C, then retain those coefficients over temperature and supply; ground, VBIAS, half-reference and VCOMP are intended health-monitor inputs. Measure total terminal current, including current bypassing the shunt through the positive sense network. The forced-range current calibration is **not yet available** for any of the three builds because zero-reference simulations failed or were solver-sensitive. An independent onboard absolute reference/current source, dark-current procedure, temperature/TID drift calibration and functional flight self-test have **not** been selected or demonstrated. DAC-derived reference readings cannot independently verify a common reference drift. [CAL-01–04](specification.md#4-definitions-and-calibration), [calibration diagnosis](forced-calibration-diagnosis.md)

## 5. Radiation and fault tolerance

**Environment:** Orbit, duration, shielding material/thickness by direction, estimated total ionizing dose, particle fluence and LET spectrum are unknown. The plan proposes SPENVIS/SHIELDOSE-2 dose-versus-depth once mission inputs exist; no actual mission dose is reported. The radiation review found no applicable public TID/SEE results for the selected baseline AD5676R, ADS8866, TMUX1108 or TS5A3159 families in the records searched; absence of a found report is not evidence of immunity. Exact lots/packages and validation remain open. [Radiation plan](thermal-radiation-plan.md#3-radiation-work-before-fabrication), [parts review](radiation-parts.md)

**Alternatives with published vendor test results, not selected parts:** TI's ADC168M102R-SEP passed 30 krad(Si) parametric tests under reported conditions; TMUX582F-SEP has reported 30 krad(Si) tests and no SEL at the stated heavy-ion test conditions. They have interface, power and/or supply-rail incompatibilities that need analysis. No mission-level lifetime or latchup rate follows from these data. [Parts review and primary test reports](radiation-parts.md#published-results-relevant-to-design-options)

**Fault containment:** A ≤250 ms independent sweep timeout/inhibit, controlled power removal and reset-to-safe sequence are requirements, **not verified implemented hardware**. No selected SEL current limiter/eFuse, external hardware watchdog, radiation-qualified MCU, scrubbing or CRC design is in the active tree. Calibration coefficient integrity is required; memory scrubbing/CRC and reboot recovery details are undecided. The historical bench software's watchdog is software and does not by itself prove independent protection from a hung MCU.

If the MCU hangs during a sweep, the specification requires independent timeout, load inhibit, restoration of the hold setpoint/return and safe reinitialization. Without the unimplemented independent protection the load could remain on, and a FET/booster could see sustained dissipation; full-scale continuous SOA is explicitly required, not established. A shorted or open cell, open sense/force lead, stuck switch, or two simultaneous sweep returns is a required fault-injection case. Their actual containment, impact on the other seven channels and impact on EPS are **unknown**; shared VCOMP and supply mean independence cannot be assumed. Powered default hold, load gate off with invalid power, external input isolation and no partial powering are required safe states, not proven behavior. [STATE-01–03 and SAFE-01–05](specification.md#8-shutdown-and-fault-requirements)

## 6. Simulation and verification status

**Tools and models:** Active tooling is Python 3.10+ experiment/fixture/metric scripts, **ngspice 47** for the reported studies, and an HTML/JavaScript run viewer. KiCad schematic/PCB files and scripts exist only in historical checkpoint `edd152e`; KiCad is not an active validated schematic-to-SPICE pipeline. No active LTspice workflow, thermal FEA or thermal-vacuum model is documented. Cell sources are mostly a linear Norton source plus a capacitor, with an optional single-diode profile; neither is fitted to the actual cells. Analog channel readout is decoded behaviorally; private ideal VBIAS, command and an ideal VCOMP return are used in isolated channel runs, while coupled runs include the booster and simplified supply/ground impedance. ADC/DAC/mux and detailed return-switch dynamics are not present in these channel results.

OPA2333/OPA2310 and INA190 models come from vendor PSpice archives; onsemi/Fairchild transistor models are vendor models; the DMN2024 model's exact origin is unverified. The INA190 model omits temperature effects and cautions about <5 V supply; OPA2310 model is temperature-invariant. Models do not prove physical linear SOA, self-heating or PCB parasitics. [Simulation README](../simulation/README.md), [model register](../simulation/models/README.md)

**Selected results:** Unless otherwise noted, the current November 13 fast-sweep comparisons use 27 °C, 3.3 V, seed 0, nominal resistive harness, 1 µF Norton cells at stated maximum source current, 60 points with 1.667 ms dwell, and an ideal 250 mV return. The final zero-command sample is the average 1.2–1.5 ms after the update; the minimum includes the subsequent hold. Settling is measured in a separate 20 ms-dwell run and has the finite-window definition in the simulation README.

| Channel | Final sampled terminal voltage / current | Final-step minimum and timing | Long-dwell worst settling at 1 µF |
| --- | --- | --- | --- |
| Perovskite | +0.188 mV / 3.000 mA | +0.101 mV at +4.543 ms | 0.766 ms, point 1, 0.9437 V |
| Silicon | +0.252 mV / 8.500 mA | −3.052 mV at +0.483 ms | 0.893 ms, point 1, 1.4942 V |
| Tandem | +0.312 mV / 17.003 mA | −13.807 mV at +0.431 ms | 1.288 ms, point 1, 4.0895 V |

The sampled endpoints are promising **for these fixtures only**; tandem misses the 1 ms settling requirement in the separate characterization. At 1 nF the perovskite final transient reaches −4.183 mV and worst settling is 1.694 ms; at 100 nF and 10% source current tandem reaches −17.076 mV. At 10 µF the sampled perovskite/silicon endpoints are −3.031/−8.490 mV and tandem was unavailable. These results do not validate real-cell response. [Current baseline](current-iteration.md#november-13-comparison-baseline)

- **DC/linearity and calibration:** The rectangular forced-source `range` sweep is partial; all three 80%-current references completed, but zero-current references and hence current fits did not. A full-range linearity number, calibrated worst-case accuracy, and compliance reserve across corners are not established. [Forced calibration](forced-calibration-diagnosis.md)
- **Servo phase margin:** The current perovskite loop had no usable return ratio; silicon and tandem solved at 0.684 V and 1.447 V for commands 0.950 V and 2.600 V. Those are not the intended conducting bias points. The requirement is ≥60° nominal, ≥45° corners and ≥10 dB gain margin; no defensible channel margin has been established even for the capacitive perovskite model. Decaying ringing in older isolated transients does not prove general stability. [Current baseline](current-iteration.md), [loop interpretation](archive/baseline-interpretation-2026-11-09.md#booster-loop-gain-and-response)
- **Booster, not channel servo:** Standalone 100 Ω bleed at zero external load gives ~110.1 kHz crossover / 86.1° phase margin; a 0→25 mA→0 load step gives −6.252/+6.754 mV VCOMP excursions at 27 °C and 3.3 V. This does not qualify an integrated rail or its noise spectrum. There is no negative rail and no negative-rail noise result. [Bleed study](booster-bleed-study.md)
- **Crosstalk:** With 0.1 Ω shared supply, 0.01 Ω shared ground, 3.3 V, 27 °C and initialized two-channel Norton fixtures, a 17 mA booster load application moved the tandem victim **−147.02 mV at 0.053 ms**, and tandem sweep entry moved the perovskite victim **−12.74 mV at 0.165 ms**. Both exceed 5 mV peak; the complete rows also exceed the 1 mV after 1 ms limit. Private ideal biases and analog readout exclude other coupling mechanisms. A source-referenced compensation candidate reduces the tandem victim peak to −2.21 mV in that load test, but produces a **406 mV selected-tandem sweep-entry drop**; it is not adopted. [Coupling diagnosis](coupling-diagnosis.md), [candidate](coupling-path.md)
- **Numerical/model failures:** Normal-start coupled runs failed; explicit initial conditions plus preconditioning recovered several cases, while the perovskite-aggressor sweep still aborted. All three vendor-INA builds failed at −15 and +65 °C in the thermal sweep; INA model temperature behavior is absent. Low-current zero-calibration readings changed materially with solver settings. These are missing or numerically sensitive results, not physical proof of failure or oscillation. [Thermal accuracy](thermal-measurement-accuracy.md#existing-spice-experiments), [calibration diagnosis](forced-calibration-diagnosis.md)
- **Readout and layout:** An archived simplified mux/ADC acquisition model showed tiny dynamic residual in one idealized timing scenario, but actual charge injection, both ADC reference loads and digital activity remain open. On the recovered PCB, nearest reference capacitor pad centers were 11.76 and 19.07 mm from the two ADC REF pins; layout needs revision and correlated bench tests. [Acquisition review](acquisition-review.md)

## 7. Firmware and repository state

There is **no active firmware directory or flight firmware implementation** in the current tree. Checkpoint `edd152e` contains C bench drivers/sequencer/safety code and a Python bench client/mock; it should be treated as historical prototype code requiring review and re-integration, not as verified production firmware. Its C types define `IDLE → HOLD → PRE_RAMP → SWEEP → POST_RAMP` and `FAULT` states, and a basic raw/calibrated V/I measurement structure. Historical MPPT behavioral prototypes and notes also exist, but are not an active validated flight algorithm. Hardware timing, independent watchdog, actual 8-channel scheduling and recovery remain open.

The **required** point record includes channel/configuration, timestamp, DAC code, raw ADC codes or retrievable engineering data, calibrated V/I and validity/fault flags; campaign metadata includes prior hold and sweep history. No current finalized wire format, packet layout, byte order or spacecraft telemetry protocol is documented. [STATE-03](specification.md#7-power-thermal-behavior-and-operating-states)

```text
PvTracer/
├── README.md, AGENTS.md, cell-ranges.json  # scope, workflow, stated cell maxima
├── docs/
│   ├── specification.md                   # requirements, not proof of compliance
│   ├── current-iteration.md               # active circuits and measured baseline
│   ├── *-study.md, *-diagnosis.md          # candidate studies and open failures
│   ├── power-budget.md, thermal-*.md       # analyses and planned work
│   ├── radiation-parts.md                 # public parts evidence and gaps
│   └── project-handoff-report.md           # this snapshot
├── simulation/
│   ├── circuits/                          # active channel/booster netlists and adapters
│   │   └── candidates/                    # exploratory, not adopted designs
│   ├── characterize/                      # fixtures, experiments, metrics, tests
│   │   └── references/                    # ideal and deliberately defective checks
│   ├── models/, subcircuits/              # registered device/cell models
│   ├── recipes/                           # reproducible comparison recipe
│   └── runs/                              # local ignored evidence, may not exist elsewhere
└── analysis/                              # local simulation-results workbench
```

Earlier schematic, layout, BOM, firmware and historical experiments are available with `git show` or `git ls-tree` at **`edd152e`**; newer circuit baseline history includes `a51ff95`. Historical files are not automatically compatible with the active simulation. Existing studies and working-tree changes may be uncommitted; keep them when updating the project.

**Priority decisions / blockers:**

1. Obtain real coupon IV/temperature/dynamic data, science scan protocol, harness, orbital environment and EPS/mechanical interfaces; distinguish these from screening assumptions.
2. Resolve coupled return-switch and shared-rail disturbances without creating damaging selected-cell transients; characterize both directions, real reference network and all relevant states.
3. Establish valid servo loop operating points and stability margins across cell capacitance/light/return modes; investigate unavailable simulations without silently changing fixture or measurement definitions.
4. Close the retained-calibration, leakage, low-light and thermal error budgets, especially INA190 behavior at 3.3 V and the silicon ADC headroom/shunt trade.
5. Close real input power, continuous FET/booster SOA and vacuum heat paths, including controller/interlock and actual MPPT activity.
6. Select and verify an independent power/inhibit path, fault-detection coverage and an independent absolute reference; establish radiation/environment test disposition.
7. Reconcile schematic, netlist, BOM and physical package/layout; move ADC local capacitors, design calibration mux access, then correlate the two-channel engineering article before eight-channel scaling.
