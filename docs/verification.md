# Verification status

**Status:** Development evidence only. No requirement in the current specification is closed by the results below, and the available evidence does not authorize fabrication. Acceptance limits and release gates are defined in the [specification](specification.md).

New development is recorded in the [reviewed iteration plan](iteration-plan.md)
and [iteration evidence](iteration-evidence.md). The latter includes the new
P/T hold/sweep fixtures, model-initialization diagnosis, corrected readout test,
and rejected booster compensation candidate; the historical snapshot below
remains identified separately. Its final section records an independent review
of the later dual-feedback booster and source-degenerated channel candidates:
both improve on the baseline in simulation, neither passes, and neither is
adopted.

## Current evidence snapshot

The latest consolidated review is dated 23 October 2026. The run archives and dated review file were removed from the working tree during documentation cleanup; the exact originals are recoverable from Git commit `6e5eb7c` (for example, `git show 6e5eb7c:simulation/ITERATION_REVIEW_2026-10-23.md`). The summary here preserves the decision-relevant findings.

- The simulation software regression suite reported 95 passed and one skipped optional plotting test. This checks software behavior, not circuit compliance.
- The fresh two-channel schematic comparison passed within its scoped channel-passive/connectivity checks. The connectivity/ERC script reported 132 components, 82 net groups, 393 pin assignments, and zero ERC violations. These results do not qualify analog behavior, exact packages, layout, readout, or the compliance booster.
- The synthetic standard-curve screen passed six temperature/settling conditions. It verifies the screening process on a synthetic DUT, not PvTracer.
- In the historical screening run, the perovskite channel adapter was INVALID after the INA190 model encountered a timestep failure at about 11.81 ms. It produced no usable full-curve accuracy result.
- A triage run of 41 legacy diagnostic cases reported 16 PASS, 19 FAIL, and 6 INVALID with a deliberately short 12-second per-case budget. Five timeouts and one simulator/convergence error are execution verdicts, not requirement verdicts. PASS labels also include incomplete checks and an intentional failure-detection experiment.

## Findings that govern the next work

The historical channel stability cases did not provide valid stability evidence: their operating-point exports are constant values, and the AC expression does not follow the validated sign convention. When actual node voltages replace those exports, the fixtures are INVALID because the channels are not at their requested operating points. Fix the fixtures and prove a valid regulated operating point before using AC results to tune compensation.

The historical calibration fixtures swept a separate command while holding the DUT setpoint fixed and forcing terminal voltage. That can support readout calibration with controlled loading, but it cannot establish command tracking. Separate terminal readout calibration, current calibration, and DAC-to-terminal tests, then retain calibration coefficients for independent validation across corners.

Several diagnostic names overstated their coverage. The legacy dynamic sweep did not check all 60 points and paired acquisitions; numerical-integrity runs did not compare their metrics/classifications; and the fault matrix omitted required faults and used an inadequate observation horizon. Cleanup removed those seven weak case definitions and decks. Replacement cases still need complete coverage and explicit limits; retained diagnostics must keep `qualification: false` and do not constitute qualification evidence.

The installed INA190 model's usage notes omit temperature and caution about specification agreement below 5 V, while the adapter uses 3.3 V. Its timestep failure is a modeling blocker, not proof of a hardware defect. Investigate model validity and numerical behavior without changing the vendor model or substituting terminal truth for DUT current readout.

These are historical diagnostic observations, not requirement verdicts. Each came from an incomplete or fixture-limited setup and needs a controlled follow-up before it can support a circuit change. A peak-only power result does not satisfy the whole-board average-power requirement.

| Diagnostic observation | Historical result | Scope |
| --- | ---: | --- |
| Booster load/release with 1 kΩ bleed | +1.46 mV / −4.26 mV at 1 ms; fixture bounds ±1 mV | Isolated diagnostic; not the integrated booster acceptance test. |
| Analog readout residual | 313.6 µV against 9.77 µV | Fixture used 20 Ω while the schematic values are 100 Ω; driver/filter settling and sampling kickback remain to isolate. |
| Return-transition minimum | −318 mV against a −20 mV floor | Startup and transition were not cleanly separated; not a validated settled-state transition test. |
| Perovskite hold error | +84.35 mV at the stated maximum current | Confirm model region, source, and force-path headroom before interpreting as a circuit conclusion. |
| Power-off switched rail | About 229 mV against 100 mV | Isolation/discharge implementation and leakage/capacitance model remain incomplete. |

## Evidence validity gaps

The specification already defines what makes a result trustworthy: circuit identity (SIM-01), numerical integrity (SIM-06), outcome rules (SIM-07), and deterministic coverage (VER-01). The 23–24 October candidates were reported as passing despite breaking several of these rules. The gaps are in tooling and process, not in the requirements:

- **Circuit identity (SIM-01).** The screening adapter always loads `circuits/channel.cir`, so the channel candidate was run from a modified copy and survives only inside run archives. Experiment files need an explicit, hashed circuit selection. Candidate files should use schematic reference designators and orderable values, so the circuit simulated is the circuit that would be drawn.
- **Outcome rules (SIM-07).** Standalone diagnostics such as `booster_qualification.py` bypass the case runner's INVALID handling. One scored a missing gain-margin crossing as a pass. Loop and transient diagnostics should either use the shared runner and measurements, or apply the same rules and have deliberately broken fixtures to prove it.
- **Limits.** Thresholds are hand-typed per script and have drifted from their comments and tests. Acceptance limits, including the ACC-07 75% scaling, should come from a single table keyed by requirement ID, with tests that check it against the specification.
- **Loop gain (DYN-01).** Measure the complete loop, report every crossing, and compare crossover with the 1 kHz target. Gate the analysis on a verified regulated operating point. Use dual injection wherever the impedance-ratio assumption of single injection has not been demonstrated; the channel's gate injection point is suspect.
- **Transients (DYN-02/03/04).** Score both load application and load release, the 1 ms residual, and whole-window extrema. The screening settling metric is command-based; DYN-02 needs settling measured against the settled electronics response, using step protocols rather than the 10 ms ramps in the nominal experiments.
- **Coverage (VER-01).** A nominal interior point says little about a candidate. Each candidate needs a standard screening matrix, run on the baseline as well for comparison:
  - REG-01 hold at +100 mV at stated maximum photocurrent
  - ACC-04 sweep at 0 and −10 mV at stated maximum and full-scale current
  - source capacitance from 0 to 1 µF
  - small and large command steps
  - supply minimum and maximum
  - temperature
  - one-at-a-time part tolerances
  - SIM-06 timestep and tolerance checks on the worst case

  A clean result on this matrix is a screening pass, not requirement closure.
- **Claims.** A verdict reported in chat or elsewhere is not evidence until it cites committed source and a retained run archive, and has been independently rerun.

## Candidate adoption workflow

Circuit experiments intended for the schematic follow these stages:

1. **Source.** Add the candidate under `simulation/circuits/candidates/`. Use schematic designators and orderable values, and list its differences from the tracked circuit in a header comment. Experiments select it explicitly.
2. **Screen.** Run the screening matrix above on the candidate and the baseline. Record INVALID and FAIL results with the same prominence as PASS.
3. **Review.** An independent rerun checks the numbers, scoring, and coverage before any summary describes the result.
4. **Adopt.** In one change, update the KiCad schematic, `config/channels.json`, the shared circuit (`channel.cir` or `booster.cir`), and `design-intent.json` if the topology changes. Then rerun the connectivity/ERC check, the schematic comparison, the model audit, and the screening matrix on the adopted circuit.
5. **Record.** Update the iteration evidence. Requirement verdicts remain open until their test group has full coverage.

## Open design decisions

The draft [specification revision proposal](spec-revision-proposal.md) would affect several of these. In particular, a hold requirement centered on the maximum power point removes the +100 mV full-current hold that failed the source-degenerated channel candidate.

- **Channel linearization.** Source degeneration cures the oscillation but costs return-path headroom. At +100 mV hold, the 30 Ω/5 Ω resistors drop about 90 mV at 3.0 mA and 85 mV at 17 mA. Options:
  - Use the existing shunt in an inner current loop, so that only its small drop is spent.
  - Use the largest degeneration the headroom budget allows, with retuned compensation. Rough estimates before worst-case path drops are about 20 Ω for perovskite and 3 Ω for tandem.
  - Revise the REG-01 +100 mV floor. This is a specification decision, not a test exception.
- **Booster release.** The emitter follower cannot sink current. Options:
  - Add a complementary sink transistor.
  - Add a constant sink, costing about 3.3 V × sink current from the supply.
  - Lower the bleed resistance; 100 Ω costs about 8–9 mW.
  - Ramp return transitions in firmware.

  The isolated proxy is conservative, so a VER-03 victim measurement should guide how much release performance is needed.
- **Booster crossover.** The candidate's complete-loop crossover far exceeds the 1 kHz design target. DYN-01 requires either a lower-crossover design, or a documented switching/noise analysis together with a specification revision.
- **Models.** The booster BJT needs a vendor model or a bounded analysis. OPA2310 temperature behavior needs datasheet-based bounds.

## Work sequence

The current work packages implementing this sequence are in the [25 October iteration plan](iteration-plan-2026-10-25.md).

1. Repair fixtures and metadata so a deliberately invalid bias blocks stability analysis, command changes affect command-test truth, and each test reports precisely what it covers. Close the evidence validity gaps above: explicit candidate-circuit selection, shared limits, SIM-07 outcome rules in standalone diagnostics, dual-injection loop gain, and the standard screening matrix.
2. Establish finite nominal perovskite and tandem channel results with independent terminal truth and the specified calibration procedure. Report numerical margin for readout, total current, tracking, endpoints, and settling; a finite failure is useful evidence.
3. Iterate channel compensation, compliance booster, and return switching from a valid baseline, starting with the open design decisions above and following the candidate adoption workflow. Include booster load and release, startup, both return modes, cutoff/recovery, switching parasitics, and power accounting.
4. Close readout acquisition and two-channel integration, including converter sampling, shared references/rails, victim-channel disturbance, all 60 sweep points, statuses, and retained data.
5. Expand deterministic supply, temperature, harness, capacitance, photocurrent, passive, leakage, and active-device corners. Complete fault, power-off, SOA/thermal, and numerical-integrity evidence, then assemble the requirement ledger for Gate A. Bench-only requirements remain untested until measured.

Silicon-channel, eight-channel, mission-interface, environmental, and flight qualification remain later work. See [simulation/README.md](../simulation/README.md) for the active runner and archived-evidence behavior and [hardware/README.md](../hardware/README.md) for schematic checks and hardware-specific open items.
