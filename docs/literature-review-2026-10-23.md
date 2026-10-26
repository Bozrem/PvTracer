# Literature review: two-channel tracer feedback stability

**Research date:** 23 October 2026 (America/Chicago). Focused literature search for the observed simulated terminal-voltage oscillation. This note proposes diagnostics and candidate architectures; it does not establish a root cause or approve a schematic change.

## Main finding

There are useful precedents. The closest component-level reference uses the same OPA2333 amplifier family with MOSFETs. A photovoltaic tracer paper also implements separate inner current and outer voltage control. Potentiostat literature supplies a useful analogy for regulating a cell whose impedance contributes to the feedback dynamics. Finally, stability-analysis literature explains why a plausible-looking loop-gain plot may be insufficient when feedback paths overlap.

My interpretation is that the next iteration should identify and stabilize individual blocks before tuning the complete system. A fast local actuator loop with a slower terminal-voltage loop is a candidate architecture, not a demonstrated solution for PvTracer.

## Sources worth reading

### 1. Closest amplifier/MOSFET reference

Collin Wells and David F. Chan, **High-Side Voltage-to-Current (V-I) Converter**, Texas Instruments, SLAU502, June 2013. Read **§2.3, printed pp. 4–5**, and the measured transient results in §6.2. [Manufacturer PDF](https://www.ti.com/lit/ug/slau502/slau502.pdf).

This OPA2333 design combines gate isolation resistance with a direct high-frequency feedback capacitor and a resistor carrying the slower transistor feedback. The local path reduces the influence of MOSFET gain at high frequency. Component selection is checked using small-signal steps and observations of both amplifier outputs and load current.

**Use here:** investigate local gate-drive stability and the division between local and remote feedback. **Limit:** its controlled variable is current and its supply/operating conditions differ. Its component values are not transferable directly to our cell-voltage servo.

### 2. Direct photovoltaic precedent for nested control

Kun Ding et al., **Development of an outdoor photovoltaic module test platform**, *IET Power Electronics* 9(8), 1635–1642, 2016, DOI 10.1049/iet-pel.2015.0355. Read **§3.1–3.2, Figures 2–6**. [Publisher article](https://ietresearch.onlinelibrary.wiley.com/doi/10.1049/iet-pel.2015.0355).

The design regulates MOSFET current in an inner loop. An outer voltage loop uses a differential voltage measurement to command those current loops. The authors model the inner circuit and compare the damping and response-time effects of compensation capacitance before building the outer loop.

**Use here:** a concrete precedent for making the MOSFET a controlled-current actuator beneath terminal-voltage control. **Limit:** a large PV-module load with parallel transistors is a different power/headroom problem. I inspected indexed publisher text for these sections; direct retrieval was blocked, and the equation/figure images were not available for verification.

### 3. Best source for checking our stability measurement

Michael Tian, V. Visvanathan, Jeffrey Hantgan, and Kenneth Kundert, **Striving for Small-Signal Stability**, *IEEE Circuits and Devices Magazine* 17(1), 31–41, January 2001, DOI 10.1109/101.900125. Read the **loop-based two-port algorithm and applicability discussion, pp. 35–38**. [Author-hosted full text](https://kenkundert.com/docs/cd2001-01.pdf).

The paper treats return ratio, loading, reverse transmission, and local feedback. Its two-port algorithm applies to single loops and certain multiple-loop networks where a suitable wire interrupts all relevant return paths; it is not a universal multiple-loop stability test.

**Use here:** validate injection location, sign convention, loading, and which feedback paths the measurement actually includes. Existing single-injection margin results should remain provisional until these assumptions are checked. This does not establish that those results are wrong.

### 4. Closest cell-control analogy

BioLogic, **The mystery of potentiostat stability explained**, EC-Lab Application Note 04, 2005. Read **§IV–VII, pp. 4–7**. [Manufacturer PDF](https://www.biologic.net/wp-content/uploads/2019/08/battery-potentiostat_electrochemistry-an4.pdf).

The note models cell impedance as part of the control loop and relates it to ringing. Bandwidth changes can improve stability, but the examples show that reducing bandwidth is not universally sufficient. Series resistance can help, with voltage-drop consequences.

**Use here:** vary cell impedance and operating conditions deliberately rather than tuning one nominal capacitor case. **Limit:** an electrochemical three-electrode instrument has different topology and cell physics; its stability formulas and current-range settings do not apply directly to our PV tracer.

### 5. Practical compensation options for the booster and sensing amplifiers

Soufiane Bendaoud and Giampaolo Marino, **Ask The Application Engineer—32: Practical Techniques to Avoid Instability Due to Capacitive Loading**, *Analog Dialogue*. Read **Figures 3–8 and the input-capacitance discussion**. [Manufacturer article](https://www.analog.com/en/resources/analog-dialogue/articles/techniques-to-avoid-instability-capacitive-loading.html).

It explains output isolation, local high-frequency feedback with remote DC sensing, snubbers, and instability caused by input capacitance interacting with feedback resistance. Compensation trades bandwidth and output headroom against stability.

**Use here:** particularly relevant to the capacitive VCOMP output and high-resistance differential sensing networks. **Limit:** the elementary buffer examples do not include our transistor, cell, switches, or interacting loops; their formulas need a matching equivalent circuit.

### 6. Hardware example separating gate drive from loop compensation

Jim Williams, **A Closed-Loop, Wideband, 100A Active Load**, Linear Technology/Analog Devices AN133, October 2011. Read **pp. 2–4, Figures 3–5**. [Manufacturer PDF](https://www.analog.com/media/en/technical-documentation/application-notes/an133f.pdf).

The load uses a gate-drive stage to isolate the control amplifier from MOSFET capacitance. It treats amplifier-loop compensation and transistor response as separate adjustments and shows the resulting transient behavior.

**Use here:** supports measuring gate drive, current, and amplifier output independently. **Limit:** a 100 A wideband load with substantial supply rails is an architectural illustration, not a sensible circuit to copy into our low-power instrument.

### Additional reading and access limits

- A. W. Colburn et al., **Lifting the lid on the potentiostat: a beginner’s guide to understanding electrochemical circuitry and practical operation**, *PCCP* 23, 8100–8117 (2021), DOI 10.1039/D1CP00661D. Useful introductory explanation of amplifiers, voltage sensing, filtering, and instrument limits. [Author preprint](https://chemrxiv.org/engage/api-gateway/chemrxiv/assets/orp/resource/item/60c754fd469df45f22f45059/original/lifting-the-lid-on-the-electrochemical-potentiostat-template-final-xxxx-v2.pdf).
- A. Vega et al., **Double sweep tracer for I-V curves characterization and continuous monitoring of photovoltaic facilities**, *Solar Energy* 190, 622–629 (2019), DOI 10.1016/j.solener.2019.07.053. The indexed opening page describes a MOSFET load with voltage/current feedback and explicitly flags oscillation and compensation. Full retrieval timed out, so I have not verified its detailed compensation circuit. [Institutional copy](https://oa.upm.es/67924/1/INVE_MEM_2019_305296.pdf).
- TI, **Operational Amplifier Stability Theory and Compensation Methods**, SBOA626. Indexed §3.3 warns that loop-breaking choices can alter output-impedance or input-capacitance effects. The full PDF exceeded the research tool’s size limit; this was a targeted excerpt check. [Manufacturer PDF](https://www.ti.com/lit/wp/sboa626/sboa626.pdf).
- TI, **Wireless IoT, Bluetooth Low Energy, 4½ Digit, 100-kHz True RMS Digital Multimeter Reference Design**, TIDUBV5B (2017), **pp. 33–35, Figures 30–32**. Its OPA333 buffer discussion shows why frequency-dependent output impedance matters for capacitive loading, then develops compensated OPA313 buffering. This is a useful model-validation example; its 22 µF reference load is not our MOSFET gate or cell. [Manufacturer PDF](https://www.ti.com/lit/ug/tidubv5b/tidubv5b.pdf).

## Applying the findings to our circuit

The following is my analysis of [the channel netlist](../simulation/circuits/channel.cir), not a result reported by the papers.

For an ideal servo amplifier with zero small-signal initial conditions, R106 and C100 give:

`v_servo = v_meas + (v_meas - v_set)/(s R106 C100)`.

That is proportional-plus-integral behavior. **C100 already supplies local high-frequency feedback.** The question is how that path interacts with the measured-voltage input and the complete plant. Increasing C100 reduces the integral action but leaves the high-frequency proportional path. Therefore, “increase the integrator capacitor” does not necessarily remove every problematic crossover. The already-tested matched-input-capacitor candidate changes this transfer, but it has not demonstrated compliant transient behavior; the literature does not overturn that failed result.

Ideal matched differential-sense RC networks give approximate poles of **2.28 kHz** for the perovskite stuffing (698 kΩ, 100 pF) and **9.15 kHz** for tandem (effective 174 kΩ, 100 pF). The servo PI zero is approximately **1.59 kHz** (10 kΩ, 10 nF). These are component-network estimates, not measured loop crossovers: amplifier dynamics, loading, tolerances, and parasitics still matter.

The cell also belongs in the plant. In a simplified fixed-source-voltage model,

`delta_v_cell / delta_v_gate ≈ -gm / (g_pv + g_ds + s C_cell)`.

Here `g_pv = -dI_pv/dV` is positive for the ordinary falling PV I–V curve. This approximation omits source motion, harness dynamics, switches, and gate dynamics. It illustrates why both gain and phase change with operating point and cell capacitance; the MOSFET gate capacitor is only one possible contributor.

The [booster](../simulation/circuits/booster.cir) is another separate loop around an amplifier, transistor, and reservoir capacitance. It needs independent load-dependent verification before we attribute every channel oscillation to the voltage servo.

## Recommended next experiment sequence

1. **Establish meaningful bias points.** Use an attainable midrange artificial-source operating point, check device headroom and amplifier input/output voltages, and distinguish numerical convergence from regulation. A transient initialization option alone is not evidence of a valid linearization.
2. **Localize the unstable block.** Test the differential sensing amplifier, gate actuator, and VCOMP booster separately under representative loading. An ideal reference or omitted current-readout model is useful for isolation only; restore the actual blocks for acceptance.
3. **Validate loop measurement.** Document the return path, injection impedance assumptions, sign, and any bypass paths. Use an appropriate two-port/return-ratio method where needed, and assess local loops separately. Cross-check AC conclusions with small steps at the same operating point, observing true terminal voltage, VMEAS, servo output, gate/source voltage, current, and VCOMP.
4. **Choose compensation from the measured plant.** First examine a local high-frequency feedback path plus gate isolation and the sensing bandwidth. If that cannot meet the envelope, prototype the nested current/voltage architecture in an isolated candidate. A new current loop must preserve feedback sign, low-voltage headroom, accuracy, and power limits.
5. **Qualify broadly after nominal stability.** Restore both channels and all readouts, then cover the specified capacitance grid, IV slopes/light levels, return modes, harness, supply, temperature, tolerances, startup/cutoff recovery, and channel coupling. Keep the existing phase/gain margins, settling, and terminal-excursion limits; a quiet filtered readout alone is not a pass.

The literature strengthens the compensation/loop-interaction hypothesis and gives a more discriminating diagnostic method. It does not yet prove a physical circuit defect, select replacement component values, or establish fabrication readiness.
