# Next SPICE and circuit iterations

Review date: 23 October 2026 (America/Chicago). Requirements baseline: [Rev 5](../PvTracerSpecRev5.md).

The generalized screening framework is useful enough to support circuit iteration. The next milestone should be a **credible nominal two-channel baseline**, followed by targeted circuit changes. Current evidence does not establish Rev 5 compliance or fabrication readiness. Several older tests need correction before their results can guide component selection.

This review changed no circuit, model, acceptance limit, or implementation. Diagnostic variants and new run outputs are archived under `runs/iteration-review-20261023/`. Straightforward evidence assembly was delegated to GPT-6 Luna; the primary agent owns the interpretation and priorities below.

## Fresh evidence

| Check | Result | Interpretation |
| --- | --- | --- |
| Software regression suite | 96 tests: 95 passed, one skipped | Optional Matplotlib rendering test skipped because the dependency is absent. Passing software tests do not validate every experiment's electrical assumptions. |
| Fresh schematic comparison | PASS for both channels | Checks mapped channel passives/connectivity; excludes booster, readout, references, and several device/model details. [Result](runs/schematic-2cderslc/result.json). |
| Full connectivity/ERC script | PASS; 132 components, 82 net groups, 393 pin assignments, zero ERC violations | Connectivity evidence, with KiCad's recorded ignored checks; does not qualify analog behavior. [Verification directory](../hardware/verification/). |
| Synthetic standard screen | All six temperature/settling conditions PASS | Validates the screening process on a known synthetic DUT, not PvTracer performance. [Report](runs/iteration-review-20261023/screening/20261024T010008Z-standard_curve_screen-6029df8v/screening.json). |
| Existing perovskite adapter | INVALID | INA190 timestep failure at about 11.81 ms. No usable full-curve accuracy result. [Report](runs/iteration-review-20261023/screening/20261024T010011Z-pvtracer_perovskite-w6voi1zf/screening.json). |
| All 41 legacy diagnostics | 16 PASS, 19 FAIL, six INVALID | A deliberately short 12 s per-case triage budget produced five timeouts; one case reported a simulator/convergence error. These are execution verdicts, not requirement verdicts. [Campaign](runs/iteration-review-20261023/20261024T010000Z-b56ea66358/campaign.json). |

The legacy PASS count includes an intentional failure-detection test and tests with incomplete acceptance coverage. Five short-budget timeouts do not prove those cases cannot complete under their normal budgets. An earlier nominal screening attempt also timed out after 120 s; extending every timeout is not a sufficient development strategy.

See the [case-by-case evidence inventory](runs/iteration-review-20261023/evidence-index.md) for raw verdicts and numerical failures.

## Findings that change the plan

1. **Channel stability passes are unsupported.** Both `channel_*_stability.cir` decks export constant cell, measurement, and gate voltages as their operating-point evidence. Their AC expression also differs from the documented validated sign convention. In isolated review probes, replacing only the constant exports with actual node voltages makes both results INVALID: P is about 0.0299 V against a 0.8 V target; T is about 1.6947 V against a 4.0 V target. The existing prerequisite evaluator correctly blocks the AC metrics once supplied with real evidence. Fix the fixtures before tuning compensation. [Probe evidence](runs/iteration-review-20261023/probes/).

2. **Calibration fixtures cannot establish command accuracy.** `cal_perovskite.cir` and `cal_tandem.cir` sweep a separate `V_CMD` while the channel's `V_SET` remains fixed and an ideal source imposes terminal voltage. Independent forced-terminal voltage is appropriate for a readout fixture with controlled loading; it cannot demonstrate closed-loop command tracking. Split these purposes, use the specified calibration points, then retain coefficients for independent validation and environmental corners.

3. **Several PASS labels cover much less than their names imply.** The old dynamic sweep checks three values rather than all 60 points and four paired acquisitions. The numerical-integrity case separately checks two runs against broad bounds without comparing their metrics or classifications. The fault matrix observes only 5 ms, omits required faults, and treats zero photocurrent as an open cell. None closes ACQ-01/02, SIM-06, or SAFE-03. Twenty-two current case definitions set `qualification: true`, despite the README's statement that all migrated cases are false. The campaign correctly retains `NOT_ASSESSED`; the metadata and documentation need reconciliation.

4. **The real current-readout model is a development bottleneck.** Its installed usage notes explicitly omit temperature and caution about specification agreement below 5 V. The adapter runs it at 3.3 V, uses ideal VCOMP, selects hold only, and lacks full calibration and converter behavior. Resolve model validity and numerical behavior without silently changing the vendor file or replacing the DUT readout with terminal truth.

5. **There are useful circuit warning signals, but they need controlled follow-up.** The standalone booster and acquisition fixtures produce repeatable finite failures. Integrated tests add startup, operating-point, and model limitations, so their failed numbers do not yet identify a hardware remedy by themselves.

| Diagnostic observation | Measured result | Next question |
| --- | --- | --- |
| Booster with 1 kΩ bleed | 1 ms load/release residuals +1.46/−4.26 mV against ±1 mV fixture bounds | Can compensation and load-release behavior meet the disturbance budget without excessive bleed power? |
| Booster AC | Reported margins −2.42°/0.47° and crossovers 12.7/57.1 kHz at 0/25 mA | Validate bias and injection first, then assess all crossings and gain margin. |
| Analog readout | 313.6 µV residual against 9.77 µV | Separate initialization, driver/filter settling, and sampling kickback. The deck uses 20 Ω while schematic R20/R21 are 100 Ω. |
| Return-transition fixture | Recorded minimum −318 mV against −20 mV floor | Separate startup from each transition and verify an attainable settled initial state before testing switching. |
| Perovskite hold | About +84.35 mV error at the full stated current in this fixture | Confirm source, model operating region, and force-path headroom before choosing a circuit change. |
| Sweep compliance | Endpoint errors fail on both channels; P fixture reports only 4.65 mV drain-source reserve | Establish valid source/current and target tracking; calculate the specified 50 mV available-compliance reserve rather than equating it automatically to VDS. |
| Power removal | Switched rail remains about 229 mV against 100 mV | Complete the actual isolation/discharge design and its installed leakage/capacitance model. |

The power fixture also reports a 469 mW peak in its sweep window. PWR-01 limits **whole-board average** sweep power; a peak-only check on an incomplete board model is not that acceptance test.

## Recommended work sequence

### 1. Correct the experiments that can mislead decisions

Replace constant operating-point exports with real terminal and device measurements. Validate the channel injection/sign convention against the existing analytical fixture, and add missing gain-margin coverage. Require actual regulated bias before interpreting AC results. Separate readout calibration, current calibration, and command tracking fixtures. Reclassify unsupported qualification metadata and reconcile documentation.

**Exit:** A deliberately wrong bias blocks stability results; altering the real setpoint changes command-test truth; each case states exactly what its checks assess. No widened limits or circuit changes are needed for this step.

### 2. Establish a finite nominal channel baseline

Isolate OPA2333 sensing/servo, load device, and INA190 behavior in small fixtures. Establish whether numerical failures arise from model compatibility, initialization, or the operating region. Keep vendor models unchanged and archive every diagnostic substitution. If needed, introduce an explicitly separate, bounded current-amplifier model with independent sensor output, documented loading/dynamics/errors, and a validity envelope. Obtain its numerical bounds from selected-part documentation before using it for acceptance.

Extend the reusable screen to both engineering profiles and explicit hold/sweep operation. Start with a small attainable command set, then run the nominal 60-point descending curve with all 240 paired acquisitions. Use independent terminal truth and the required fixed calibration procedure. Do not force unattainable sink targets to count as regulation failures.

**Exit:** P and T produce complete finite nominal results with honest PASS/FAIL and numerical margins for voltage readout, total-current readout, tracking, endpoints, and settling. A finite FAIL is actionable progress; a synthetic substitute pass remains scoped model evidence.

### 3. Iterate the channel, compliance booster, and switching behavior

Use the valid baseline to rank circuit changes by their worst margins. Tune the booster with both load application and release, startup, 0–25 mA loading, and bleed-power accounting. Evaluate channel compensation across capacitance, current, both return modes, and cutoff/recovery. Add bounded break-before-make, switch parasitics, leakage, and charge injection before relying on return-transition results. Verify the load-gate inhibit/default-off mechanism and sweep timeout/interlock.

Change one circuit mechanism at a time and update schematic/configuration/model correspondence together. Do not preselect a compensation value from the present invalid channel stability results.

**Exit:** Nominal stability meets ≥60° phase margin and ≥10 dB gain margin, with the specified crossover policy; ordinary electronics steps settle within 1 ms; return transitions meet their 20 mV peak/1 mV residual bounds and −20 mV floor. Startup/fault behavior is separately checked rather than excluded from safety assessment.

### 4. Close acquisition and two-channel integration

Bring readout and booster blocks into the automatic schematic comparison. Resolve the 20 Ω/100 Ω filter discrepancy intentionally. Model both simultaneous readout paths, reference demand, mux changes, DAC glitches, converter acquisition, and timing mismatch. Use the baseline 1.2/1.3/1.4/1.5 ms sample schedule and add complete per-point status/data retention.

Include shared rail/reference/ground impedance and both directions of aggressor activity. Confirm the victim is already in attainable hold, and observe each disturbance for the required horizon.

**Exit:** All 60 point averages meet independent readout/tracking limits; acquisition residual is ≤0.25 actual ADC LSB; timing mismatch is ≤1 µs; victim disturbance is ≤5 mV peak and ≤1 mV from 1 ms onward, with accepted readings meeting accuracy limits.

### 5. Expand corners and assess the fabrication gate

Calibrate each virtual board once at nominal conditions, retain those coefficients, and expand deterministic supply, temperature, harness, capacitance, photocurrent, passive, leakage, and active-device corners. Include electronics full-scale rectangular source tests separately from realistic PV curves. Add the complete 250 ms fault matrix, actual power-off isolation, whole-board average/peak power, exact-part SOA/thermal analysis, and safe-operation temperature endpoints.

Implement real baseline-versus-refined numerical comparisons: halve maximum timestep, tighten tolerances, compare metric changes against 5% of their respective limits, retain classifications, and compare integration methods where ringing is suspect. Carry bounded omissions, calibration uncertainty, and three-sigma noise into the error budget; apply the 75% simulation allocation for ACC-01–04.

**Exit:** A requirement-level evidence ledger covers every applicable Gate A item with configuration, numerical margin, evidence, limitations, and remaining non-SPICE work. Bench-only requirements remain untested until measured. Eight-channel/silicon/flight qualification remains a later scope.

## Immediate next implementation batch

The recommended first batch consists of stage 1 and the model-isolation portion of stage 2. Keep the primary agent on decisions, acceptance criteria, and review; assign GPT-6 Luna agents tightly scoped fixture repairs, evidence/report assembly, and regression runs within the agreed task scope. Give each shared module one owner and avoid simultaneous edits to shared circuit blocks.

The batch should deliver corrected operating-point tests, separated calibration/command fixtures, a documented current-readout modeling decision, and complete small nominal P/T traces. Use those results to choose the first hardware change. Broader sweeps and component optimization follow when the nominal measurements are credible.
