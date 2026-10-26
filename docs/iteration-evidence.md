# Two-channel iteration evidence

**Date:** 23 October 2026 (America/Chicago). **Status:** Development evidence; fabrication gate remains open.

This record follows the independently reviewed [iteration plan](iteration-plan.md). A 6.1 Sol reviewer examined the plan; 6-luna implementation agents own the adapter, initialization, readout, and booster diagnostic slices. The specification and its acceptance limits are unchanged.

## Reproduced baseline

- Software regression: 96 tests run, 95 passed and one optional plotting test skipped.
- Fresh KiCad connectivity/ERC: 132 physical components, 82 checked net groups, 393 pin assignments, zero connectivity failures and zero reported ERC violations. Evidence: `hardware/verification/connectivity.json` and `erc.json`, regenerated locally.
- Fresh schematic-to-channel comparison: both channels PASS within the existing passive/connectivity scope. Evidence: `simulation/runs/schematic-tsry1hb0/result.json`.
- Original perovskite generalized screen: INVALID, with a timestep failure in the INA190 model at approximately 11.81 ms. Evidence: `simulation/runs/screening/20261024T013643Z-pvtracer_perovskite-fw9ijv6c/screening.json`.

These generated evidence directories are ignored by Git. Source fixtures and this record are retained; rerun the documented commands to generate new archives.

## Changes and interpretation

The generalized adapter now supports tandem stuffing as two physical 348 kΩ feedback branches in parallel, while its fixed nominal command/readout decoder uses the effective 174 kΩ value. It also exposes validated binary return selection. The cell's negative force return stays connected to VCOMP in both modes; the MOSFET source selects VCOMP or sweep ground.

The total-current decoder no longer uses the absolute remote positive-terminal node. It estimates that common mode from VCOMP, decoded voltage, shunt-derived current, and a frozen nominal 0.30 Ω negative force-lead resistance. This is a diagnostic approximation, not a calibrated firmware implementation. Harness variation, sense-current contributions to return current, reference error, and dynamic inductive drops still require explicit error accounting.

Four short nominal experiments cover P/T stuffing in hold and sweep with attainable Norton-source commands and 75%-scaled ACC-01/02/03 thresholds. These are initial screening allowances, not a complete ACC-07 uncertainty/noise budget or CAL-01–04 calibration. Fresh archived executions with a 12 s timeout per condition all returned INVALID (not electrical FAIL). Their report directories under `simulation/runs/screening/` start with `20261024T014540Z-` followed by the experiment name. No channel accuracy pass is claimed. Their zero-capacitance source is diagnostic; a separate 1 nF/100 nF/1 µF matrix also failed to establish a completed baseline, so no ENV-05 coverage is inferred.

Physical channel defaults now load from the same `config/channels.json` profiles used by the schematic comparison. Changing a physical shunt or compensation value changes the rendered circuit without refitting its independent fixed nominal decoder. The literal rendered values and model includes are retained in screening archives; the initialization diagnostic also snapshots the configuration file.

The model-initialization diagnostic preserves vendor bytes, snapshots dependencies into unique sessions, and records numerical settings. Standalone INA190 tests at the actual 0.250 V reference and OPA follower tests narrow the blocker but do not establish a valid integrated channel operating point. Removing UIC alone has also produced an impossible negative amplifier output in one composed fixture. Neither simulator completion nor standalone success justifies accepting that state.

## Finite channel failure and compensation probes

An explicit `INITIALIZE_OP=1` experiment omits UIC while retaining the actual vendor channel/readout models. This selects a transient initialization method; it does not prove a valid DC bias for AC analysis. The fixed decoder and source remain independent of terminal truth.

The generalized `perovskite_finite_transient` experiment now completes with a **finite FAIL**. It uses a 100 nF Norton source, a 0.4 V preparation target, then 0.4/0.35 V commands. After preparation, terminal voltage ranges from approximately 14.6 mV to 730.2 mV, with approximately 641 mV peak-to-peak in the final millisecond. Both points fail the command-based settling check. The filtered readout is much smoother than the actual terminal waveform; favorable acquisitions cannot establish regulation. This is macromodel behavior, not bench proof of a hardware defect.

The canonical local screening report is `simulation/runs/screening/20261024T015905Z-perovskite_finite_transient-77cl_f1j/screening.json`. Additional node/late-window results are in `simulation/runs/channel_transient/channel_transient_summary.json`. Separate one-factor CINT/CDIFF probes also produce finite failures. Joint CINT=100 nF or 1 µF with CDIFF=1 nF timed out at 20 s and remain INVALID, not electrical failures. No value from this scan is adopted in the schematic.

A further candidate adds a capacitor from the servo's positive input to quiet VBIAS. With matched time constants `R105*CPLUS = R106*C100 = tau`, its ideal transfer becomes `Vservo = VBIAS + (VMEAS - VSET)/(s*tau)` plus initial-condition terms. This removes the original high-frequency proportional feedthrough. The separate candidate's 100 nF version still produces a finite FAIL: approximately 14 mV–1.133 V terminal range and 1.092 V peak-to-peak in the final millisecond, despite broadly plausible amplifier/gate rails. The 1 µF and 4.7 µF versions time out at 20 s and remain INVALID; the latter included 200 ms of preparation. The report is `/private/tmp/pvtracer-channel-integral-candidate-reviewed/candidate-rgoflvf4/channel_integral_report.json`. Finite amplifier bandwidth, time-constant mismatch, source/MOSFET gain, capacitance, settling time, and capacitor practicality remain open. This candidate is not adopted in the physical schematic.

## Readout and booster follow-up

The old readout fixture used 20 Ω while the schematic uses 100 Ω. It also compared the total amplifier transfer error against the acquisition-residual budget. Datasheet inspection found another inherited error: the ADS8866 sampling capacitance is 59 pF, not the fixture's 16 pF ([TI datasheet, sections 7.5 and 10.1.2.2](https://www.ti.com/lit/ds/symlink/ads8866.pdf)). The corrected diagnostic uses 100 Ω / 1 nF and 59 pF, measures the sampling capacitor at its modeled aperture, and preserves prior-conversion history through both transition directions.

The corrected case passes through the standard case runner. Its held-sample acquisition residuals are approximately 0.0108 µV (low to high) and 0.000026 µV (high to low), versus a 9.765625 µV diagnostic limit. The separate settled transfer offsets are approximately +284.4 µV and +248.0 µV; these remain in the accuracy budget. Half-timestep, tenfold-tighter-tolerance, and combined numerical comparisons all remain below 5% of the residual allowance. The local report is `simulation/runs/readout-acquisition-summary.json`; its four unique run directories retain inputs, model snapshots, simulator logs, traces, and case results.

This establishes only the modeled driver/filter acquisition behavior. The 50 Ω internal sampling-switch value is an assumption; input leakage, charge injection, conversion/reset behavior, reference charge demand, mux nonidealities, calibration uncertainty, and assembly/device variation still require modeling or a bounded budget. It does not close ACQ-03.

An isolated booster sweep found better large-signal behavior with a 100 pF C6 candidate at the existing 100 Ω base resistor and 1 kΩ bleed. Valid DC operating-point and loop analysis rejected that candidate:

| C6 | Load | Phase margin | Highest unity crossing | DYN-01 diagnostic result |
| --- | ---: | ---: | ---: | --- |
| 1 nF baseline | 0 mA | −2.42° | 12.72 kHz | FAIL |
| 1 nF baseline | 25 mA | 0.47° | 57.13 kHz | FAIL |
| 100 pF candidate | 0 mA | 1.06° | 12.77 kHz | FAIL |
| 100 pF candidate | 25 mA | 5.87° | 57.37 kHz | FAIL |

The candidate is not selected for hardware. A separate feedback-resistor/local-capacitor topology was also explored with separate outer and combined return measurements so a favorable crossing could not hide another loop. Its 12-case sweep also fails: the 100 kΩ/10 nF outer-loop configuration has a 25.52° phase margin at zero load, and combined-loop crossings remain in the MHz range. Its final local report is `simulation/runs/booster_feedback_candidate_final/report.json`. These are isolated macromodel results, not proof of the fabricated board's behavior.

Power measurements include the booster input source. In particular, 100 Ω bleed would consume roughly 8.25 mW from a 3.3 V supply, versus 0.825 mW for 1 kΩ, before amplifier/base-current losses; resistor dissipation alone understates its input-power cost.

## Open release work

No requirement is closed by this iteration record. A finite perovskite transient failure is now reproducible; stable regulation and a credible tandem baseline remain immediate blockers. Remaining work includes retained calibration and bounded error budgets, valid bias-gated loop analysis, electronics settling versus physical cell dynamics, full source and environmental corners, coupled channels and actual converter behavior, switching and protection, exact MOSFET/shunt/package selection, SOA/thermal analysis, PCB design, and bench correlation. Vendor-model limitations at 3.3 V remain explicit in the model register.

## Final integrity checks

The final regression run executes 108 tests: 107 pass and the optional plotting
test is skipped. A fresh schematic/model audit passes. Model-register hashes
still match every vendor/provisional model file; no physical schematic or nominal
channel/booster configuration value is changed. The working tree contains the
reviewed diagnostics, experiments, tests, and documentation. No commit or
fabrication authorization is implied.

## Independent review of later candidates (24 October 2026)

After this record was written, further runs evaluated a dual-feedback booster candidate and a source-degenerated channel candidate. A summary outside the repository reported both as passing verification. An independent review reproduced the archived numbers, then extended the tests. **Neither candidate passes, and neither is adopted.** The schematic, `config/channels.json`, `simulation/circuits/channel.cir`, and `simulation/circuits/booster.cir` are unchanged. The review's scratch decks and results were written under `/tmp/booster_recheck/` and `/tmp/channel_recheck/`; they are not retained evidence and must be regenerated before being cited.

### Booster: dual-feedback candidate

The candidate is `simulation/circuits/candidates/booster_dual_feedback.cir`: R2 = 0.30 Ω between the Q1 emitter and VCOMP, C6 = 22 nF from the Q1 emitter to the OPA2310 inverting input, RFB = 10 kΩ remote sense from VCOMP, R9 = 100 Ω, and R12 = 1 kΩ bleed. It is scored by `simulation/diagnostics/booster_qualification.py`; the archived report is `simulation/runs/booster_qualification/qualification_report.json`.

Demonstrated in the model:

- At tight numerical tolerances the existing booster is unstable: about −2.4° phase margin at 0 mA and +0.5° at 25 mA, with sustained oscillation of about 7.3 mV peak-to-peak at 25 mA. The loose settings of the historical fixture damped this numerically, so the historical +1.46/−4.26 mV at 1 ms result is unreliable.
- The candidate's complete loop (broken at the op-amp input, so the local C6 loop is included) has 66.4° phase margin at 0 mA nominal. Across a 556-case corner set it has a minimum of 54.0°, with none below 45° and gain margin of at least 44 dB. The set covers supply 3.0/3.6 V, −20/+60 °C, BJT gain 100/300, load-capacitor value and ESR, RFB/C6 tolerance, and loads from 0 to 25 mA. Halving R2 alone gives 39.3°. Single- and dual-injection (Middlebrook/Tian) measurements agree within 0.08%.
- No DC saturation occurs. Load application is clean: peak deviation is at most 6.5 mV, and deviation at 1 ms is at most 0.07 mV.

Not demonstrated:

- **Load release.** At 20 and 25 mA, VCOMP is +1.05 and +2.33 mV from its pre-step value at 1 ms, against the 1 mV criterion; 17 mA passes at +0.29 mV. During release the op-amp output sits at its lower rail and Q1 is cut off for 1.1–1.6 ms, so the 57 µF reservoir discharges only through the 1 kΩ bleed. At 25 mA, 487 of 556 transient corners fail.
- **Crossover.** The complete-loop crossover is 19 kHz at 0 mA and 359 kHz at 25 mA, against the DYN-01 ≤1 kHz design target. The reported 722 Hz outer-loop crossover equals 1/(2π·RFB·C6); it is a network corner measured with the C6 loop still closed.
- **Scoring defects.** Code thresholds (25 mV, 1 mV, 3 mW) differ from the script's comments (20 mV, 0.5 mV, 5 mW) and from its unit test. The 1 ms residual is computed but not scored. A missing gain-margin crossing is scored as 999 dB, contrary to SIM-07. As a result, the 47 nF variant was scored PASS with 22.08 mV peak-to-peak and a 7.15 mV release residual. The transient deck re-types the circuit inline instead of including the candidate file. The included file aborts at the 25 mA release under the script's options, and two of seven tightened numerical settings also abort there.
- **Models.** MMBT3904 is a hand-written generic model absent from the model register. The OPA2310 model is temperature-invariant.

The isolated VCOMP excursion is a conservative stand-in for DYN-04. Only a VER-03 victim-channel measurement can show whether release disturbance reaches another cell's Kelvin voltage.

### Channel: source-degenerated candidate

This candidate exists only as archived inputs: `simulation/runs/stab_rs30_cint_47n-*/simulation_inputs/circuits/channel.cir` (perovskite) and `simulation/runs/stab_tandem-*/simulation_inputs/circuits/channel.cir` (tandem). Compared with the tracked channel, it adds `R_SOURCE` between the MOSFET source and the return node (30 Ω perovskite, 5 Ω tandem; the proposed BOM said 5.1 Ω), adds a 47 nF `C_PLUS` from the servo's positive input to VBIAS, and sets RMEAS_IN = RINT = 100 kΩ, CINT = 47 nF, and RGATE = 100 Ω. `simulation/circuits/candidates/channel_type2.cir` is a different, unreviewed candidate.

Demonstrated in the model: the archived screens reproduce within about 2 µV. In the 100 nF perovskite transient (0.40 → 0.35 V), terminal peak-to-peak in the final millisecond falls from 640.73 mV to 0.0022 mV. Command-based settling is 0.984 ms against a 1 ms limit (1.6% margin) and is unchanged from 2 µs to 0.5 µs maximum timestep; 0.25 µs is INVALID. Source degeneration does remove the oscillation.

Not demonstrated:

- **REG-01 headroom.** In hold, the cell must cover the drop across the shunt, `R_SOURCE`, return switch, harness, and MOSFET. The tandem at +100 mV and 17 mA settles at 120.8 mV with the servo at its rail; the original circuit holds 100.09 mV. The perovskite at +100 mV and 3.0 mA is +3.6 mV against a 3.9 mV threshold, with the servo railed and the MOSFET fully on; at 3.1 mA it is about +6.9 mV.
- **Tracked hold experiment.** `perovskite_nominal_hold` fails with the candidate: 4.23 mV against 3.9 mV with `INITIALIZE_OP=1`. It is INVALID with UIC.
- **Settling coverage.** The archived sweep and tandem passes used a 200 µs maximum timestep and did not assess settling. The tracked nominal experiments use a 10 ms command ramp, longer than the 1 ms limit, so their settling check cannot be meaningful until they use a step.
- **Robustness.**

  | Case | Result |
  | --- | --- |
  | Perovskite, 10 nF source | PASS, 0.82 ms |
  | Perovskite, 1 µF source | FAIL, 17.4 mV, 2.96 ms |
  | Perovskite, 0.2 → 0.8 V | FAIL, 1.34 ms |
  | Perovskite, 0.1 → 0.8 V | FAIL, not settled within 3 ms |
  | Perovskite, 3.6 V supply | PASS |
  | Perovskite, 3.0 V supply | INVALID |
  | Tandem, 100 nF, 1.0 → 0.8 V | FAIL, 1.66 ms |
  | Tandem, 100 nF, 1.0 → 3.0 V | FAIL, 29.4 mV, 2.30 ms |

  Some holds recover from servo saturation only after 0.3–1 s.
- **Sweep endpoints.** Perovskite at −10 mV and 3.5 mA converges with about 119 mV across the MOSFET; 0 V is INVALID. Tandem at 0 and −10 mV and 20 mA converges in about 0.2 s, with 98–108 mV across the MOSFET.
- **DYN-01.** No valid evidence exists. Ordinary `.op` does not converge. A transient-seeded loop measurement gives low-frequency crossings at 582 Hz/73.6° (perovskite, 0.4 V) and 684 Hz/83.6° (tandem, 1.0 V). The loop magnitude rises above unity again from about 135 kHz to 21 MHz, so the result is INVALID. This is probably an artifact of single injection at the gate, but it is unproven.
- **SIM-01.** The schematic contains neither `R_SOURCE` nor `C_PLUS`. Substituting the candidate makes the schematic comparison INVALID, and substituting its values in `config/channels.json` makes it FAIL.
