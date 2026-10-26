# Reviewed iteration plan

**Date:** 23 October 2026  
**Scope:** Approximately half an hour of development on the two-channel perovskite/tandem analog circuit and its screening fixtures.  
**Status:** Reviewed implementation plan; no requirement closure or fabrication authorization.

## Objective and evidence rules

Establish physically credible, finite nominal measurements for both engineering channels, identify the first demonstrated electrical weakness, and make a bounded improvement when the evidence supports one. A finite requirement failure is useful evidence. An invalid simulation is a model/fixture blocker until isolated; it does not establish a hardware defect.

The specification remains authoritative. Preserve vendor model bytes and hashes, independent remote-terminal truth, actual DUT readout, and frozen decoder coefficients. Do not change limits to obtain a pass, substitute truth for current readout, or treat software tests and connectivity checks as analog qualification. Keep schematic, channel configuration, shared circuit, and contracts synchronized if a circuit change becomes justified.

Use separate readout and command assessments. A fixed nominal decoder is an initial screening convention, not completion of CAL-01 through CAL-04. Scaling allowances to 75% implements an initial ACC-07 screening threshold; the complete bounded error, uncertainty, and random-noise budget remains open.

## Baseline and unresolved observations

- Baseline regression: 95 tests passed and one optional plotting test skipped.
- Scoped schematic/connectivity/ERC checks: 132 components, 82 net groups, 393 pin assignments, and zero reported violations. These checks do not prove exact package mapping, layout, or analog behavior.
- Historical real-channel screening was INVALID following an INA190 timestep failure around 11.81 ms. The INA190 vendor notes omit temperature effects and warn of disagreement with specifications below 5 V; the intended supply is 3.3 V.
- Initial diagnosis reported that removing UIC permits completion but produces VMEAS around -5.18 V, which is physically incompatible with the amplifier supply. Completion alone is therefore insufficient evidence of a valid remedy.
- A standalone OPA follower reportedly works with and without UIC. This narrows the investigation but does not validate the composed differential amplifier, servo, or initialization.
- Supply-ramp and no-INA diagnostic variants under `/tmp/pvdiag` were pending when this plan was written. Their results must be examined before selecting a remedy. Those decks are diagnostic evidence, not alternative acceptance circuits.

The final iteration evidence summary must identify which observations were reproduced, the simulator/options, paths and hashes, measured outputs, and remaining uncertainty.

## Slice A — Model and initialization diagnosis

**Boundary:** Temporary diagnostic decks and outputs in `/tmp`; propose the smallest fixture remedy supported by evidence. No vendor edits or speculative compensation changes.

1. Preserve the original failing deck, logs, model hashes, simulator version, compatibility mode, and numerical options.
2. Compare the original UIC behavior against ordinary operating-point initialization, supply ramping, and a no-INA isolation case. Change one factor at a time. A removed readout may isolate a fault but cannot provide final current-accuracy evidence.
3. Export actual amplifier inputs/outputs, VSET, VMEAS, IMEAS, gate/source/drain voltages, terminal voltage/current, and shunt current. Reject physically impossible rails, invalid common-mode states, or a saturated/unattainable operating point even if transient analysis completes.
4. If necessary, use small differential-amplifier/servo and INA190 fixtures with the actual supply, REF, common-mode, differential input, loading, and relevant source impedance. The successful follower is a control, not proof that the full topology initializes correctly.
5. Record any proposed initialization or numerical change explicitly. A supply ramp must have a declared waveform and a separately observed preparation interval. Do not hide startup faults by truncating the evidence. Numerical changes must be rechecked for altered damping or classifications; looser tolerances do not establish accuracy.

**Exit:** A reproducible, physically credible baseline and justified fixture remedy, or a narrowly isolated INVALID model/initialization blocker with preserved evidence. No obligation to turn a blocker into PASS.

### Reviewed follow-up experiments

The independent reviewer approved separate outer/combined booster-loop probes
before considering physical compensation changes. Both the C6-only and separated
feedback candidates failed their measured checks and remain unreleased.

The reviewer also approved an explicit no-UIC transient experiment that retains
full-waveform extrema and actual amplifier/gate voltages, without granting DC-bias
or AC-analysis credit. This produced a finite perovskite failure. After simple
CINT/CDIFF probes, a separate candidate adds a matched positive-input RC to cancel
the servo's proportional feedthrough. The ideal relation is
`Vservo = VBIAS + (VMEAS - VSET)/(s*tau)` plus initial conditions. This experiment
must retain preparation time, whole-window dynamics, rail checks, and numerical
limitations. It does not establish a crossover from `tau` alone or authorize
adopting a large compensation capacitor in hardware.

## Slice B — Generalized P/T adapter and nominal screens

**Boundary:** Screening adapter/contracts/tests and small nominal experiment definitions. Preserve the analog circuit unless Slice A establishes a fixture error. Implement this as a separately reviewable slice.

1. Add both perovskite and tandem profiles using the shared channel configuration where practical. Tandem retains two physical 348 kΩ resistors in each feedback/bias position; the nominal effective resistance is 174 kΩ. Preserve branch override and common parallel-resistor alias semantics.
2. Expose an explicit hold/sweep mode with closed validation. Hold selects the MOSFET source connection to VCOMP; sweep selects ground. The harness negative force return remains connected to VCOMP. A static mode parameter does not validate break-before-make switching or mode transitions.
3. Freeze nominal command and readout coefficients by profile. Component and corner overrides must alter the circuit without silently updating those coefficients. Test this independence for both channel types.
4. Preserve independent terminal voltage/current truth and actual INA190 readout. The present current bypass correction uses absolute remote `dut_plus`, which is not an independently digitized instrument measurement. Either retain it with an explicit accessible-node diagnostic limitation or derive correction from actual available measurements with a stated, bounded common-mode assumption. Do not describe this as completed firmware calibration.
5. Start with one attainable interior point per channel and mode. Record Norton Isc, resistance, capacitance, resulting current, terminal voltage, and sink/headroom conditions. Avoid endpoints and near-cutoff points until interior operation is credible. A source's photocurrent alone does not establish available charging current.
6. Use specification-derived nominal allowances: voltage readout `0.75*(0.002*abs(Vtrue)+0.001)` V; current readout `0.75*(0.0025*abs(Itrue)+0.002*Ifullscale)` A; tracking `0.75*(0.002*abs(Vcommand)+0.005)` V. Current full scale is 3.5 mA for P and 20 mA for T. Zero/-10 mV endpoint tests later use the separate ACC-04 limit, including its 75% simulation threshold.
7. Retain diagnostic experiment labels where limits are deliberately loose. The existing real-channel fixture's 200 mV/10 mA/500 mV limits are not specification evidence. Add a dedicated finite-baseline regression once the vendor-model fixture is reliable; the current test permitting PASS/FAIL/INVALID cannot detect loss of that baseline.

**Exit:** Finite, physically credible PASS or FAIL for each implemented nominal point, numerical margins and explicit limitations; or a documented model blocker. These screens establish neither complete calibration nor qualification.

## Slice C — Evidence-driven circuit iteration and deeper diagnostics

**Boundary:** Make a circuit change only for a demonstrated topology, compensation, or headroom issue under a valid fixture. Keep any change small and rerun the affected nominal screens and scoped schematic/configuration checks.

Focused bias/headroom/stability diagnosis may begin after a **finite valid baseline**, even if an accuracy screen fails. Requiring every generalized screen to pass before these diagnostics would block evidence needed to select a compensation change.

1. Establish actual regulated operating points before AC analysis. Export measured bias quantities, apply the validated injection/sign convention, assess all relevant crossings, and reject invalid/saturated bias. A missing crossing is not an automatic stability pass.
2. Separate tracking error from electronics settling. The current screening settling metric uses command as its target; DYN-02 instead requires settling relative to the corresponding settled electronics response, including terminal voltage and current-readout bands. Keep physical cell drift separate. Do not relabel the current metric as DYN-02 evidence.
3. Extend sweep endpoint/headroom testing to zero, -10 mV, minimum hold, and required full-scale combinations using capable artificial sources. A single linear Norton curve cannot supply constant full-scale current throughout the rectangular compliance envelope. Include required path drops and the REG-02 compliance reserve.
4. After the first justified change and its nominal rerun, prioritize deeper tests according to the demonstrated weakness: booster load and release; settled return switching with startup separately observed; capacitance and low-light/cutoff recovery; and supply endpoints/ripple. Use physical switching parasitics and finite harness parasitics before claiming their requirements.
5. For suspect ringing or worst transient cases, compare integration methods and apply SIM-06 timestep/tolerance convergence checks. Preserve failures and INVALID results alongside successful evidence.

**Exit:** A concrete demonstrated improvement with before/after numerical evidence, or a clear finding that no circuit edit is yet justified. Record unexecuted deeper tests and release requirements as open.

## Handoff and stopping point

Use bounded implementation slices and independent review of meaningful changes. The user requested independent 6.1 Sol plan review and 6-luna implementation slices. Preserve that division without expanding the scope into silicon, eight-channel, or flight qualification.

At the iteration boundary, report completed slices, actual finite results and margins, circuit/fixture changes, validation performed, evidence locations, and the next unresolved blocker. Keep the requirement ledger open for omitted accuracy effects, complete calibration, integrated converters/coupling, corners, faults, power/thermal, physical release, and bench correlation. A successful nominal screen does not authorize fabrication.
