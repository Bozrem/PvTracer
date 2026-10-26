# Iteration plan — 25 October 2026

**Status:** Active work plan. It replaces the earlier [reviewed iteration plan](iteration-plan.md) for new work; that file remains the record of the 23 October iteration.

**Audience:** Agents assigned individual work packages. Each package is meant to be self-contained; read the shared context and rules first.

## Shared context

Read these before starting any package:

- [Specification](specification.md): authoritative requirements.
- [Specification revision proposal](spec-revision-proposal.md): draft changes and the working assumptions below.
- [Iteration evidence](iteration-evidence.md), especially *Independent review of later candidates*: what the current candidates do and do not demonstrate.
- [Verification status](verification.md): evidence validity gaps, the candidate adoption workflow, and open design decisions.
- [simulation/SCREENING.md](../simulation/SCREENING.md) and [simulation/CONTRACT.md](../simulation/CONTRACT.md): the screening framework and case runner.

The independent review's scripts, decks, and summaries are preserved locally (Git-ignored) in `simulation/runs/independent_review_2026-10-24/`. Useful starting points:

- **Booster:** `booster_recheck/lib.py`, `m_inject.py` (dual injection), `m_corners.py`, and `m_tran.py`.
- **Channel:** `channel_recheck/common.py`, `direct.py`, and the `ac/` directory.

These are unreviewed scratch code; treat them as references, not as tested tools.

The current state in one paragraph:

- **Channel:** the baseline oscillates. A source-degenerated candidate (30 Ω perovskite / 5 Ω tandem) fixes the oscillation but exists only in run archives. It is unproven for large steps, 1 µF sources, full-current sweep endpoints, and stability.
- **Booster:** the baseline is unstable. A dual-feedback candidate is stable across corners, but recovers too slowly on load release at 20–25 mA, and its loop crossover is far above the 1 kHz target.
- **Scoring:** several scripts score optimistically.
- **Design:** nothing is adopted into the schematic.

## Working assumptions

Until the specification is revised, screen against these assumptions and label results accordingly. Also report the current-specification result wherever the two differ, so nothing is hidden.

- **Sweep endpoint (proposal P1, accepted 25 October).**
  - The final command is 0 V, and the actual terminal voltage there must be between 0 and +3 mV at the stated maximum current.
  - No negative command is required.
  - Isc comes from a short extrapolation of the lowest points.
- **Hold (proposal P2).** Hold is qualified from 50% of the present open-circuit voltage up to the attainable voltage, at 1–100% light. The old REG-01 +100 mV full-current point is recorded as informational.
- **Timing.** Adjacent sweep steps settle within 1 ms (DYN-02). Positioning to the first point and returning to hold each get 10 ms (ACQ-05). Large steps are therefore scored against 10 ms, not 1 ms.

  Adjacent steps are about 21 mV for perovskite (1.2 V over 58 steps) and up to about 90 mV for tandem (5.2 V over 58 steps).
- **Envelope.** Use the specification's envelope, not ad hoc values:
  - supply 3.135–3.465 V (ENV-02)
  - ambient −15/25/65 °C (ENV-03)
  - harness 0/0.6/1.2 Ω (ENV-04)
  - capacitance from ENV-05
- **Placeholders.** Values marked *placeholder* in the proposal are used as written and labeled as placeholders in results.

## Rules for every package

1. **Protected files.** Do not edit vendor model files. Do not edit `simulation/circuits/channel.cir`, `simulation/circuits/booster.cir`, `simulation/config/channels.json`, or anything under `hardware/` except in package E2, which requires project-lead approval.
2. **Candidates are source files.** Candidate circuits live in `simulation/circuits/candidates/`, and experiments select them explicitly. Never swap a tracked circuit to run a candidate.
3. **Report every verdict.** Report PASS, FAIL, and INVALID with equal prominence; timeouts and convergence failures are INVALID. Never loosen a limit to obtain a pass. Limits come from the shared table once package A2 exists.
4. **Evidence standard.** A result counts only with committed source, a reproducible command, and a retained archive under `simulation/runs/`. Results reach `docs/iteration-evidence.md` only after an independent rerun by a different agent.
5. **Tests.** Keep `python3 -m unittest discover -s simulation/tests` passing. Every new metric or tool needs analytical fixtures, malformed-input tests, and a deliberately failing case that it must catch (SIM-07).
6. **Run hygiene.** Keep simulations bounded (60–120 s typical). Record simulator options, and apply SIM-06 timestep and tolerance checks to the worst case of any result you report.

## Track A — Testing infrastructure

These packages come first. Package A1 blocks most circuit work, and A2 and A3 block any booster claim.

### A1 — Candidate-circuit selection in screening

**Goal:** Run any candidate circuit through the screening framework without touching tracked files.

**Tasks:**
- Add an optional experiment field naming the channel circuit, as a path relative to `simulation/`, defaulting to `circuits/channel.cir`. Snapshot and hash the selected circuit in the run archive.
- Let candidate-specific subcircuit parameters (for example `R_SOURCE`, `C_PLUS`) be accepted and validated. Derive the allowed keys from the selected subcircuit's `PARAMS:` line, or from an explicit declaration in the candidate file.
- Keep the nominal decoder coefficients frozen and independent of the selected circuit.
- Tests:
  - The default behavior is byte-identical to today.
  - Selecting a candidate changes the rendered deck.
  - A missing circuit is INVALID.
  - A parameter the circuit does not accept is rejected.
- Update `SCREENING.md`.

**Done when:** An experiment selecting a candidate file runs end to end, and its archive identifies the circuit by hash.

### A2 — Shared acceptance-limits table

**Goal:** A single source of truth for limits, so scripts stop hand-typing them.

**Tasks:**
- Create one module or JSON table keyed by requirement ID. It should contain:
  - ACC-01 to ACC-04 formulas, ACC-07 75% scaling, and per-channel full-scale currents
  - DYN-01 phase margin (60° nominal, 45° corner), 10 dB gain margin, and 1 kHz crossover target
  - DYN-02 bands (±0.5 mV terminal, ±0.05% of current full scale) and 1 ms
  - DYN-03 limits (20 mV peak, 1 mV at 1 ms, −20 mV floor)
  - DYN-04 limits (5 mV peak, 1 mV from 1 ms)
  - PWR-01 limits
  - the working-assumption limits above, flagged as proposal-derived
- Provide a helper that fills experiment `limits` from the table, and migrate the existing P/T experiments to it.
- Write tests that pin each value with a comment citing its requirement ID.

**Done when:** No diagnostic or experiment defines an acceptance number that is not in the table.

### A3 — Repair the booster qualification diagnostic

**Context:** `simulation/diagnostics/booster_qualification.py` scored the 47 nF variant PASS with a 7.15 mV release residual. It counts a missing gain-margin crossing as 999 dB and quotes the outer loop instead of the complete loop.

**Tasks:**
- Take thresholds from A2.
- Score both load application and load release:
  - peak deviation
  - deviation at 1 ms
  - time to enter ±1 mV
- Make the complete loop (broken at the op-amp input) the primary stability result, and report the outer loop as a diagnostic only.
- Report every unity crossing.
- Apply SIM-07 outcomes: a missing crossing is INVALID, never a pass.
- Include the candidate `.cir` file rather than an inline copy. Investigate why the included file aborts at the 25 mA release, and record the fix or the remaining limitation.
- Add the corner sweep: supply, temperature, BJT gain, load-capacitor value/ESR, and R2/RFB/C6 tolerances.
- Add a regression test that the original `booster.cir` FAILs at tight tolerances. Update `simulation/tests/test_booster_qualification.py` to match.

**Done when:**
- The script reproduces the independent review's numbers: complete-loop 66.4° at 0 mA, and a release residual of +2.3 mV at 1 ms at 25 mA.
- It reports the candidate as FAIL on release.
- It passes the 17 mA case.

### A4 — Valid loop-gain measurement for the channels (DYN-01)

**Context:** No valid channel stability evidence exists. Plain `.op` does not converge. Single injection at the gate showed loop gain above unity again from about 135 kHz to 21 MHz, which is probably an injection artifact.

**Tasks:**
- Establish an operating point: run a transient to a settled hold, then seed `.nodeset`/`.ic` from its final node values, or use another documented method.
- Gate the analysis on bias validity: VMEAS, servo output, and gate must be consistent with the commanded terminal voltage and not railed.
- Implement dual (voltage plus current) injection, Middlebrook/Tian, and validate it on:
  - an analytical fixture
  - the booster, where single and dual injection agree within 0.08%
- Report all crossings, phase margin, gain margin, and crossover, using the measurement conventions in `CONTRACT.md` (`phase_margin`, `crossover`).
- Determine whether the high-frequency region persists under dual injection.

**Done when:** A channel loop measurement either PASSes or FAILs with a validated method, or is INVALID with a specific identified cause. Run it for the baseline, at least for diagnosis, and for the source-degenerated candidate.

### A5 — DYN-02 settling metric and step protocols

**Context:** The screening settling metric is command-based. The nominal experiments use 10 ms ramps, so they cannot test a 1 ms limit.

**Tasks:**
- Add a settling metric measured against the settled electronics response: terminal voltage ±0.5 mV, and current readout ±0.05% of full scale, relative to the late-window value.
- Keep command-based tracking as a separate metric.
- Add step-protocol experiments: transitions of 1–10 µs, matching DAC update behavior.
- Write tests on analytical waveforms, including a response that settles to the wrong value (which must pass DYN-02 but fail tracking).

**Done when:** The step experiments report DYN-02 and tracking as separate verdicts.

### A6 — Isc extrapolation metric

**Context:** The current `isc_a` metric requires a zero-voltage bracket and refuses extrapolation. P1 replaces that.

**Tasks:**
- Implement a metric that fits the lowest points and extrapolates to 0 V. Use a linear fit over points below a declared voltage bound or the last *k* points, both declared in the experiment.
- Report fit residual, extrapolation distance, and an uncertainty estimate. Compare against terminal truth and the source's analytic Isc.
- INVALID cases: too few points, a non-monotonic segment, or extrapolation beyond a declared distance.
- Add a companion check that the final point's actual terminal voltage is between 0 and +3 mV.
- Continue to reject Isc acceptance for nonzero source capacitance, unless a documented dynamic method is added.

**Done when:** The metric passes on an ideal adapter, fails on a deliberate offset fault, and is INVALID on a too-short curve.

### A7 — Physically shaped cell source

**Context:** The screening harness only offers a linear Norton source, whose maximum power point is at half the open-circuit voltage. That is unrealistic for MPP-centered holds. `simulation/subcircuits/pv_cell.cir` has single-diode cells.

**Tasks:**
- Add an optional single-diode source to the experiment schema: Iph, Voc or diode parameters, Rs, Rsh, and C.
- Validate it per SIM-03: KCL, Voc, Isc, monotonic I–V, and polarity.
- Report the analytic maximum power point for reference.
- Keep the Norton source as the default.

**Done when:** MPP-hold experiments can use a cell whose MPP sits at realistic fractions of its open-circuit voltage.

### A8 — Standard screening matrix runner

**Depends on:** A1, A2, A5, A6, A7.

**Goal:** One command that screens a candidate and the baseline over the same matrix and writes a comparison table (JSON plus Markdown).

**Matrix, using the working assumptions:**
1. Hold near the maximum power point at 1/10/50/100% light, with a single-diode source.
2. The old REG-01 point (+100 mV at full current), informational.
3. Sweep endpoint: 0 V command at stated maximum and at full-scale current, scored against 0 to +3 mV within the per-point time.
4. A full 60-point curve within 100 ms with the ACQ-02 sampling schedule.
5. Adjacent steps (about 21 mV perovskite, 90 mV tandem) against 1 ms.
6. Large positioning steps against 10 ms.
7. Source capacitance of 0, 10 nF, 100 nF, and 1 µF, plus 10 µF as informational.
8. Supply at 3.135, 3.3, and 3.465 V.
9. Temperature at −15/25/65 °C, noting model temperature fidelity.
10. Harness resistance of 0, 0.6, and 1.2 Ω.
11. One-at-a-time tolerance on compensation and feedback parts.
12. SIM-06 on the worst case.

**Done when:** Running the matrix on the baseline channel produces a complete table, with INVALID cells listed.

## Track B — Channel circuit experiments

### B0 — Save the source-degenerated candidate as source

**Depends on:** A1.

**Tasks:**
- Create `simulation/circuits/candidates/channel_rsource.cir` from the archived inputs in `simulation/runs/stab_rs30_cint_47n-*/simulation_inputs/` and `stab_tandem-*`.
- Expose `R_SOURCE` and `C_PLUS` as parameters and record per-profile values. Use orderable values (5.1 Ω, not 5 Ω, for tandem) and note the difference from the archived runs.
- Write a header listing every difference from `channel.cir`.
- Reproduce the archived results via A1. These include a final-millisecond peak-to-peak of 0.0022 mV and settling of 0.984 ms on the perovskite transient.

**Done when:** The archived numbers reproduce from committed source.

### B1 — Characterize the candidate on the revised envelope

**Depends on:** A8 (partial runs may start after A1 and A5).

Run the matrix on the candidate and on the baseline. Then diagnose these known issues:

- **Slow full-current sweep endpoints.** Tandem at 20 mA takes about 0.2 s to converge, and perovskite at 0 V is INVALID. Check whether the MOSFET enters its low-resistance (triode) region at about 100 mV across it, which collapses loop gain, and whether the integrator winds up. This is the most important issue, because the endpoint must settle within the per-point time.
- **Wind-up recovery.** Some holds take 0.3–1 s to recover after servo saturation. Evaluate an anti-windup measure, such as clamping the servo output range or the integrator voltage.
- **1 µF source.** It fails, with a 17.4 mV error and 2.96 ms settling. Determine whether the cause is loop crossover or plant pole, and what compensation change would fix it.
- **Large steps.** Rescore them against the 10 ms positioning budget.
- **Supply.** Rerun at 3.135 V; the previous 3.0 V run was outside the envelope.

**Done when:** A comparison table and a ranked list of remaining failures with diagnosed causes.

### B2 — Degeneration value and headroom study

**Context:** Under P2, the headroom constraint moves from hold to the sweep endpoint.

**Tasks:**
- Compute the allowed `R_SOURCE` range per channel using datasheet maxima. The budget is about 0.25 V of VCOMP offset, minus:
  - the final-point voltage (≤3 mV)
  - shunt, harness (1.2 Ω), and switch on-resistance drops
  - the minimum MOSFET voltage needed for control
  - the 50 mV REG-02 reserve

  Rough first estimates are 45 Ω or less for perovskite and about 6 Ω or less for tandem; tandem is tight.
- Sweep `R_SOURCE` across that range: for example 10/20/30/40 Ω perovskite and 2/3.3/5.1/6.2 Ω tandem. Map stability and settling against compliance margin.

**Done when:** A chart or table of margin versus `R_SOURCE`, with a recommended value per channel and its basis.

### B3 — Local current-loop alternative

**Context:** In a standard op-amp current sink, a small source resistor sits inside a fast local loop. The local op-amp linearizes the MOSFET, so far less resistance, and therefore headroom, is needed than with passive degeneration. `simulation/runs/test_nested.cir` is an earlier, unreviewed nested-loop prototype.

**Tasks:**
- Design the inner loop: an op-amp regulates the voltage across a small source or shunt resistor, and the outer voltage servo commands it.
- Handle the return-node difference between hold (VCOMP) and sweep (ground).
- Count added parts: one op-amp section per channel, with negligible power.
- Run it through A8 and compare against B1 and B2.
- Note any interaction with the INA190 current readout, whose bandwidth is too low for the inner loop.

**Done when:** A candidate file plus a matrix comparison, or a documented reason to abandon the approach.

### B4 — Load MOSFET suitability

**Context:** DMN2024 is a 4.5 A power device used at 3–20 mA. ARCH-04 says the simulation model does not select the fabricated part.

**Tasks:**
- Survey smaller N-MOSFETs suited to milliampere currents with low gate capacitance and vendor SPICE models. Check transconductance at the operating currents (in strong inversion it scales with device size; in weak inversion it barely depends on it).
- Check SOA for the 88.4 mW tandem and 120 mW fixture bounds (PWR-02/03).
- Simulate the best one or two in the baseline and in the B0/B3 candidates.
- Add any new model to the model register with source and hash.

**Done when:** A recommendation with simulation evidence, or a finding that the device choice is not the lever.

### B5 — Review the Type-2 servo candidate

**Context:** `simulation/circuits/candidates/channel_type2.cir` (RZERO/CHF servo network, no `R_SOURCE`) and runs `simulation/runs/test_t2_*` are unreviewed.

**Tasks:** Summarize what those runs show and decide whether the compensation network is worth combining with B0 or B3. This package is low priority.

## Track C — Booster experiments

### C1 — Vendor transistor model

**Tasks:**
- Replace the hand-written MMBT3904 model with a vendor model, recorded in the model register with source URL and hash.
- Add datasheet-based bounds for OPA2310 temperature behavior; its model is temperature-invariant.
- Rerun A3 on the candidate.

**Done when:** Booster results no longer depend on an unregistered model.

### C2 — Load-release fix

**Depends on:** A3.

**Context:** On release, the emitter follower cannot sink current. The op-amp saturates low, and the 57 µF reservoir discharges only through the 1 kΩ bleed.

Evaluate each option against DYN-03 on both edges, the 5 mV DYN-04 proxy, complete-loop corners, and PWR-01:
- a complementary sink transistor (push-pull output) with minimal bias current
- a small constant-current sink, costing about 3.3 V × the sink current
- a smaller reservoir capacitance, with its effect on droop when the load is applied
- firmware ramping before the return switch changes. ACQ-05 allows 10 ms to restore hold, so the swept cell could be moved toward low current before switching.

**Done when:** A recommended option with before/after tables, or a ranked shortlist.

### C3 — Booster crossover analysis

**Context:** The complete-loop crossover is 19–359 kHz against a 1 kHz target. That target was most likely written for the channel servo loops, while a fast local booster loop is conventional.

**Tasks:** Analyze noise and coupling consequences: VCOMP noise reaching cells, interaction with channel loops, and OPA2310 limits. Write a short note proposing either a specification clarification (added to the revision proposal as a new item) or a design change.

**Done when:** The note exists, with supporting simulations.

### C4 — Real booster in the channel adapter

**Depends on:** A1.

**Tasks:** Add an option for the screening adapter to drive VCOMP from a selected booster circuit instead of an ideal 0.25 V source. This is needed for realistic sweep endpoints and for integration.

**Done when:** A screening run can select ideal or real VCOMP, and the archive records which.

## Track D — Integration and MPPT

Begin when B and C each have a leading candidate.

### D1 — Coupled two-channel disturbance (VER-03/DYN-04)

**Tasks:**
- Review `simulation/cases/coupled_channels_disturbance.json` and its deck, whose qualification flag is false.
- Rebuild it from the leading channel and booster candidates.
- Run perovskite sweeping with tandem holding, and the reverse, on the real booster.
- Measure the victim's remote Kelvin voltage and reported current.

This decides how much booster release performance is actually needed.

### D2 — Full standard curve on both channels

Run the 60-point, 100 ms curve with ACQ-02 sampling, including the Isc extrapolation (A6) and the final-point voltage check. Use both channels, the real booster (C4), and the revised envelope.

### D3 — Return-switch transitions (DYN-03)

Model the TS5A3159 with bounded on-resistance, leakage, capacitance, break-before-make time, and charge injection (SIM-04). Test hold → sweep → hold at fixed attainable targets.

### D4 — MPPT algorithm prototype

This package is software only, with no SPICE, and is suitable for the project lead.

**Tasks:**
- Implement perturb-and-observe, or a similar method, against a behavioral single-diode cell model.
- Drive it with illumination profiles: steady light, tumbling at several rates, eclipse entry and exit, and partial shading.
- Measure time near the maximum power point, step-size effects, and the update rate needed.
- Use the results to replace the P3 placeholders: 10 mV step, 1 s baseline interval, 100 ms fast mode, 5% threshold.
- Note the electrical demand this places on hold settling (small-step DYN-02) for B1.

**Done when:** Recommended MPPT parameters, with plots and the profiles that justify them.

## Track E — Documentation and adoption

- **E1 — Evidence.** After each reviewed package, add its results to `docs/iteration-evidence.md`. Include failures and INVALID results.
- **E2 — Adoption.** This requires explicit project-lead approval. Follow the [candidate adoption workflow](verification.md#candidate-adoption-workflow):
  - Update the KiCad schematic, `config/channels.json`, the shared circuit, and `hardware/design-intent.json` together.
  - Rerun `hardware/verify_connectivity.py`, the schematic comparison, the model audit, and the matrix.
  - Schematic edits should be verified by the connectivity check, and preferably reviewed in KiCad by a person.
- **E3 — Specification.** When the open decisions are answered, fold the accepted proposals into `docs/specification.md` and update A2's table.

## Ordering

| Wave | Packages | Notes |
| --- | --- | --- |
| 1 | A1, A2, A5, A6, A7, C1, B4 survey, D4 | Independent; can run in parallel |
| 2 | A3, A4, B0, C4 | A3 needs A2; B0 and C4 need A1 |
| 3 | A8, B1, B2, C2, C3, B5 | Matrix-driven comparisons |
| 4 | B3, D1, D2, D3 | Needs leading candidates |
| 5 | E2, E3 | Needs approval and decisions |

## Report format for each package

End every package with a short report containing:
- changed files
- exact commands to reproduce
- a results table with PASS/FAIL/INVALID and numerical margins
- archive paths
- limitations and anything left undone

Request an independent rerun before the results are added to the evidence record.
