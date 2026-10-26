# Specification revision proposal

**Date:** 24 October 2026

**Status:** Draft for review. The [specification](specification.md) remains authoritative until a change below is accepted and written into it. Numbers marked *placeholder* are engineering starting points to be replaced by science-team or mission inputs.

## Mission goals

As stated by the project lead, these goals are the basis for every proposal below:

1. Produce high-precision IV sweeps of each cell in about 100 ms.
2. Hold each cell at a voltage between sweeps and track its maximum power point (MPPT), to minimize perovskite degradation.
3. Use little power. The payload allocation is not final; about 50 mW is expected. The bus offers 3.3 V, 5 V, and 12 V, each up to 10 W.
4. Be resilient to space conditions.
5. Produce data suitable for the NREL collaboration. Precision serves mainly to detect degradation over the mission (relative change). Existing devices measure Isc with the lowest point near +3 mV; true negative voltage is not needed.

Requirements that cannot be traced to one of these goals, or to safety and verification credibility, are candidates for removal or relaxation.

## How the current design serves these goals

Each channel's servo amplifier drives a load MOSFET so the cell sits at a commanded voltage. A shunt and current amplifier measure current, and a separate differential amplifier measures voltage at the cell terminals (four-wire sensing).

The cell's negative terminal sits on VCOMP, a 0.25 V rail held by the compliance booster (an op-amp and transistor regulator). During a sweep, return switches connect the MOSFET to true ground. The offset then lets the cell reach about 0 V even though the shunt, harness, switch, and MOSFET drop voltage at full current. During hold, the MOSFET returns to VCOMP, so cell current circulates locally and draws almost no supply power.

At full-scale current and maximum harness resistance, the force path drops roughly 15 mV (perovskite) to 35 mV (tandem), before any switch or degeneration resistor. A near-zero endpoint is therefore impossible without some compliance below the cell's negative terminal. **The VCOMP offset and booster remain necessary under these proposals.**

## Proposals

### P1 — Near-zero sweep endpoint instead of 0 and −10 mV

**Current:** ACQ-01 ends with 58 points down to +5 mV, followed by commands of 0 and −10 mV. ACC-04 requires ±5 mV at both. REG-02 and the electronics ranges start at −10 mV.

**Proposed:**
- The final command is 0 V, and the actual terminal voltage there shall be between 0 and +3 mV at stated maximum current, matching the existing devices.
- No negative command is required. The electronics ranges start at 0 V.
- ACQ-06 reports Isc from the lowest measured points, using a recorded short extrapolation to 0 V and its uncertainty instead of points bracketing zero.
- The −20 mV reverse-voltage safety floor is unchanged.

**Why:** This matches current practice and the stated data need, and removes a point that no goal requires.

**Consequence:** The booster and return switches remain. The sweep compliance budget gains about 10 mV of reserve, which helps the channel candidates. Accuracy at the final point is still governed by ACC-01/02.

**Decision (25 October 2026):** The project lead accepts Isc by extrapolation from the near-zero points. P1 is the working assumption for screening. NREL may still specify the fitting method.

### P2 — Hold requirement centered on the maximum power point

**Current:** REG-01 qualifies hold from +100 mV up, at 1–100% of stated maximum photocurrent. Holding at 100 mV under full light is close to short circuit and demands the most force-path headroom.

**Proposed:**
- Qualify powered hold from 50% of the cell's present open-circuit voltage up to the attainable voltage, at 1–100% of stated maximum photocurrent.
- Lower hold voltages are allowed where headroom permits but are not qualified; tracking failure reports NOT_REGULATING.

**Why:** MPPT holds sit near the maximum power point, typically 75–85% of open-circuit voltage. Under full light that is roughly 0.9 V for the perovskite cells and several volts for the tandem (estimates), far above the 10–150 mV of path drops.

**Consequence:** The source-degenerated channel candidate (see [iteration evidence](iteration-evidence.md)) failed mainly on +100 mV hold at full current, so it re-enters as a viable direction. Its remaining issues still apply:
- large command steps
- 1 µF source capacitance
- slow convergence at full-current sweep endpoints (about 0.2 s for tandem at 20 mA, too slow for a 100 ms sweep)
- no valid DYN-01 stability evidence

**Open:** The sink cannot hold a positive voltage in darkness (eclipse). The science team should state the preferred dark state, for example zero current or open circuit, and the reacquisition behavior when light returns.

### P3 — New requirement: maximum power point tracking

The current specification has hold setpoints but no MPPT requirement. Proposed requirement:

- **Measurement of held cells.** Each held cell's calibrated voltage and current shall be measurable during hold. The schedule must not disturb a sweep in progress; the readout mux currently stays on the swept cell for the whole curve, so held-cell readings occur between sweeps or in a defined interleave.
- **Perturbation.** Firmware adjusts each held cell's setpoint by small steps, *placeholder* ≤10 mV. Each step settles within the DYN-02 band before it is used.
- **Adaptive update rate.** Baseline interval *placeholder* ≤1 s per cell. When measured current changes by more than a threshold between updates, a fast mode updates at *placeholder* ≤100 ms per cell. Tumbling, eclipse entry and exit, and shadowing are the expected causes; the threshold is *placeholder* 5%.
- **Rationale for modest rates.** The maximum-power voltage moves only about 50–100 mV per tenfold change in light for typical cells (estimate). Temperature moves it slowly. Holding a slightly stale voltage therefore costs little power and keeps the cell near its maximum-power bias, which is the degradation-relevant condition. Current changes much faster and serves as the illumination proxy.
- **Records.** Retain hold voltage and current history at a defined decimation, because the bias history matters for interpreting perovskite degradation.

**Consequence:** This is mostly firmware. Its hardware demand is held-cell readout access and small-step settling, which the existing channel already needs.

**Open:** Attitude and tumble profile; whether the bus can supply sun-sensor or attitude data as an illumination input; the retained-data rate.

### P4 — Precision anchored on relative stability

**Current:** ACC-01 to ACC-07 define absolute error against ideal terminal truth, with one calibration at 25 °C retained across corners (CAL-01 to CAL-04).

**Proposed:**
- Keep ACC-01 to ACC-04 as engineering accuracy targets; they are reasonable, and the verification framework is built around them.
- Add a primary science requirement on stability:
  - Short-term repeatability of Pmax, Voc, Isc, and fill factor over consecutive sweeps of a stable source, *placeholder* ≤0.1% (1σ).
  - Electronics drift over the mission, *placeholder* ≤0.5% in Pmax, after in-flight correction.
- Add an **in-flight reference check**: each campaign measures one or more stable on-board references, such as a precision reference resistor load and an independent voltage reference. Electronics drift from temperature, radiation, and aging can then be separated from cell degradation. The existing VBIAS/VCOMP/half-reference health readings (CAL-03) are derived from the same references and cannot establish independent gain stability.

**Why:** The science signal is a change over time. Unless electronics drift is tracked, it is indistinguishable from degradation.

**Consequence:** A small addition to the calibration mux path (reference load and switch), plus firmware, and an explicit drift budget for the radiation and temperature envelope.

**Open:** NREL to state the smallest change in Pmax, Voc, Isc, or fill factor they need to resolve and over what period, and whether pre-flight absolute agreement with their laboratory measurements is required (BENCH-03 already covers comparison).

### P5 — Sweep timing as a science parameter

**Current:** ACQ-01 sets 60 points in ≤100 ms, about 1.67 ms per point, which drives the 1 ms electronics settling limit (DYN-02) and the 1.2–1.5 ms sampling schedule (ACQ-02).

**Proposed:**
- Keep 60 points in 100 ms as the baseline.
- Record point count, scan rate, and direction as science-team parameters rather than fixed electronics constants. Perovskite curves depend on scan rate and direction (ACQ-07).
- Fewer points per sweep would relax settling directly; for example, 40 points allow about 2.5 ms per point.

**Open:** NREL preference for point count, scan rate, direction, and forward/reverse pairs.

### P6 — Power allocation made explicit

**Current:** PWR-01 sets <50 mW total in continuous hold and <100 mW averaged over a single-channel sweep.

**Proposed:**
- Retain these limits as consistent with the expected ~50 mW allocation.
- Add a mission-average requirement based on a sweep cadence (*placeholder*: one eight-cell campaign every 5 minutes).
- Keep 3.3 V as the main supply. The booster supplies sweep current linearly from its input rail, so 5 V would cost about 50% more sweep power.
- 5 V may be used for low-current parts where it improves model or datasheet validity at negligible power. An example to evaluate: the INA190, whose vendor model cautions about behavior below 5 V. Its supply current is tens of microamperes.

**Open:** The actual allocation and sweep cadence.

### P7 — Space-resilience design rules brought forward

**Current:** Radiation, latch-up, and other flight items are deferred to Gate C (SAFE-05). Parts and topology are being selected now.

**Proposed:** Add design-level requirements before Gate A:
- **Latch-up protection.** Payload power passes through a current-limited switch that detects latch-up overcurrent and power-cycles the payload, unless the spacecraft power system already provides this.
- **Independent watchdog.** Extend STATE-02's sweep supervisor to whole-payload recovery.
- **Protected storage.** Store calibration and configuration with integrity checks and redundancy. CAL-03 already requires integrity checks.
- **Part records.** Record radiation and latch-up data or flight heritage for each active part. Prefer parts with such data where alternatives are otherwise equal.
- **Radiation drift in the budget.** Include radiation-induced offset and gain drift in the P4 drift budget, bounded until mission analysis provides dose levels.
- **Mission placeholder.** Low Earth orbit, 1–2 year mission. Total-dose and single-event levels come from mission analysis.

**Why:** These choices affect the schematic now and are expensive to retrofit.

**Open:** Orbit, mission duration, shielding, and the spacecraft power system's protection features.

### P8 — Clarify DYN-01 loop crossover scope: separate channel servo bandwidth from compliance booster bandwidth

**Current:** DYN-01 states: "Design target crossover is ≤1 kHz; exceeding it requires a documented analysis of amplifier switching/noise and a specification revision."

**Proposed:**
- Clarify that the ≤1 kHz crossover design target applies specifically to the channel voltage servo loops, where external coupon capacitance (up to 1 µF) and dynamic source resistance govern stability.
- Formally define the stability and bandwidth requirements for local power rail and compliance booster loops (e.g. VCOMP):
  - Loop crossover ≤500 kHz (actual candidate complete-loop is 19.3–358.7 kHz).
  - Nominal phase margin ≥60° (actual candidate complete-loop is 66.4° at 0 mA, 84.6° at 25 mA).
  - Worst-case corner phase margin ≥45° (actual candidate complete-loop is ≥54.0° across 556 corners).
  - Gain margin ≥10 dB (actual candidate complete-loop is ≥44.0 dB across 556 corners).

**Why:**
1. Maintaining power rail stiffness during 1–10 µs return-switch transitions requires a loop bandwidth well above 1 kHz. A 1 kHz loop has response time ~1 ms, resulting in open-loop charge droop >200 mV and a persistent 7.35 mV residual error at 1 ms that fails DYN-03.
2. The booster complete-loop operates at 19.3–358.7 kHz across load conditions with robust phase and gain margins.
3. The booster loop is separated from the channel voltage servo loop (~580 Hz) by >1.5 to 2.8 decades, guaranteeing total dynamic decoupling with zero stability degradation.
4. High-frequency noise reaching the cells is negligible (<5 µV rms, <2% of ACC-05 allowance) and is further attenuated by >80 dB difference-amplifier CMRR.
5. The OPA2310 op-amp has >8× gain-bandwidth headroom (GBW = 3 MHz).

**Consequence:** The booster's complete-loop bandwidth of 19–359 kHz is formally recognized as compliant under DYN-01 without requiring circuit slowdown that would induce rail droop. Supporting evidence is documented in `docs/notes/booster_crossover_analysis.md` and `simulation/diagnostics/booster_crossover.py`.

## Kept unchanged

The following still trace directly to the goals and are retained:
- independent four-wire channels
- separate VBIAS and VCOMP
- local-circulation hold, for low power
- one sweep return at a time
- break-before-make switching
- the simulation validity rules SIM-01 to SIM-07
- the release gates

The 4/2/2 population, including two silicon channels, is retained pending confirmation.

## Effect on current work

- **Channel:** With P1 and P2, the source-degenerated candidate becomes the leading direction, not a rejected one. The next screens should target the revised envelope: holds near the maximum power point across light levels; sweep endpoints at 0 V with ≤3 mV at full current within the per-point time; large steps; and source capacitance up to 1 µF. A valid DYN-01 loop measurement is still needed.
- **Booster:** It is still required. Its load-release fix (for example, a sink transistor) and complete-loop crossover remain open. P1 slightly reduces its compliance demand.
- **Verification framework:** The [validity gaps](verification.md#evidence-validity-gaps) apply regardless of these proposals. The standard screening matrix should use the revised envelope once it is accepted.

## Decisions requested

**From NREL or the science team:**
1. Is a particular Isc fitting method preferred? Extrapolation itself is accepted.
2. What is the smallest degradation change to resolve, and over what period?
3. What point count, scan rate, and scan direction should sweeps use?
4. What should held cells do in darkness?

**From the mission or bus team:**
5. What is the power allocation, and what sweep cadence is expected?
6. What are the orbit, mission duration, and tumble or attitude profile?
7. Does the spacecraft power system provide latch-up protection?

**From the project lead:**
8. Accept or modify P1–P8.
9. Confirm the 4/2/2 population, including silicon channels.
