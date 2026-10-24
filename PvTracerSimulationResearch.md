# PV tracer: affordable simulation before PCB fabrication

Research date: **16 October 2026**. Scope: simulation feasibility and a practical verification workflow for the eight-channel PV tracer. This is not a board redesign. The inputs were `PvTracerPlan.md`, Rev 3, and `PvTracerReview.md`; this folder currently contains no circuit schematic, PCB layout, SPICE deck, or firmware. **No board simulations were run and no board requirements have been demonstrated.** Named components below are examples from the evolving plan, not endorsements of a final BOM.

## Recommendation

**A substantial and useful verification campaign is possible with no paid simulation licenses.** Use KiCad/ngspice for the analog circuit, Python for independent accuracy calculations and automated checks, software models for the converter protocols and sweep state machine, and a thermal model once the mounting and layout are known. Use LTspice or TI's native tools selectively when a vendor model requires them.

The attainable goal is to find circuit, timing, tolerance, sequencing, and layout mistakes before ordering, and to identify the assumptions that still need measurement. Simulation cannot establish that the first PCB will work, predict unknown cell dynamics, or qualify commercial components for space. There is no defensible percentage of all possible failures that this campaign will catch.

The best first investment is **one complete channel with a nonideal PV source and four-wire harness**, followed by a **two-channel case with shared rails and references**. Keep those test benches as regressions throughout development. An entire spacecraft or a detailed eight-channel transistor-level model is unnecessary to begin.

## 1. Tool choices and cost

### Primary stack: KiCad + ngspice + Python

KiCad integrates ngspice and can associate external device models with schematic symbols. External models must be unencrypted, and subcircuit pins must be mapped to the symbol correctly. A KiCad footprint or 3D model is not an electrical simulation model. [KiCad simulation documentation](https://docs.kicad.org/9.0/en/eeschema/eeschema.html#simulation).

Use the schematic editor for interactive circuit work and **standalone ngspice batch runs** for repeatable verification. Its control language supports loops, altered parameters, measurements, and saved output. A small Python runner can generate cases, run ngspice, parse results, apply assertions, and collect the worst cases. Direct subprocess calls are sufficient; a Python/SPICE wrapper is optional. [ngspice control and batch tutorial](https://ngspice.sourceforge.io/ngspice-control-language-tutorial.html).

My recommendation is to make this the main workflow because it connects to the planned KiCad design and lends itself to automated reruns. Open-source software avoids license cost, but building and checking models will take engineering time. Neither `ngspice` nor `kicad-cli` was found on the shell PATH during this research; that does not establish whether GUI installations exist elsewhere.

### Useful second tool: LTspice

LTspice is free and available for macOS and Windows. It is useful for analog exploration and an occasional independent comparison of a difficult loop. It supports third-party models, subject to syntax and model compatibility. A model encrypted for another simulator is not made portable by choosing LTspice. [Analog Devices LTspice](https://www.analog.com/en/resources/design-tools-and-calculators/ltspice-simulator.html).

### Fallback for TI models: PSpice for TI / TINA-TI

PSpice for TI is available at no cost. TI documents a **three simultaneous probe-node limit when third-party models are imported**; there is no general circuit-size limit. This can be awkward for a board with a third-party MOSFET and custom cell models. TINA-TI can be useful for opening TI's native TINA models. Check the available machine/OS and current installer requirements before choosing either as a primary tool. [PSpice for TI](https://www.ti.com/tool/PSPICE-FOR-TI), [TI features and limitations, page 11](https://www.ti.com/lit/slyp725).

Do not buy a commercial simulator first. Establish which exact models are needed, try the free tools, and consider institutional licenses only if a specific demonstrated limitation blocks an important test.

## 2. What the actual vendor models support

I downloaded five public TI model archives and inspected their contents. This is a **file-format and documented-coverage audit**, not a successful import or solver test. Details and archive hashes are in `PvTracerSimulationModelAudit.json`. Vendor files were inspected in a temporary folder and were not added to this project.

### OPA310 / OPA2310 / OPA4310 family

The OPA4310 product page links a family TINA model and an OPA2310 PSpice model. The inspected PSpice archive contains a readable `OPA2310.lib`, listing gain/phase, impedances, noise, slew rate, settling, current limits, supply current, and input/output ESD cells among its simulated parameters. This is a credible starting point for normal loop behavior, subject to checking applicability to the selected family member and operating conditions. [TI OPA4310 model listing](https://www.ti.com/product/OPA4310#design-development), [inspected PSpice archive](https://www.ti.com/lit/zip/sbomc62c).

The PSpice subcircuit uses `IN+ IN- VCC VEE OUT`; the TINA container uses a different ordering. Explicit pin mapping is essential. Neither single-channel behavior nor an ESD label establishes quad-package channel coupling, thermal interaction, or accurate leakage at an unpowered supply. Those need separate evidence or bounded additional models.

### INA190A4

The inspected archive contains a readable `ina190a4.lib`. Its notes explicitly exclude temperature effects and caution that behavior may not match published specifications below a 5 V supply or for larger output swings. That matters to a proposed 3.3 V board. Use it for exploratory dynamics only after comparison with relevant datasheet behavior; supply-dependent accuracy and temperature errors need explicit bounds. Merely changing `.temp` does not fill these omissions. [TI INA190 models](https://www.ti.com/product/INA190#design-development), [inspected INA190A4 archive](https://www.ti.com/lit/zip/sbombb0).

### ADS8353

TI supplies a TINA transient model. The inspected SBAM395 archive contains an `ADSxx53.TSM` binary container, not a directly includable text netlist. This does **not** prove it cannot be exported through TINA, but no ngspice compatibility or digital-protocol coverage was demonstrated. Budget separate analog sampling/input-load and digital interface models until native-tool inspection shows otherwise. [TI ADS8353 model listing](https://www.ti.com/product/ADS8353#design-development), [inspected archive](https://www.ti.com/lit/zip/sbam395).

### TPS25947 family

The inspected transient model contains Cadence-encrypted blocks. It cannot be directly imported into KiCad/ngspice. Its readable usage notes include protection functions and a power-versus-delay thermal-shutdown approximation, but explicitly exclude temperature-dependent characteristics. Native-tool runs or an independently documented behavioral protection model are the practical options. The latter tests the board's response to assumed thresholds/delays; it does not validate the silicon's internal implementation. [TI TPS25947 models](https://www.ti.com/product/TPS25947#design-development), [inspected archive](https://www.ti.com/lit/zip/slvmdj6a).

### MOSFET, switches, converters, and logic

Diodes lists a SPICE model for DMN2024UFDF. The model file itself was not retrieved in this audit, so portability and coverage remain unverified. In particular, do not assume a switching MOSFET model includes linear-mode safe operating area, hot spots, or self-heating. [Manufacturer model listing](https://www.diodes.com/part/view/DMN2024UFDF).

For each eventual switch/decoder/DAC/ADC, decide which model is needed: electrical nonidealities, protocol behavior, or digital pin signal integrity. These are different jobs. A small register/state model is often more useful for SPI sequencing than a large analog macro-model. IBIS describes digital I/O electrical behavior; it is not a model of converter firmware or the analog transfer function. [TI explanation of model types, page 20](https://www.ti.com/lit/slyp725).

**Maintain a model register:** part and suffix, source/version/hash, simulator version, pin map, modeled features, omissions, valid supply/temperature range, and comparison with datasheet examples. Preserve the original vendor file and any adaptation separately. A test that depends on an omitted feature must remain marked unsupported until that feature is added or bounded.

## 3. Model the cell and harness, not just the board

An ideal voltage source can make a voltage regulator appear perfect. An ideal current source also misses the cell's operating-point-dependent impedance. Use several levels of source fidelity:

1. **Static PV equivalent:** photocurrent source, diode, series resistance, and shunt resistance, fitted to representative IV data. Python's pvlib can generate and fit single-diode curves over illumination and temperature. Treat terrestrial library parameters as examples; AM0 spectrum and the actual coupons need appropriate inputs. A tandem may require separate subcells and mismatch cases rather than a single fitted diode. [pvlib single-diode tools](https://pvlib-python.readthedocs.io/en/stable/reference/pv_modeling/sdm.html).
2. **Dynamic electrical load:** add junction/diffusion capacitance, relevant ESR, and operating-point variation. Start with the plan's 1 nF–10 µF envelope as an unvalidated stress range; refine it from cell-provider data or measurements. Include low light, darkness, eclipse transitions, and reduced available charging current.
3. **Perovskite history response:** add a fitted ionic/relaxation equivalent circuit when transient/impedance data exist. Literature demonstrates circuit models that connect impedance measurements with scan-history-dependent hysteresis. An invented relaxation time can stress the electronics, but cannot predict the actual cell's science response. [Primary perovskite equivalent-circuit study](https://pubs.acs.org/doi/10.1021/acsphyschemau.1c00009).
4. **Four distinct harness wires:** model FORCE+ and FORCE− resistance/inductance, separate SENSE+ and SENSE− paths, contact resistance, leakage, and capacitance. Evaluate the true differential voltage at the modeled cell terminals. Do not judge accuracy solely from the node used by the controller or the ADC.

For the slight reverse-bias segment, use a model valid in that region. Standard single-diode equations omit reverse breakdown; pvlib has optional extensions. Do not infer a safe reverse-bias exposure from an electrical model. [pvlib reverse-bias model limitations](https://pvlib-python.readthedocs.io/en/stable/user_guide/modeling_topics/singlediode.html#iv-curves-in-reverse-bias).

## 4. The verification campaign

The numerical targets below come from the current plan and are **provisional acceptance targets**, not results. Separate science requirements from implementation assumptions before making them release gates.

### A. DC range, compliance, and holding accuracy

For all three channel ranges (100, 200, 350 mA), sweep setpoint, illumination, cell parameters, harness resistance, supply bounds, and specified temperature extremes. Include Isc, MPP, near Voc, and commands outside the physically available range.

Record actual terminal voltage, current, gate drive, amplifier common-mode/output headroom, sense-output range, and dissipation. Verify the required true-zero crossing; include −50 mV only if retained as a requirement or compliance margin. A sink cannot impose a voltage above a cell's available Voc or provide arbitrary bias in darkness: the simulation should flag an unattainable command rather than count saturation as successful hold.

For the ±1.5 mV hold target, compare commanded voltage with an independent terminal measurement. Inject DAC, reference, amplifier, divider, and harness errors explicitly. Exercise any divider population as a separate configuration.

### B. Stability and settling

Measure loop gain with an injection method that preserves the DC operating point and relevant loading. Evaluate the complete cell–harness–MOSFET–amplifier loop near Isc, MPP, and Voc, at cell-capacitance extremes and intermediate points. Check the reference driver and shared pedestal/regulator separately. Where loops interact, a single isolated loop plot is insufficient; add coupled transient tests and, if necessary, a multiloop analysis.

Use the plan's phase margin ≥45° and gain margin ≥10 dB as initial gates. Inspect all relevant crossings and confirm with large-signal transients. AC linearization at a saturated operating point is not proof of useful regulation.

Test both signs of small setpoint steps, full excursions, startup, recovery from saturation, and mode transitions. Measure time to enter **and remain** within a stated absolute voltage/current error band at the actual sample instant. Define what “0.1% settling” and “2% overshoot” refer to: step amplitude, final value, or full scale. These definitions differ dramatically near zero.

Electronic settling and stabilized perovskite response are separate questions. Model forward/reverse scan, dwell, and prebias choices, but use representative-cell evidence to validate the scientific interpretation. [ISOS consensus on perovskite assessment](https://www.nature.com/articles/s41560-019-0529-5).

### C. Measurement accuracy and calibration

Create an independent Python error budget alongside SPICE. Include shunt tolerance/tempco/self-heating, amplifier offset/gain/drift, voltage scaling, DAC and ADC errors, reference errors, noise, and calibration uncertainty. Evaluate error near zero and at low current, not only percent of full scale. Nominal 16-bit resolution is not absolute accuracy.

Use deterministic adverse corners first. Then use Monte Carlo for sensitivity/yield estimates with justified distributions and correlations. Keep common reference errors common to channels, preserve calibration/run-time correlations, and include drift after calibration. Do not turn a datasheet maximum into a Gaussian standard deviation without evidence. Five hundred random cases or a passing 3σ result cannot prove an unconditional worst-case requirement.

Test calibration by applying it to a simulated unit with injected errors and comparing corrected output against hidden true voltage/current. Include errors the calibration cannot identify, especially those shared by its reference standards. Label assumptions about noise and drift rather than presenting them as measured distributions.

### D. ADC acquisition, reference loading, and channel isolation

Include switch on resistance/leakage/capacitance/charge injection, buffer dynamics, ADC acquisition capacitance, and pulsed reference current where supported by the chosen parts' models or datasheets. Change from the largest to the smallest channel signal and inspect the sampling aperture. A continuously high-impedance ideal ADC input will miss acquisition errors.

Use two detailed channels initially: a high-current aggressor and a holding perovskite victim, with nonideal shared supply/ground/reference paths. Represent the other six channels' loads/capacitances rather than deleting them. Exercise the plan's 350 mA transient and record victim differential voltage/current, reference excursions, and ADC errors. Provisional limits are <0.5 mV and <10 µA disturbance. Repeat with extracted/estimated layout parasitics later.

### E. Power states, faults, and protection

Exercise slow/fast rail ramps, brownout, all relevant power-order combinations, illuminated cells with the board off, OBC pins driven into an unpowered board, open/shorted force and sense wires, frozen DAC commands, stuck mux addresses, interrupted SPI frames, and OBC reset in every sweep state.

Assert terminal exposure, current, voltage limits, off-rail discharge, fault recovery, and time spent outside normal hold. Test power consumption by mode and integrate bus energy per sweep. Also account for cell-generated heat dissipated in the board; a low bus current does not mean low heat.

Back-powering needs a pin-by-pin path audit using real powered-off specifications plus explicit leakage/clamp elements where necessary. Many normal-operation macro-models are not valid at zero supply. A modeled current pulse or extra shunt can test assumed latchup recovery; it cannot predict whether or how often radiation will cause latchup.

### F. Firmware and timing without a payload PCB

Run the production sweep/control logic on the host behind a hardware-abstraction layer. Model SPI/GPIO transactions, DAC registers/reset defaults, ADC conversion/result latency, mux/decode truth tables, and virtual time. Inject resets and failures at every state boundary. Assert channel mapping, calibration formulas, sample validity, safe handoff, and bounded recovery.

Have this same driver emit a timestamped command trace. Replay its DAC, enable, address, and sampling events into the analog test benches; return modeled samples to the software where useful. File-based replay is an inexpensive first integration step. Lockstep co-simulation is optional, not the starting requirement. File replay alone does not test adaptive software/analog interactions; add a closed-loop behavioral plant for those cases.

Do not make the campaign depend on a presumed RP2350 emulator. Wokwi's official supported-hardware page currently lists RP2040/Pico, not RP2350/Pico 2. I did not establish a ready-to-use Renode RP2350 platform with the needed SPI/PIO/DMA coverage. Architecture support alone does not establish peripheral support or cycle-accurate timing. [Wokwi supported hardware](https://docs.wokwi.com/getting-started/supported-hardware), [Renode project](https://github.com/renode/renode).

If an existing Pico 2 is available, run the real SPI/PIO/DMA driver against a second MCU acting as a converter emulator or capture its pins with a logic analyzer. This can validate target timing before a custom payload board exists. It is a hardware-assisted complement, and does not verify the analog board.

As an example of useful early analysis, the current non-overlapped schedule with 24 DAC clocks, 48 ADC clocks, and 150 µs dwell at 4 MHz requires at least **168 µs/point**. At 200 points **per direction**, eight forward/reverse scans need at least **537.6 ms**; at 200 points **total per channel**, 268.8 ms. Both exclude overhead. The ADC's 32-CLK single-SDO mode uses a complete 48-clock frame; count from its timing diagram. This is arithmetic under stated scheduling assumptions, not a firmware benchmark. Recalculate for the final parts and any legitimate overlap. [ADS8353 serial interface, section 8.5 / Figure 92](https://www.ti.com/lit/ds/symlink/ads8353.pdf).

### G. Layout, manufacturing checks, and thermal behavior

Run KiCad ERC and DRC and audit footprints/pin numbers independently against the exact orderable parts. KiCad exposes both checks through its CLI for repeatable use. Passing rule checks does not prove that a symbol, connector pinout, or footprint library entry matches the physical part. [KiCad CLI](https://docs.kicad.org/9.0/en/cli/cli.html).

After routing, add trace/contact resistance, sense-path coupling, ground/reference impedance, component ESR/ESL, and harness parasitics to the critical circuit models. Start with bounded lumped estimates. Use a targeted field solver or IBIS exercise only if signal edges, harness length, coupling, or unresolved margins justify it; a full-board electromagnetic model is not the first budget priority.

For thermal work, start with a lumped conduction/radiation network; progress to Elmer FEM when spreading and mounting geometry matter. Elmer's heat model supports radiation. In vacuum there is no convection: the board loses heat through its mounting and radiative surroundings, which must be specified. [Elmer model manual, heat equation](https://ftp.csc.fi/pub/files/index/elmer/doc/ElmerModelsManual.pdf), [NASA small-spacecraft thermal control](https://www.nasa.gov/smallsat-institute/sst-soa/thermal-control/).

A STEP model alone is not a validated thermal model. Add copper stackup/coverage, via plating, package junction-to-board paths, material properties, contact conductance, and surrounding surface temperatures/emissivities. Apply both cell-load and bus-loss heat, with steady and transient operating cases. Sweep uncertain mounting/contact properties. Include temperature feedback into component-error and dissipation calculations where relevant. Compare linear-device operating points with manufacturer SOA and derating data separately; a successful electrical solve does not enforce device survival.

## 5. How to make the campaign trustworthy and affordable

1. **Start now with definitions and models.** Convert the evolving requirements into observable quantities, units, corner ranges, and pass/fail rules. Request cell IV/transient data, harness estimates, bus limits, and mechanical boundary conditions. Begin host firmware tests independently of the schematic.
2. **With the schematic, verify small blocks.** Reproduce vendor examples or relevant datasheet curves before relying on imported models. Run one channel, then shared two-channel tests, then a reduced eight-channel integration model.
3. **Automate progressively.** Run nominal cases first, sensitivity scans next, selected adverse combinations after that, and Monte Carlo last. Avoid an enormous Cartesian product of every uncertain parameter. Use deterministic seeds and retain the case that produced each worst result.
4. **With the layout, close the geometry gap.** Add extracted/bounded parasitics, thermal boundaries, ERC/DRC reports, and footprint/connector checks. Re-run the same electrical assertions.
5. **Before ordering, review the evidence.** Every requirement should say passed, failed, or unverified for stated models and conditions. Missing models, solver failures, non-convergence, and unknown material data must never appear as passes.

For every run save the design revision, netlist, model hashes, tool versions, parameter values, random seed, solver tolerances, waveform data, and assertion results. Check timestep/tolerance convergence on critical transient cases. Cross-check important numbers by hand or an independent implementation; a second simulator with the same flawed model is not independent evidence about omitted physics.

Useful deliverables are a coverage matrix, automated test runner, model register, reproducible worst-case plots, and an unresolved-assumptions list. These let the scarce physical test effort focus on the uncertain behavior instead of rediscovering avoidable mistakes.

## 6. What still needs evidence from real hardware or materials

**Actual coupon behavior:** hysteresis, slow relaxation, reverse-bias tolerance, spectral/temperature dependence, and degradation need representative data. Supplier or collaborating-lab measurements can improve models before any board order. Fixed voltage holding and maximum-power tracking must be assessed against the science protocol.

**Physical implementation:** assembly faults, wrong parts, connector orientation, contamination leakage, soldering, unmodeled coupling, and actual thermal contacts cannot be eliminated through schematic simulation. Targeted bring-up and calibration of the first fabricated unit remain necessary.

**Environment:** injected offsets, digital upsets, and current surges verify response to assumed faults. They do not establish radiation hardness or event rates. Material-category checks can flag BOM mistakes but cannot certify outgassing. Vibration and thermal-vacuum models likewise need appropriate data and test correlation; SPICE cannot provide that qualification. NASA radiation work illustrates that dose and single-event susceptibility are characterized using device-specific test evidence. [NASA power-MOSFET radiation test results](https://nepp.nasa.gov/files/24915/NSREC2013_Lauenstein_W38.pdf).

For this budget, I would aim to make the first PCB an instrumented, calibratable engineering unit supported by a strong simulation record. The campaign can greatly reduce avoidable respins; promising zero physical iteration would exceed what the available models can establish.

## Immediate next artifact

The most useful next implementation is a small `simulation/` verification project containing a model register, one-channel DC/AC/transient benches, a shared two-channel bench, the Python assertion runner, and host-side converter/sequence tests. It can grow alongside the schematic without taking over board design. This research has specified that project; it has not created or executed those circuit tests.
