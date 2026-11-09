# PvTracer specification

**Date:** 27 October 2026

**Status:** Current design and verification baseline (Revision 2, incorporating accepted Proposals P1, P2, P3, and P8); performance is not yet demonstrated.

**Current prototype:** A two-channel engineering schematic with one perovskite channel and one tandem channel; implementation status and verification evidence are summarized in [architecture](architecture.md) and [verification](verification.md).

**Intended final instrument:** Eight independently held cells, with one cell swept at a time.

## 1. Purpose and how to use this specification

PvTracer measures illuminated solar-cell current–voltage curves while keeping the other cells at controlled voltages. Four-wire connections measure voltage at the cell rather than across its cables. A local current-return path keeps continuous holding inexpensive in battery power. During a sweep, a powered compliance rail lets the selected cell reach a near-zero endpoint (0.0 to +3.0 mV at stated maximum current).

The first board must demonstrate accurate measurement, stable control, reliable switching, and agreement between simulation and hardware. It is an engineering article, not a flight-qualified payload. The eight-channel board follows that correlation.

This is the sole current requirements baseline. It supersedes earlier plans and review drafts; the Git history retains those source documents for historical reference. `../cell-ranges.json` records the user-stated cell maxima and zero target. Nominal modeled channel values are maintained in `../simulation/config/channels.json`; this specification remains authoritative for requirements and acceptance limits.

**“Shall” defines acceptance. “Target” describes desirable margin. “Provisional envelope” is a deliberate engineering assumption, not measured cell or spacecraft data.** Unverified requirements are OPEN, not implicitly satisfied. A failed requirement requires a circuit change or an explicit specification revision with its consequences recorded.

New temperature, supply, parasitic, timing, transient, and fault limits below are engineering choices for this revision. They allow work to proceed without pretending that the mission interfaces or coupons have already been characterized.

Each requirement shall have one verification record containing its ID, method, tested configuration, result, numerical margin, evidence path, and remaining limitations. Methods are simulation (S), analytical/datasheet calculation (A), physical design inspection (I), bench measurement (B), and firmware/interface test (F). Fabrication and qualification gates are defined in Section 13.

## 2. Scope and operating envelope

### 2.1 Cell populations and ranges

| Channel type | Planned flight count | Stated maximum voltage | Stated maximum current | Electronics voltage range | Electronics current range |
| --- | ---: | ---: | ---: | ---: | ---: |
| Perovskite | 4 | 1.20 V | 3.0 mA | 0.0 V to 1.50 V | 0 to 3.5 mA |
| Silicon | 2 | 1.90 V | 8.5 mA | 0.0 V to 2.20 V | 0 to 10 mA |
| Tandem | 2 | 5.20 V | 17 mA | 0.0 V to 6.00 V | 0 to 20 mA |

The 4/2/2 population is carried forward and remains a mission assumption. Identical channel footprints with different stuffing shall support these variants. The two-channel board does not establish silicon-channel or eight-channel performance automatically.

**ENV-01 — Meaning of range.** Electronics ranges are required measurement and artificial-source compliance test ranges. Per Proposal P1 (accepted 25 October 2026), the electronics voltage ranges start at 0.0 V; the historical −10 mV negative command requirement is removed. They do not imply that a real cell can produce its maximum current at its maximum voltage. Real-cell regulation is limited by available photocurrent, open-circuit voltage, and force-path headroom. The instrument is a sink and shall not claim dark forward-bias characterization. (S, A, B)

**ENV-02 — Electrical supply.** At the payload connector, the provisional normal supply envelope is 3.135–3.465 V, nominally 3.3 V. Verify DC endpoints and 20 mV peak-to-peak ripple at 100 Hz, 1 kHz, 10 kHz, 100 kHz, and 1 MHz, with the instantaneous voltage remaining inside that envelope. Use the actual upstream impedance when known; until then sweep 0–0.5 Ω series resistance and 0–1 µH inductance. Do not combine ripple and a DC endpoint into an unstated out-of-range supply. (S, A, B)

**ENV-03 — Temperature.** The provisional accuracy envelope is board ambient −15°C to +65°C, corresponding to ±40°C around a 25°C calibration. Component ratings shall cover at least −40°C to +85°C. At −40°C and +85°C require safe startup, bounded outputs, and successful return to normal operation; precision accuracy outside −15°C to +65°C is not claimed. Include component self-heating in calculations. A mission requiring precision outside this envelope requires requalification. (S where models support it, A, B)

**ENV-04 — Harness.** Normal qualification shall cover 0–1.2 Ω total force-loop resistance including contacts; 0.60 Ω is the nominal case. Each sense path shall cover 0–2 Ω, independently. Provisional parasitic sweeps are 50 nH–2 µH per force lead and 10–500 pF between relevant conductor pairs and from conductors to chassis. Include asymmetric cases and finite sense-path capacitance. Zero parasitics may be used only as a diagnostic comparison. Actual harness measurements shall fit these bounds or trigger a rerun with expanded bounds. (S, B)

**ENV-05 — Cell model envelope.** Screen all channel types with 1 nF, 10 nF, 100 nF, 1 µF, and 10 µF effective terminal capacitance, photocurrent at 0%, 1%, 10%, 50%, and 100% of the stated maximum, and multiple IV shapes. Initial single-diode screening shall vary series resistance over 0.1, 0.5, and 5 Ω and shunt resistance over 10 kΩ, 100 kΩ, and 1 MΩ. These are screening assumptions, not a fitted physical description. Actual IV slope and transient measurements are required before claiming prediction for the coupons. Include slow relaxation models when characterization finds them; changing one capacitor is not an adequate model of every perovskite dynamic. (S, B)

## 3. Required architecture and component baseline

**ARCH-01 — Independent channels.** Each cell shall have its own voltage feedback, load MOSFET, current shunt, current amplifier, DAC setpoint, and four-wire connector. SENSE+ and SENSE− shall join their force terminals only at the cell. Cell terminals shall not be tied to chassis. All unselected cells remain in hold during normal acquisition. (I, S, B)

**ARCH-02 — Separate references and power return.** VBIAS is the quiet nominal 0.250 V measurement offset. VCOMP is a separate nominal 0.250 V power-return rail. VCOMP shall have a booster capable of at least 25 mA continuous electrical output over the normal supply/temperature envelope, with thermal qualification for the specified sweep duty. Its load-release response shall be verified as well as its load-application response. (I, S, A, B)

**ARCH-03 — Hold and sweep paths.** In powered hold, the MOSFET source connects to VCOMP so cell current circulates locally. In sweep, only the selected source connects to the sweep ground return. Use break-before-make switching. Mux selection shall never operate the return switches. Undriven controls select hold when powered; with power removed, require the load MOSFET off, not a guaranteed conducting hold switch. (I, S, F, B)

**ARCH-04 — Starting implementation.** Use OPA2333 voltage sensing/servo amplifiers, INA190A4 gain-200 current sensing, AD5676R DAC, TMUX1108 readout muxes, two ADS8866 ADCs, and OPA2310 shared buffers as the baseline. TS5A3159 is the starting return switch. These family choices are not a substitute for selecting exact orderable packages/grades and checking their limits. The DMN2024 simulation model does not select the fabricated load MOSFET. Freeze each actual part before release. (I, A)

The initial resistor values are:

| Type | Both input resistors R1 | Both effective feedback/bias resistors R2 | Nominal gain R2/R1 | Shunt |
| --- | ---: | ---: | ---: | ---: |
| Perovskite | 499 kΩ | 698 kΩ | 1.3988 | 3.01 Ω |
| Silicon | 499 kΩ | 475 kΩ | 0.9519 | 1.07 Ω |
| Tandem | 499 kΩ | 174 kΩ | 0.3487 | 0.511 Ω |

**ARCH-05 — Precision passives.** Shunts shall start with ≤0.1% tolerance and ≤25 ppm/°C TCR. For voltage networks, prefer a matched implementation with ≤0.05% initial ratio error and ≤5 ppm/°C ratio drift. Independent 0.1%, 25 ppm/°C resistors are acceptable only if their adverse independent drift cases pass the complete error budget; their individual ratings do not establish ratio tracking. Both tandem R2 positions shall each use two 348 kΩ resistors in parallel, or a reviewed equivalent that passes the single-open fault test. (A, I, S, B)

**ARCH-06 — Compensation and filters.** Starting candidates are 10 kΩ/10 nF servo compensation, 47 Ω gate resistance, and matched 100 pF capacitors across the two R2 networks. The inverting filter capacitor connects to the amplifier output, across its feedback resistor. These are candidate values, not approved compensation. Signal-path capacitors shall be C0G or an equivalently characterized stable dielectric; bulk capacitors may be X7R with effective capacitance, ESR, temperature, and aging included. No wet electrolytics. (I, S, A)

**ARCH-07 — Converter configuration.** DAC span shall be 2.5 V, with hardware reset to midscale. Nominal ADC reference is 2.560 V, buffered from the DAC reference with gain 1.024. Its worst-case value shall remain inside the ADC reference specification. Valid full-scale measurement signals shall remain ≤2.40 V and below the actual ADC reference. ADC RC filters shall follow dedicated buffers, not load the voltage-feedback output directly. Exact reset, enable, pin mapping, SPI timing, and powered-off behavior shall be checked against selected parts. [AD5676R datasheet](https://www.analog.com/media/en/technical-documentation/data-sheets/AD5672R_5676R.pdf), [ADS8866 datasheet](https://www.ti.com/lit/ds/symlink/ads8866.pdf). (I, A, S, F)

## 4. Definitions and calibration

Define `Vcell = V(CELL+) − V(CELL−)` at the remote terminals. Positive `Icell` is total current leaving CELL+. `Ishunt` is current through the force shunt. `Vcommand` is the requested terminal voltage. Reported voltage and current are calibrated ADC results, never inferred from the DAC command.

The nominal relationships are:

```text
g       = R2 / R1
VMEAS   = VBIAS + g * Vcell
VSET    = VBIAS + g * Vcommand
IMEAS   = VBIAS + 200 * Rshunt * Ishunt
Icell   = Ishunt + Isense_positive + Iother_positive_terminal_paths
```

For the ideal matched network, ignoring sense-lead drops and amplifier input current,
`Isense_positive = (V(CELL+) − VBIAS) / (R1 + R2)`.
It reduces approximately to `Vcell/(R1+R2)` only when CELL− is near VBIAS. Use the actual network and calibrated values for correction, and include residual common-mode and leakage uncertainty. The correction is **added** to shunt current under the positive-current convention above. This corrects the ambiguous sign in Rev 4.

**CAL-01 — Separate transfer functions.** Calibrate voltage readout, current readout, and DAC-to-terminal command independently for each channel. Feedback/readout agreement is not independent proof of terminal accuracy. Use an external traceable meter/source at the Kelvin terminals. (A, S, B)

**CAL-02 — Fixed calibration procedure.** Calibrate at 25°C ±2°C and nominal supply after at least five minutes powered stabilization. Use 0 and 80% of voltage full scale for voltage and command calibration, with 50% of current full scale in sweep mode; use 0 and 80% of current full scale for current calibration at 50% of voltage full scale. Use a suitable source/emulator where a real cell cannot furnish the calibration operating point; the zero-current readout fixture may impose voltage externally. Exercise both return modes where attainable. Validate at additional points including 0.0 V, 5%, 50%, and 100% of each range. Source polarity and total-versus-shunt current shall be recorded. (S, B)

**CAL-03 — Retained coefficients.** Calibrate each simulated tolerance instance once at nominal conditions, then retain those coefficients at all supply and temperature corners. No per-corner refitting. Record coefficient precision, quantization, version, channel stuffing, board identity, date, and integrity check. Lost or invalid calibration shall flag data invalid. Ground, VBIAS, half-reference, and VCOMP mux readings monitor health; a reference derived from the DAC cannot establish independent absolute gain. (S, F, B)

**CAL-04 — Measurement uncertainty.** Bench acceptance shall include expanded reference/setup uncertainty, nominally k=2: `abs(measured error) + uncertainty ≤ limit`. Select references with uncertainty ≤25% of the applicable limit. Simulation shall compare against ideal remote-terminal truth while injecting calibration uncertainty explicitly. (A, S, B)

## 5. Accuracy and compliance requirements

These limits apply after CAL-01 through CAL-04, throughout ENV-02 through ENV-04 and the normal accuracy temperature envelope. Accuracy refers to the average over the declared sample window. For time-varying cells compare measurement to the true voltage/current over that same window; do not silently compare against a different equilibrium IV curve.

| ID | Quantity | Acceptance limit | Verification |
| --- | --- | --- | --- |
| ACC-01 | Voltage readout error | ±(0.2% × abs(true Vcell) + 1 mV), throughout electronics voltage range | S, A, B |
| ACC-02 | Total cell-current readout error | ±(0.25% × abs(true Icell) + 0.2% × channel current full scale), from zero to full scale | S, A, B |
| ACC-03 | Command-to-terminal error where regulation is attainable | ±(0.2% × abs(Vcommand) + 5 mV) | S, A, B |
| ACC-04 | Sweep endpoint | Final command is 0 V; actual terminal voltage shall be between 0.0 and +3.0 mV at stated maximum current, and within ±5 mV at electronics full-scale current. Negative command (−10 mV) is not required; reverse-voltage floor remains −20 mV. | S, B |
| ACC-05 | Repeated-point noise | Standard deviation ≤0.25 mV in reported voltage and ≤0.05% of current full scale, using the specified averaging, over ≥100 repeated samples of a stable source | A, S where supported, B |

**ACC-06 — Total error accounting.** The budget shall include offsets, gain/ratio errors, temperature drift, common-mode rejection, reference variation/correlation, DAC/ADC INL and quantization, input bias, board leakage, shunt heating, bypass-current correction, residual settling, noise, and calibration uncertainty. Sum bounded systematic errors adversely; do not use root-sum-square without justified independence/distributions. Reserve three standard deviations for random measurement noise in the budget. Correlated reference terms shall not be counted as independent. (A, S)

**ACC-07 — Simulation margin.** Before fabrication, predicted bounded error plus three-sigma random error shall consume no more than 75% of each ACC-01 through ACC-04 limit, leaving 25% for model/assembly uncertainty. Explicitly budget known unmodeled effects; the reserve cannot excuse a known omitted error. Bench acceptance uses the full limits. This reserve is a release criterion, not a statistical guarantee. (A, S)

**REG-01 — Attainable hold.** Qualify powered hold from 50% of present open-circuit voltage (0.50 × Voc) up to the attainable cell voltage, over 1%–100% of stated maximum photocurrent, provided the requested operating point permits at least 1% of channel current full scale through the sink. Lower hold voltages are permitted where headroom allows but are not qualified; tracking failure below 50% Voc shall report NOT_REGULATING. (The historical +100 mV full-current point is retained as informational for headroom characterization.) Below that current, or near open circuit, classify the point by measured tracking/cutoff behavior rather than promising closed-loop regulation. (S, B)

**REG-02 — Sweep compliance.** With a capable artificial source, verify 0.0 V through voltage full scale at 1%, 10%, 50%, and 100% of current full scale, including the rectangular voltage/current corner. Include source power dissipation in the test fixture and transistor thermal budget. At the worst low-voltage/high-current point (0.0 V command at maximum current), maintain at least 50 mV reserve between available compliance and the voltage needed to meet the target, including switch, shunt, harness, PCB, and MOSFET drive limits. MOSFET operation in its low-resistance region is allowed; loss of tracking is not. (S, A, B)

**REG-03 — Cutoff and recovery.** Zero-light, near-Voc, and unattainable commands shall not cause sustained oscillation or unsafe reverse voltage. Report measured voltage/current with `NOT_REGULATING` where appropriate. After a source returns to an attainable target, recover within 10 ms in the fast-operation envelope defined below, and within 1 s elsewhere in the qualified light/capacitance envelope; invalidate samples until settled. If the target remains unattainable, retain NOT_REGULATING rather than claiming a recovery timeout failure of an otherwise healthy circuit. Reading zero current is required; actively regulating every zero-current state is not. (S, F, B)

## 6. Dynamics and acquisition protocol

The **fast-operation envelope** is the normal electrical/temperature/harness envelope with capacitance ≤10 µF and available net cell charging current ≥50% of the channel's stated maximum current throughout any upward move to the start/hold target. Validate this condition from the cell model or source characterization; photocurrent alone is insufficient near Voc. At lower available charging current, the instrument may still take a 100 ms descending curve once positioned, but positioning/return and the 2 s campaign are not guaranteed. A sink cannot supply the charge needed for an upward move: the lower-bound time is the integral of `C(V)/I_net(V)` over the voltage excursion. Initial movement to a near-Voc endpoint can require a separately timed preparation interval.

**DYN-01 — Stability.** For every valid closed-loop operating point tested, nominal phase margin shall be ≥60°; corner phase margin ≥45° and gain margin ≥10 dB. Loop bandwidth and crossover targets depend on the loop's functional role (Proposal P8):
- **Channel voltage servo loops:** Design target crossover is ≤1 kHz (nominally ~580 Hz perovskite, ~680 Hz tandem), where external coupon capacitance (up to 1 µF per ENV-05) and dynamic source resistance govern stability. Exceeding 1 kHz on channel servos requires documented analysis of amplifier switching/noise and an explicit specification revision.
- **Compliance booster (VCOMP) complete loop:** To maintain dynamic rail stiffness during 1–10 µs return-switch transitions and satisfy DYN-03, complete-loop crossover (broken at op-amp input `FB_SENSE`, enclosing both local C6 and remote RFB paths) shall be ≤500 kHz. Nominal phase margin shall be ≥60° (demonstrated ≥66.4° at 0 mA, ≥84.6° at 25 mA), worst-case corner phase margin shall be ≥45° across all operational corners (demonstrated ≥54.0° across 556 corners), and gain margin shall be ≥10 dB (demonstrated ≥44.0 dB across 556 corners).
Assess all relevant unity crossings with a validated loop-injection/sign convention. Cover both return modes, both engineering channels, the silicon stuffing before eight-channel release, and the shared booster/reference loops. A cutoff or saturated operating point has no automatic stability pass; verify it by transient behavior. (S, A, B correlation)

**DYN-02 — Settling definition.** For an ordinary adjacent sweep step, the electronics shall enter its settled band within 1.0 ms of the actual DAC-output update and stay there through the last accepted sample. The bands are ±0.5 mV terminal voltage and ±0.05% of current full scale in the readout chain, relative to the corresponding settled electronics response. Use a static source/fast cell model to isolate electronics settling. For a relaxing real-cell model, additionally report physical cell drift over the window; never hide it by calling the electronics unstable or declaring equilibrium. (S, B)

**DYN-03 — Transient limits.** During normal attainable transitions, the selected cell shall remain within the interval between old and new terminal targets expanded by 20 mV, with an absolute reverse-voltage floor of −20 mV. For a return-path transition at a fixed attainable target, peak terminal deviation shall be ≤20 mV and shall settle to within 1 mV of the pre-transition value within 1 ms. These are provisional disturbance limits, not measured coupon damage thresholds; stricter cell limits override them. (S, B)

**DYN-04 — Other-channel disturbance.** Any selected-channel DAC step, return transition, ADC/mux activity, or 0↔17 mA tandem load change shall disturb another channel's remote Kelvin voltage by ≤5 mV peak and ≤1 mV from 1 ms onward, while that victim channel is in an attainable hold state. Repeat with 0↔20 mA for electronics full-scale qualification. Apply the step both on and off and observe for at least 10 ms. Measure victim voltage and reported current as well as VCOMP/VBIAS. All accepted victim samples must satisfy ACC-01/02. (S, B)

**ACQ-01 — Standard fast curve.** Acquire 60 points in ≤100 ms, from the first DAC update through the last conversion. The starting upper voltage is a stored, previously established attainable endpoint between +5 mV and the stated cell maximum. Position and settle there before the timed curve. Use 59 evenly spaced commands from that endpoint down to the near-zero endpoint, terminating with a final command of 0.0 V (the former −10 mV negative command is removed per Proposal P1). Nominal spacing in time is 100/60 ms (approximately 1.6667 ms). If the available voltage is below a requested point, preserve the observation and flag it; do not silently substitute the command as measured voltage. A low-light curve may be incomplete. (S, F, B)

**ACQ-02 — Sampling schedule.** Baseline timing per point: DAC update at t=0; first accepted simultaneous voltage/current conversion at 1.2 ms; subsequent conversions at 1.3, 1.4, and 1.5 ms. Report the arithmetic average of those four pairs, retaining raw codes for engineering tests. The mux remains on that cell during the curve. Establish mux selection before the first accepted sample. A changed sampling scheme must pass the same noise, timing, and accuracy requirements and be recorded with the data. (S, F, B)

**ACQ-03 — Complete analog readout.** Simulate mux charge injection/leakage, driver output impedance and stability, RC filters, ADC acquisition/kickback, reference charge demand, and DAC update glitches. Include worst channel-to-channel signal steps and calibration-channel selection. Budget ≤0.25 ADC LSB residual acquisition error at the sampling instant for a full-range mux step; 1 LSB is actual VREF/65536. Quantization, INL, and noise remain separate budget terms. The ADS8866 input is switched-capacitor and needs a driver/filter assessment. [ADS8866 datasheet](https://www.ti.com/lit/ds/symlink/ads8866.pdf). (S, A, B)

**ACQ-04 — Timing alignment.** Both ADCs share a trigger; total effective voltage/current sample-time mismatch shall be ≤1 µs, including converter aperture differences and routing. Include mismatched analog filter delays in the dynamic error analysis. Firmware shall meet data-sheet timing with ≥20% margin where a finite minimum/maximum timing window permits it. (A, F, B)

**ACQ-05 — Campaign and return.** In the fast-operation envelope, from an already conditioned hold, allow ≤10 ms to position at the first target and select/settle the sweep return, ≤100 ms for acquisition, and ≤10 ms to restore the prior hold target and return path. Eight cells plus calibration-channel checks shall complete within 2 s. Initial conditioning and endpoint discovery are excluded and separately timestamped. Outside the fast-operation envelope, record the longer positioning/return time, apply REG-03, and flag the campaign timing as outside qualification; never publish a falsely complete 2 s campaign. Recovery to a hold target need not meet the adjacent-step 1 ms limit. (S, F, B)

**ACQ-06 — Endpoint interpretation.** Do not introduce an open-circuit dwell to change return paths. Report Isc from the lowest measured points using a short linear extrapolation to 0.0 V, with the fitting method, fit residual, extrapolation distance, and uncertainty recorded (replacing the former requirement for samples bracketing zero). The final point actual terminal voltage shall be between 0.0 and +3.0 mV at stated maximum current. A highest-voltage point with small current is a loaded near-Voc observation unless a separately qualified open-circuit method establishes Voc and its loading error. Record Pmax as the maximum sampled V×I and label any interpolation; sampled Pmax is not automatically the continuous-curve maximum. (A, F, B)

**ACQ-07 — Scientific protocol.** Label the standard measurement a fast dynamic IV curve. Record hold target, actual pre-sweep hold duration, direction, point schedule, cell temperature if available, illumination proxy if available, and reset/open-circuit history. Initial planning hold duration is ≥2 s, but this does not assert ionic equilibrium. Before interpreting curves as comparable cell performance, measure forward/reverse and scan-rate dependence on actual coupons. A steady-state efficiency claim requires a separate characterized protocol. Perovskite current can depend on voltage history and scan rate. [Experimental study](https://pubs.rsc.org/en/content/articlehtml/2014/ee/c4ee02465f). (F, B)

**ACQ-08 — Maximum power point tracking (MPPT).** Between IV sweeps, each non-swept illuminated cell shall be held at its maximum power point using an active tracking algorithm to minimize perovskite degradation:
- **Voltage step size:** Setpoint adjustments shall be 5 mV for perovskite channels (operational range 4–6 mV) and 20 mV for tandem channels (operational range 15–25 mV). Each step shall settle within the DYN-02 band (±0.5 mV terminal voltage, ±0.05% of current full scale) before measurement.
- **Adaptive update rate:** In steady illumination, the baseline update interval shall be 1.0 s per cell (range 1.0–2.0 s). When the relative current change between consecutive updates exceeds 5% (|ΔI|/I ≥ 0.05, indicating spacecraft tumbling, penumbra entry/exit, or albedo shifts), the channel shall switch to fast tracking mode with an update interval of 100 ms per cell. Fast mode reverts to baseline after a dwell of 5 stable samples.
- **Tracking algorithm:** Flight firmware shall implement Dual-Rate Adaptive Perturb & Observe (P&O) with irradiance change detection, or Incremental Conductance (IncCond) with deadband setpoint freezing, to prevent tracking divergence during rapid orbital illumination ramps. Classical fixed-step P&O is prohibited on dynamic orbits.
- **Readout scheduling:** Held-cell voltage and current shall be sampled at t_sample = t_step + 5 ms, providing 5× safety margin over DYN-02 settling (1.0 ms) while ensuring >95% unperturbed hold. Measurements shall be interleaved without disturbing an active sweep.
- **History records:** Calibrated hold voltage, current, and tracking state history shall be retained at a defined decimation for mission degradation analysis. (S, F, B)

## 7. Power, thermal behavior, and operating states

**PWR-01 — Normal consumption.** Total payload input power, including references, converter activity, bleed, isolation, and control logic on this board, shall be <50 mW in continuous hold and <100 mW averaged over a complete single-channel sweep at stated maximum current. These are total board limits, not incremental allowances. Eight-channel hold budget target is ≤30 mW to preserve sweep headroom. Exclude the separately powered OBC and cell-generated dissipation. Report both average power and peak input current. Test two-channel and eight-channel populations separately. (A, S, B)

**PWR-02 — Extended operation.** Normal operation permits only one sweep return at a time. Booster and load devices shall tolerate a continuous selected sweep at full-scale current without damage, even though firmware normally times out. Do not assume a 100 ms pulse excuses unsafe continuous dissipation. At maximum stated voltage/current, the tandem rectangular power bound is 88.4 mW; the electronics full-scale fixture bound is 120 mW. Use the actual VDS×ID trajectory and booster loss at maximum supply in thermal/SOA calculations, not the older 60 mW MPP estimate alone. (A, S, B)

**PWR-03 — Thermal design.** Check load MOSFET DC linear SOA at the actual gate drive and temperature, not only RDS(on) or threshold voltage. Junction estimates shall remain ≥20°C below absolute maximum at the extended ambient endpoints. Include shunt self-heating in accuracy. Flight thermal qualification shall use the actual mounting and vacuum thermal paths; an air-bench test is not that qualification. (A, I, B)

**STATE-01 — Reset and startup.** Hardware reset shall select DAC midscale and powered return switches to hold. Load gates shall default off while amplifier supply is invalid. Hardware gating or an equivalently verified mechanism shall prevent unsafe load activation during rail/reference startup. With stable supply, readiness shall be established within 100 ms through a specified startup delay and reference checks. Readiness does not imply cell conditioning. (I, S, F, B)

**STATE-02 — Sweep ownership.** The controller shall permit at most one active sweep request. A hardware timeout/interlock or independent supervisor shall end a stuck sweep within 250 ms without relying on the stalled acquisition task. On timeout, inhibit the selected load, restore its hold setpoint and return path, then re-enable only after safe initialization. Test duplicate requests, controller reset, communication loss, and a stuck-high GPIO. (I, S, F, B)

**STATE-03 — Data validity.** Each point shall carry channel/configuration ID, timestamp, DAC code, raw ADC codes or retrievable raw engineering data, calibrated V/I, and status. At minimum distinguish VALID, NOT_REGULATING, UNSETTLED, OVER_RANGE, REFERENCE_FAULT, CAL_INVALID, and ACQUISITION_FAULT. Detect tracking error with calibrated measured voltage versus command; never use the same agreement as an absolute accuracy check. Every invalid condition shall be attached to the first affected returned sample; a fault discovered later shall invalidate affected buffered samples. Refresh intended DAC state at intervals ≤1 s during normal controller operation. (F, B)

## 8. Shutdown and fault requirements

**SAFE-01 — Power removal and backfeed.** Provide an OBC-controlled load switch and off-state isolation for every externally driven digital input. Series damping resistors alone are not isolation. With all cells illuminated at their stated maximum voltages and each external input high/low in adverse combinations, the switched rail shall fall below 0.1 V within 250 ms after power removal and remain there. Define measurement at the switched rail, include all installed capacitance and leakage, and hold power off until this discharge condition is met before restarting. No partial powering or pin current outside selected-device limits is permitted. (A, S, B)

**SAFE-02 — Supply fault tests.** Test power ramps of 10 µs, 1 ms, 100 ms, and 1 s; brownouts to 0, 1, 2, and 2.7 V lasting 10 µs, 1 ms, and 100 ms; and light-before-power/power-before-light sequences. Outside the normal supply envelope, precision data may be invalid, but terminal reverse voltage shall remain ≥−20 mV with correct cell wiring and devices shall remain within electrical ratings. Above-target positive voltage up to available Voc is allowed when the load is safely off. (S, A, B)

**SAFE-03 — Wiring and component fault matrix.** Inject each open force lead, each open sense lead, an open cell, a shorted cell, one open tandem R2 resistor at a time, stuck return control, and two simultaneous sweep-return assertions. Require no component electrical overstress, no damage during a 250 ms detection/shutdown interval, remote terminal voltage ≥−20 mV for a correctly polarized connected cell, and no silently accepted measurement if the fault is observable. Define the detector and coverage for each fault; firmware plausibility checks cannot be credited with detecting every broken sense connection. Any undetectable fault needs an explicit safe-behavior analysis or circuit diagnostic. (S, A, F, B)

**SAFE-04 — Illumination transitions.** Test full-light to dark and dark to full-light with 1 µs, 1 ms, and 100 ms transitions in hold and sweep. Enforce the reverse-voltage floor, electrical ratings, data-validity rules, and REG-03 recovery. A real cell's changing Voc may make the previous positive command unattainable. (S, B)

**SAFE-05 — Fault scope.** Key and label connectors against reversed cells. Reverse connection is not a supported measurement mode; analyze its current paths before release and define an installation check and any required protection. Hard overvoltage, ESD qualification, radiation-induced latchup, and spacecraft bus surge qualification require mission-specific limits and are flight-release items. Do not claim them from nominal SPICE or a part's ESD rating. The load switch current limit/inrush behavior and fault-energy budget shall be selected and documented before engineering fabrication. (A, I, B)

## 9. SPICE model and numerical requirements

**SIM-01 — Circuit identity.** Testbenches shall instantiate a common implementation exported from, or automatically compared with, the released schematic. Check topology, component values, stuffing, pin mapping, supply connections, compensation, and DNP/ARM-link state. Maintain a documented mapping for each behavioral replacement. A KiCad export containing unresolved device placeholders is not a runnable verified implementation. Manual copied channels without an automated consistency check cannot satisfy release. (I, S)

**SIM-02 — Model manifest.** Record model source URL, version, hash, pin order, supported supply/temperature region, modeled effects, omitted effects, and any local edits. Use vendor models where valid and bounded behavioral/datasheet analysis for omitted behavior. Avoid adding an offset/noise source twice if the model already includes it. The installed INA190A4 model states that temperature effects are not modeled and performance may not match specifications below 5 V; its nominal 3.3 V result cannot establish accuracy. Use the selected-grade [INA190 datasheet](https://www.ti.com/lit/ds/symlink/ina190.pdf) for bounded gain, offset, drift, and common-mode limits. (I, A, S)

**SIM-03 — Cell model validation.** Validate model polarity, terminal-current KCL, IV monotonicity where physically expected, Voc, Isc, slope, and time-domain response independently of the tracer. Fitting assumed Voc/Isc and obtaining a plausible fill factor does not validate a coupon. Record measured fit residuals and the source conditions when data becomes available. Use artificial-source tests for rectangular electronics coverage and physically consistent cell models for illumination/IV claims. (S, B)

**SIM-04 — Required nonidealities.** Include board/harness impedance, effective capacitor values/ESR/ESL, independent and correlated resistor variations, input and switch leakage, amplifier/MOSFET parameter variation, gate charge, reference/supply impedance, and ADC/mux/DAC dynamics. For the return switch, use bounded resistance, leakage, capacitance, break-before-make time, and charge injection rather than ideal switches alone. Typical-only specifications need a justified envelope or bench characterization. [TS5A3159 datasheet](https://www.ti.com/lit/ds/symlink/ts5a3159.pdf). (A, S, B)

**SIM-05 — Surface leakage.** Budget at least ±1 nA unintended DC injection at each high-impedance amplifier input node, independently and in adverse combinations, in addition to IC bias currents. Also test resistive leakage to nearby supply/ground/analog nets; choose resistance values giving the allocated currents at worst voltage. The assembly process shall demonstrate the resulting bound at hot temperature. A clean nominal PCB model is insufficient. (S, A, B)

**SIM-06 — Numerical integrity.** Record simulator version/options, compatibility mode, temperature, initial conditions, maximum timestep, and tolerances. Establish a valid DC operating point for loop analysis and verify actual voltage/current rather than labeling it from command values. For the worst transient and stability cases, halve the maximum timestep and tighten tolerances by 10×; scalar pass/fail metrics shall change by <5% of their respective acceptance limits and classifications shall not change. Compare an alternate integration method on suspect ringing to check numerical damping. (S)

**SIM-07 — Trustworthy outcomes.** PASS requires all mandatory finite measurements, a valid operating point where required, and successful completion. Missing/stale files, parser failures, missing crossings, convergence problems, NaN values, timeouts, and incomplete simulations produce INVALID and block release. A no-crossing AC result requires separate analysis; it is never an automatic stable pass. Requirement failures produce FAIL and a nonzero runner exit status. Preserve unique per-run outputs, logs, waveforms, seed, hashes, and margin. Deliberately broken fixtures shall demonstrate that the runner reports failure. (S)

## 10. Verification campaign

**VER-01 — Deterministic coverage.** At minimum test supply minimum/nominal/maximum; ambient −15/25/65°C; nominal and maximum harness; capacitances from ENV-05; and adverse correlated passive/leakage/active-device corners. Cover zero (0.0 V command endpoint: 0.0 to +3.0 mV at stated maximum current), knee/MPP region, low-current near-Voc, minimum hold, and full-scale electronics fixture points. Run DC coverage across the range and adaptive extra points near loss of margin; three named operating points alone are insufficient. Run −40/+85°C separately for safe-operation requirements. (S, A)

**VER-02 — Statistical coverage.** After deterministic cases pass, run at least 500 reproducible randomized component instances per stuffing variant for DC/calibration/error coverage, and at least 100 dynamic instances per implemented variant selected to include adverse DC and stability margins. State each distribution, bound, and correlation. Use uniform bounded distributions as an explicit sensitivity assumption where no manufacturing distribution is known; do not call that a production-yield model. All tested instances shall pass; report minimum margins, failures, and seed. Sample count is not proof of a particular fabrication yield. (S)

**VER-03 — Coupled channels.** For the engineering board, run perovskite-sweeping/tandem-holding and tandem-sweeping/perovskite-holding, using actual shared reference/booster/supply circuits and PCB ground impedance. Exercise the complete acquisition schedule. Test quiet victim operating points at minimum hold, mid-curve, and near cutoff. A standalone VCOMP load step is subsystem evidence only. (S, B)

**VER-04 — Eight-channel scaling.** Before eight-channel fabrication, instantiate all eight analog channels, loading and readout banks with the planned population. Verify worst summed reference/bias loading, hold power, shared-return coupling, digital selection, and a complete campaign. Include silicon stuffing and changes needed for calibration mux inputs. Repeat the model/parasitic analysis for the eight-channel PCB. Two-channel passing results do not waive this requirement. (S, A, I)

Required test groups and principal traceability:

| Test group | Main requirements | Evidence |
| --- | --- | --- |
| T01 model and circuit audit | ARCH-01–07, SIM-01–05 | Part/model manifest, connectivity comparison, model unit checks |
| T02 DC/calibration/compliance | ENV-01–05, CAL-01–04, ACC-01–07, REG-01–03 | Per-instance coefficients, errors, compliance margins |
| T03 loops and transitions | DYN-01–04, REG-03, SIM-06 | Loop plots with crossings, transient windows and extrema |
| T04 acquisition and coupled channels | ACQ-01–08, DYN-04, VER-03 | Full sampled curves, victim traces, ADC timing and error |
| T05 power and protection | PWR-01–03, STATE-01–03, SAFE-01–05 | Power/thermal calculations, fault traces, firmware tests |
| T06 corners and reproducibility | VER-01–02, SIM-07 | Coverage manifest, seeds, logs, failure-injection results |
| T07 physical release | PCB-01–04 | ERC/DRC, pin/footprint audit, parasitic bounds, BOM |
| T08 hardware correlation | BENCH-01–03, ACQ-07 | Independent measurements, model residuals, coupon protocols |
| T09 scale and flight | VER-04, flight gate | Eight-channel campaign and mission qualification evidence |

The groups are implementation work to be completed. Their names do not assert that corresponding test decks already exist.

## 11. PCB and assembly requirements

**PCB-01 — Layout.** Use a four-layer board with continuous reference planes under sensitive analog circuitry. Route sweep-return current to the booster reservoir return without sharing sensitive voltage/reference paths. A net tie is a connectivity constraint, not proof of zero ground impedance. Bound shared impedance and inject it into the simulations. Place local decoupling, reference reservoirs, and feedback components close to their associated devices. (I, A, S)

**PCB-02 — Physical connectivity.** Audit exact symbol-to-package pin mapping for every active part and the physical orientation of each shunt. A two-terminal resistor using split force/sense PCB pads is not a true four-terminal component; include terminal/solder resistance and drift accordingly. Verify force current crosses the resistor and each sense pad samples its correct end. Net-tie copper must overlap its pads and be declared correctly to the CAD tool. Require zero unresolved ERC/DRC errors; justified waivers must identify the check and rationale. (I, B)

**PCB-03 — Testability.** Provide access to both remote Kelvin connections, load gates/sources, VMEAS/IMEAS, DAC setpoints, VBIAS, VCOMP, raw/ADC reference, switched supply, and conversion trigger. Provide removable supply/compliance links and compensation alternatives for bring-up. Clearly identify required ARM links and DNPs in the production stuffing. An unpopulated gate link is not an operational channel. (I)

**PCB-04 — Assembly.** Specify cleaning and inspection sufficient for SIM-05, preserve leakage-sensitive clearances, and assess any coating for leakage/capacitance changes. Probe loading shall be recorded during bench correlation. Before assembly, freeze actual BOM, tolerances, capacitor dielectric/effective values, footprint drawings, polarity markings, stackup, and fabrication/assembly files. Rerun electrical qualification if a substitution changes a bounded parameter. (I, B)

## 12. First-board correlation and acceptance

**BENCH-01 — Bring-up order.** With current-limited supply, verify power-off isolation and rails first, then references, ADC/mux readings, voltage/current calibration with external fixtures, one-channel hold/sweep, and finally coupled operation. Use the same timing and stimuli as the simulation. Read the zero-command endpoint (0.0 to +3.0 mV) with an independent meter at the remote terminals. Observe transients with probes whose loading is accounted for. (B)

**BENCH-02 — Correlation.** Measure DC errors, supply current, VCOMP load-on/off response, return switching, gate behavior, settling, sample noise, and held-channel disturbance at nominal and normal-envelope endpoints. Measured behavior shall meet the hardware limits and lie inside the predeclared simulation/model uncertainty envelopes. Any unexplained discrepancy shall update the model or budget and trigger affected reruns, even if one board passes. Characterize at least three assembled engineering boards before treating the model as correlated for the next design; three boards do not establish production yield. (B, S)

**BENCH-03 — Actual cells.** Measure harness resistance/parasitics, cell IV slopes, light-step and voltage-step responses, and recovery after an open-circuit interval. Compare tracer and Keithley measurements using matched illumination, temperature, preconditioning, direction, and sampling protocol. Report protocol differences separately from instrument error. Establish whether the standard fast curve is repeatable for the coupons; adjust or add a slow mode if needed through a documented revision. (B)

## 13. Release gates and present evidence

### Gate A — Authorize two-channel engineering fabrication

Required before release:

1. The two-channel requirements applicable to S/A/I are PASS, including the 25% accuracy reserve, integrated sampling/crosstalk, corner coverage, fault analysis, and consistent schematic/simulation implementation.
2. Candidate parts and footprints are frozen; no unresolved electrical rule, layout, pin-map, or model-validity problem remains.
3. Every provisional envelope is listed in a release assumptions register with its bound, basis, verification owner, and effect if exceeded. Coupon/harness measurements shall either support the bound or the release shall explicitly be limited to an engineering experiment within that assumed envelope. It shall not claim demonstrated coupon prediction.
4. Firmware-dependent protection and acquisition behavior have executable test evidence or a verified hardware/bench-controller implementation for first-board use. Missing safety logic cannot be replaced by a sentence in this document.
5. A bench test plan and suitable calibration instruments/fixtures are identified. Requirements requiring hardware are marked NOT YET TESTED, not PASS.

Passing Gate A means the design is justified for engineering fabrication under its recorded assumptions. It does not certify flight operation or prove every real coupon fits the models.

### Gate B — Accept the engineering design and authorize eight-channel development

BENCH-01–03 pass; discrepancies are reconciled; calibration and acquisition firmware produce the defined data; source/harness models are updated from measurements. Any relaxed timing, accuracy, power, or disturbance requirement is a documented revision, not an undocumented test exception.

### Gate C — Release eight-channel hardware and flight configuration

VER-04 and all applicable requirements pass on the actual eight-channel design. Before flight, approve actual spacecraft supply/transient/temperature interfaces, thermal-vacuum behavior, radiation/TID/SEE strategy, ESD/EMC, vibration/mechanical/environmental requirements, materials/coating, connector/harness definition, and fault recovery. These mission qualifications require separate evidence; SPICE alone cannot satisfy them.

### Current evidence

Current evidence and open findings are summarized in [verification](verification.md). Test execution verdicts do not automatically establish requirement compliance. No requirement is PASS solely because this specification exists.

## 14. Document history and revision changelog

| Revision | Date | Status / Author | Summary of changes |
| :--- | :--- | :--- | :--- |
| 1.0 | 22 October 2026 | Baseline Release | Initial formal specification establishing independent 4-wire channels, VBIAS/VCOMP topology, ACC-01–07 accuracy limits, DYN-01–04 dynamics, ACQ-01–07 protocols, and Gate A–C release criteria. |
| 2.0 | 27 October 2026 | Package E3 Revision | Formalized accepted proposals and engineering decisions:<br>• **Proposal P1 (Accepted 25 Oct 2026):** Sweep endpoint modified to 0.0 V command with terminal voltage 0.0 to +3.0 mV at stated maximum current (ACC-04). Removed negative (−10 mV) command requirement; electronics test ranges start at 0.0 V (Table 2.1, ENV-01, CAL-02, REG-02, VER-01, BENCH-01). ACQ-06 updated to report Isc from short linear extrapolation to 0.0 V with uncertainty. Reverse-voltage floor remains −20 mV (DYN-03).<br>• **Proposal P2 (Working Assumption):** REG-01 updated to qualify powered hold from 50% of present Voc up to attainable voltage at 1–100% photocurrent; lower voltages report NOT_REGULATING; historical +100 mV point retained as informational.<br>• **Proposal P3 (MPPT):** Added ACQ-08 formalizing MPPT requirements incorporating Package D4 prototype recommendations: 5 mV step (perovskite), 20 mV step (tandem), 1.0 s baseline interval, 100 ms fast mode on >5% current change, Dual-Rate Adaptive P&O or Incremental Conductance algorithm.<br>• **Proposal P8 (DYN-01 Clarification):** Clarified DYN-01 loop crossover scope to distinguish channel voltage servo loops (target ≤1 kHz) from compliance booster complete-loop requirements (crossover ≤500 kHz, nominal PM ≥60°, corner PM ≥45°, GM ≥10 dB) based on Package C3 analysis. |
