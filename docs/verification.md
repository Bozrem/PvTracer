# Verification status

**Status:** Development evidence only. No requirement in the current specification is closed by the results below, and the available evidence does not authorize fabrication. Acceptance limits and release gates are defined in the [specification](specification.md).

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

## Work sequence

1. Repair fixtures and metadata so a deliberately invalid bias blocks stability analysis, command changes affect command-test truth, and each test reports precisely what it covers.
2. Establish finite nominal perovskite and tandem channel results with independent terminal truth and the specified calibration procedure. Report numerical margin for readout, total current, tracking, endpoints, and settling; a finite failure is useful evidence.
3. Iterate channel compensation, compliance booster, and return switching from a valid baseline. Include booster load and release, startup, both return modes, cutoff/recovery, switching parasitics, and power accounting.
4. Close readout acquisition and two-channel integration, including converter sampling, shared references/rails, victim-channel disturbance, all 60 sweep points, statuses, and retained data.
5. Expand deterministic supply, temperature, harness, capacitance, photocurrent, passive, leakage, and active-device corners. Complete fault, power-off, SOA/thermal, and numerical-integrity evidence, then assemble the requirement ledger for Gate A. Bench-only requirements remain untested until measured.

Silicon-channel, eight-channel, mission-interface, environmental, and flight qualification remain later work. See [simulation/README.md](../simulation/README.md) for the active runner and archived-evidence behavior and [hardware/README.md](../hardware/README.md) for schematic checks and hardware-specific open items.
