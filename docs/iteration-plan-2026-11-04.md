# PvTracer project review and next iteration

**Reviewed:** 4 November 2026. **Disposition:** Continue engineering iteration; Gate A remains blocked. **Scope:** Current working tree, including uncommitted changes. No circuit, firmware, schematic, or PCB fixes were made during this review.

The project has useful simulation infrastructure, a substantially developed two-channel schematic, compensation experiments, and a controller skeleton. Its main problem is that evidence from different circuit generations is being combined, and several reporting paths can turn incomplete or failed work into PASS. The next iteration should repair evidence and controller correctness, establish the performance of the actual adopted circuit, and then make circuit and layout changes against that baseline.

Nine parallel review tracks examined firmware, hardware, analog behavior, simulation infrastructure, regression execution, requirements, readout models, curve/MPPT algorithms, and test quality. Usage exhaustion interrupted the agents before their final reports; the findings below consolidate their delivered findings and retained artifacts, with additional short reproductions during synthesis. This is a bounded engineering review, not an exhaustive qualification campaign.

## Fresh baseline

| Check | Result | Interpretation |
| --- | --- | --- |
| `python3 -m unittest discover -s simulation/tests -v` | 584 tests in 232.537 s; no failures; 1 skipped | 583 passed; plotting test skipped because Matplotlib is absent. Does not establish hardware compliance. |
| Fresh schematic connectivity/ERC | PASS: 150 physical components, 87 checked net groups, 418 pin assignments, 0 ERC violations | Useful topology evidence within the script's scope. |
| Fresh PCB DRC, including refill and schematic parity | 298 unconnected-item errors; 314 other warnings; 365 parity warnings | Board is incomplete. Of the parity warnings, 185 are net conflicts; these need reconciliation, not an assumption that all are electrical shorts. |
| PCB loaded through KiCad's board API | 0 valid zones reported | Intended planes are not represented as valid native copper zones. |
| Readout acquisition diagnostic, baseline/half timestep/tighter tolerances/combined | Scoped PASS, `qualification: false` | Worst dynamic residual approximately 10.8 nV versus 9.77 µV acquisition allowance. Does not close total readout accuracy or omitted nonidealities. |
| Adopted perovskite, realistic cell, 1 nF, 0.400 V command | Valid bias; dual-injection PM 16.32°, crossover 4.891 kHz: FAIL | Direct evidence that the adopted channel is not qualified across the required envelope. |
| Adopted perovskite, realistic cell, 1 µF, 1.054 V command | Valid bias; dual-injection PM 56.89°, crossover 429.81 Hz: FAIL against nominal 60° | A narrower nominal-margin failure, distinct from the severe small-capacitance case. |
| Two attempted adopted tandem AC points | INVALID: initialization transient timed out | No fresh tandem stability conclusion from these attempts. |

The DRC warning breakdown is 99 dangling vias, 149 footprint-library issues, 1 footprint mismatch, 23 silkscreen overlaps, and 42 silkscreen-over-copper warnings. It is misleading to count only errors inside the JSON `violations` array: unconnected errors are in a separate array.

Local evidence is retained at `simulation/runs/project_audit_20261104/`: regression log, fresh DRC, connectivity summary, readout outputs, analog outputs, short reproduction results, and source SHA-256 manifest. This directory is ignored by Git. Preserve or export it alongside any decision based on this review; it is not a committed release archive. The starting Git HEAD was `16423b8`, with substantial later work already present as modified and untracked files.

## Findings and proposed fixes

Priorities below describe iteration order. P1 items block reliance on evidence or hardware use; P2 items prevent complete verification or make maintenance error-prone.

### 1. Full-curve execution can report PASS after no simulation — P1, reproduced

`simulation/diagnostics/full_curve_sweep.py:615–623` aggregates only returned conditions. With no conditions, both `any(...)` calls are false, so the configuration becomes PASS even when the underlying engine is INVALID.

**Reproduction:** Request a nonexistent circuit with one requested nominal corner. The engine logs `status=INVALID`; the wrapper returns `overall_status=PASS` and zero conditions. See `reproduction-results.json`.

**Fix:** Propagate the engine status and reasons; require exact requested-condition coverage and mandatory finite metrics before allowing PASS. Empty, missing, duplicated, incomplete, and invalid conditions must invalidate the configuration. Apply this policy to every diagnostic/report aggregator, including process exit status. Add deliberate missing-circuit, timeout, missing-output, NaN, and partial-coverage tests before accepting new simulation claims.

### 2. A 25 ms positioning failure is explicitly labeled PASS — P1, reproduced

`simulation/diagnostics/channel_characterization.py:271` uses `"PASS" if acq05_pass else "PASS"`. A 25 ms input reports ACQ-05 PASS with a −15 ms margin. Default examples are literal historical numbers and do not independently simulate the behavior.

**Fix:** Correct the false branch and validate finite, nonnegative timing inputs. Test below/at/above 10 ms and invalid values. Label imported historical measurements with their exact source rather than presenting defaults as fresh measurements.

### 3. ADC sequencing produces one trigger edge per point instead of four — P1, reproduced

`firmware/python_controller/sequencer.py:289–309` and `firmware/src/acquisition_sequencer.c:270–290` repeatedly set CONVST high for the four nominal acquisitions. They lower it only when advancing the point. The GPIO helper is a level setter, not a complete pulse (`gpio.py:90–92`, `pvtracer_gpio.c:61–63`).

**Reproduction:** A complete Python sweep produces 60 rising edges for 240 expected conversions while still returning 60 averaged points.

**Fix:** Implement explicit trigger, conversion wait, serial read, and return-to-acquire timing. Generate a distinct hardware-timed pulse for every paired conversion. Test physical edges and read completions against an independent timing model, not helper-call counts. Retain 240 paired raw codes and timestamps; reject missing or stale conversion data.

### 4. The controller bypasses the ADC data path and defaults to the wrong DAC — P1, confirmed in source

`firmware/python_controller/bench_client.py:27–30` defaults to MockHardware and DAC8562, while the schematic baseline is AD5676R. Lines 66–80 receive raw ADC bytes but ignore them, passing ideal mock voltage/current floats into the sequencer. Both channels are sampled regardless of the selected readout mux. This hides quantization, byte-order, mux-selection, calibration, saturation, and stale-data failures. `bench_controller.c:11–56` prints example packets and exits; it does not run a hardware acquisition/control loop. The README's “production-ready” description is unsupported.

**Fix:** Make the board configuration explicit and select AD5676R for this board. Introduce a hardware interface whose controller-facing measurement result contains raw codes, channel identity, timestamps, and validity; decode and calibrate through the production path. Keep ideal terminal truth accessible only to test assertions. Supply actual GPIO/SPI/timer bindings before claiming physical bring-up readiness. Test wrong mux, swapped data, saturation, dropped reads, and corrupted calibration.

### 5. AD5676R software reset sends an invalid data word — P1, datasheet confirmed

`firmware/src/ad5676r.c:58–60` and `firmware/python_controller/ad5676r.py:136–143` emit `60 00 00`. The test at `test_j1_bench_firmware.py:596–599` asserts those same wrong bytes. The device requires command 6, address 0, data `0x1234`, yielding `60 12 34`. See the manufacturer's [Rev E datasheet, Software Reset, page 31](https://www.analog.com/media/en/technical-documentation/data-sheets/ad5672r_5676r.pdf).

**Fix:** Correct both implementations and establish packet fixtures derived independently from the datasheet. Verify reset-select, reference enable, gain, power-down, and actual output behavior with bus capture and a meter when hardware exists.

### 6. The default sweep exceeds 100 ms and can skip a required state action — P1, reproduced/source confirmed

The sequencer advances from the current tick (`sequencer.py:321–325`; C lines 304–310), accumulating 100 µs scheduler rounding over a nominal 1666 µs point period. A default sweep's first DAC update to last accepted sample is **101800 µs**, exceeding ACQ-01's 100000 µs. Late ticks can also jump over the entire 500–1000 µs switch-actuation branch and enter SWEEP without performing the switch (`sequencer.py:239–264`; equivalent C code lines 204–231).

**Fix:** Schedule against absolute deadlines and timestamp actual DAC updates and ADC apertures. Make switch completion an explicit state-entry prerequisite. On missed timing, invalidate or abort; do not catch up by recording stale measurements. Test jitter, delayed ticks, skipped intervals, counter wrap, and last-sample timing in both C and Python.

### 7. Return switching is time-based rather than measured-safe; the protocol conflicts with ACQ-06 — P1

`sequencer.py:239–252` and C lines 204–217 actuate the return switch at the first dwell tick without requiring the measured current to be near zero. The current is logged after actuation. The claimed cutoff dwell is an open-circuit-like preparation, while specification ACQ-06 explicitly forbids introducing an open-circuit dwell to change paths.

**Fix:** First choose a transition that satisfies the existing scientific and transient requirements. Prefer controlled transitions at attainable targets if feasible. If a cutoff interval is scientifically necessary, treat it as a proposed protocol revision with quantified history effects. Then implement measured preconditions, timeout, hysteresis, sample invalidation, verified switch completion, and full restoration. A fixed cutoff voltage cannot guarantee zero current for unknown Voc and relaxation behavior.

### 8. Safety checks are not an independent watchdog and miss invalid readings — P1

The C supervisor checks heartbeat only when `last_heartbeat_time_ms > 0` (`safety_supervisor.c:52–57`), so a valid heartbeat at boot time zero disables that check until another feed. Both NaN currents pass the overcurrent comparison at lines 60–63. The retained C reproduction reports healthy after 2 s silence following a heartbeat at zero, and healthy for NaN/NaN currents. The bench sweep loop feeds its own heartbeat (`bench_client.py:104–106`), so that feed does not establish host health. Calling a supervisor from the acquisition loop cannot end a sweep when that loop stalls, as STATE-02 requires.

**Fix:** Represent heartbeat initialization separately from its numeric timestamp; reject stale/nonfinite measurements; separate host heartbeat from local-loop progress. Provide an independent timer/interlock and verified load inhibition, with fault recovery ordered as required by STATE-02. Zero terminal command alone must not be assumed to mean “load off” in this sink circuit. Exercise stalled scheduler, stuck-high control, communications loss, invalid ADC data, duplicate requests, and reset during a sweep.

### 9. MPPT can remain stuck indefinitely at its starting voltage — P1, reproduced

The P&O implementations perturb only after a detected power change (`sequencer.py:83–91`; C lines 134–145). Under constant illumination, an unperturbed off-MPP operating point supplies no power change, so the initial perturbation never occurs. The Python controller remains at 800 mV after 10 s. There are also C/Python differences in low-current thresholds and clamps.

**Fix:** Introduce an explicit perturb/settle/measure cycle or independently tested incremental conductance controller. Use measured power changes with irradiance-change handling, calibrated noise deadbands, attainable bounds, and low-light states. Test convergence from several off-MPP starts, illumination ramps/steps, dark recovery, noise, and sweep interruption. Evaluate the controller that will actually run; the separate simulation prototype is useful research but does not verify these firmware implementations.

### 10. The board's plane generation is invalid, and routing closure is overstated — P1

`hardware/route_wave3.py:171–188` emits `filled_polygon` data without a native zone polygon outline. Current board blocks around `PvTracer_RevA.kicad_pcb:27730` follow that pattern. The hardware reviewer loaded the board through KiCad and found zero zones. Fresh DRC reports 298 unconnected errors and 99 dangling vias. `docs/notes/critical_routing_wave3_h3.md:7,199–205,223` nevertheless declares CLOSED/PASS and zero DRC errors.

**Fix:** Replace handwritten zone serialization with the native KiCad API or a correctly validated native representation. Reload after save, assert the expected zones exist with nonzero outlined/filled areas, refill, and run full DRC. Synchronize schematic net names/footprints before continuing routing. Treat the present placement/routing as an intermediate artifact. The Oct-30 plan already defers layout until analog verification; repair the generator's correctness now, but defer expensive routing completion until the circuit is stable.

### 11. Passing stabilization tests exercise candidates that are not adopted — P1

The adopted config uses P 100 kΩ/47 nF/RZ 3.3 kΩ and T 20 kΩ/22 nF/RZ 0 (`simulation/config/channels.json`). M1/M2 instead use `channel_p_stabilized.cir` with 232 kΩ/470 nF/RZ 470 Ω/CDIFF 10 pF (`test_m1_m2_perovskite_stabilization.py:40–54`); M3 uses `channel_t_stabilized.cir` with 232 kΩ/470 nF/RZ 910 Ω (`test_m3_tandem_stabilization.py:35–47`). These are distinct designs. The fresh adopted-P results in the baseline table are failures.

**Fix:** Generate every diagnostic from an explicit configuration containing circuit identity, profile values, model hashes, and overrides. Run adopted and candidate circuits side by side. Do not assume a more heavily compensated candidate is acceptable merely because damping improves: check actual adjacent-step voltage/current settling, endpoint compliance, VBIAS rejection, and coupled disturbance. Keep all candidates as candidates until reviewed and atomically adopted into schematic/config/shared circuit/design intent.

### 12. Return-switch PASS does not establish a loaded transition — P1, freshly reproduced

`return_switch_study.py:98–111,156` uses the older `channel_rsource.cir` and obsolete tandem values. The soft-ramp waveform has no restoration unless explicitly requested (lines 132–143). Scoring checks deviations from local baselines but never requires initial target tracking/current (lines 191–245).

Fresh default decks already sit near Voc before the ramp: P 1.200770 V versus 0.800 V commanded, T 5.203256 V versus 3.500 V commanded at 1.9 ms. Both still report PASS. Thus the test is not demonstrating a loaded channel changing paths. Slow control edges and linearized output also require review before claiming resolution of much faster break-before-make/charge-injection events.

**Fix:** Use adopted circuits; establish and verify a settled attainable hold with finite sink current; check both transitions and restoration against the original operating target; export load current and gate state. Capture extrema at a timestep appropriate to the fastest modeled switching mechanism, and demonstrate timestep/tolerance agreement.

### 13. Acceptance limits have drifted from the authoritative specification — P1

* `screening/limits.py:254–274,800–815` permits settled victim disturbance `max(1 mV, 0.05% Vterm)`, allowing 2.2355 mV at 4.471 V. Specification DYN-04 at line 132 requires 1 mV from 1 ms onward.
* `docs/iteration-plan-2026-10-30.md:70–72` substitutes ±0.1% voltage full scale and a high-capacitance exemption for DYN-02's ±0.5 mV and ±0.05% current FS within 1 ms. The plan cannot silently revise the specification.
* `docs/bench-test-plan.md:11` and later text contemplate a 40 mV tandem endpoint; ACC-04 requires 0–3 mV at stated maximum current and ±5 mV at electronics full scale.
* Specification line 124 says “up to 1 µF per ENV-05,” while ENV-05 and the fast-operation envelope include 10 µF.

**Fix:** Build a requirement-to-limit ledger with a baseline revision/hash and exact scope. Restore current limits in implementations, or document a proposed requirement revision separately for review. Every report should show measured value, current limit, margin, configuration identity, and coverage. Tests that merely assert the same relaxed number do not establish agreement with requirements.

### 14. The new plan specifies the wrong bypass-current correction — P1 before implementation

`docs/iteration-plan-2026-10-30.md:269–272` proposes subtracting `VMEAS/(R1+R2)`. Specification lines 82–87 instead require adding positive sense-network current, calculated from `(V(CELL+) − VBIAS)/(R1+R2)` under its stated ideal-network assumptions. VMEAS includes offset and gain and is not the positive-terminal voltage. Current C decoding currently reports shunt current (`ads8866.c:23–30`) without the full CAL-01–04 calibration/total-current pipeline.

**Fix:** Correct the plan before implementing N3. Derive correction sign and common-mode dependence from terminal KCL, retain calibrated network values, and include uncertainty/leakage. Use an independently imposed source current and terminal voltage to test hold/sweep/common-mode cases, rather than an encoder and decoder sharing the same assumption.

### 15. Bench instructions use ambiguous physical test-point numbers — P1 before bench use

The observability register distinguishes physical TP8=GND, TP7=GND_SWEEP, TP3=VCOMP, and TP4=3V3_A (`bench-test-plan.md:104–112`). The procedure later directs measurements between TP3 “GND” and TP4 “GND_SWEEP” (`187–194`), using legacy functional aliases as though they were physical references.

**Fix:** Use only physical reference plus net name in every procedure step; generate the register from a fresh netlist and verify each instruction against it. Review all resistance/voltage expectations against the current topology. Do not apply the current procedure to a physical assembly until this reconciliation is complete.

### 16. Screening has both a false-failure endpoint and an unsupported-source power metric — P2

`screening/matrix.py:208–226` applies a global 3 mV upper bound to a trace commanded first to 50 mV and then zero. `screening/metrics.py:564–579` evaluates extrema over the observation horizon, so correctly tracking the first command can fail an endpoint-only requirement. Separately, `metrics.py:548–552` computes a Norton continuous-power formula using `source.resistance_ohm` even for supported single-diode sources; requesting that metric with a single-diode source can become INVALID.

**Fix:** Add explicit per-metric point/window selection. Keep whole-window reverse-voltage/transient checks separate from final-point ACC-04. Dispatch optional analytic references by source type or omit the continuous analytic comparison when unavailable; sampled Pmax can still be checked against time-aligned terminal truth.

### 17. Test and documentation structure obscures the current state — P2

The adoption parity test reads static `tests/fixtures/channel_netlist.xml` (`test_g1_g2_adoption.py:25,66–75`); it does not export the current schematic. Some hardware “test” files are print-only diagnostic scripts. Full-curve CLI point/duration options are printed but not forwarded to execution (`full_curve_sweep.py:945,952–964`), while duration is hardcoded PASS at lines 503–505. Older README/architecture/verification text still describes no PCB, no firmware, or earlier component counts and work plans. Many exploratory decks/scripts and build artifacts are untracked.

**Fix:** Separate unit tests, integration checks, analog screening, and qualification evidence. Add a fresh-export parity check while retaining small static fixtures for parser unit tests. Turn geometry/routing requirements into assertions or clearly rename scripts as diagnostics. Remove unsupported CLI options or wire them through and measure actual timing. Update the documentation entry points around one current status ledger after the evidence corrections above.

## Dependency-ordered next iteration

| Package | Deliverable | Exit condition |
| --- | --- | --- |
| I1: Evidence integrity | Shared status/coverage policy; fixes for empty PASS, unconditional PASS, endpoint scope, power-source dispatch, actual duration | Deliberately broken fixtures produce FAIL/INVALID and nonzero exits; all requested conditions accounted for. |
| I2: Requirements and board identity | Current requirement/limit ledger; explicit adopted/candidate configs; fresh schematic comparison; corrected bench aliases and N3 equations | One reproducible identity for each run, no unexplained limit drift, no stale fixture used as current-hardware evidence. |
| I3: Controller correctness | AD5676R reset/defaults, production raw-code path, real conversion pulses, absolute timing, ordered return state machine, watchdog design, MPPT startup | Both implementations pass independent protocol/fault tests; 240 distinct paired conversions, complete 60-point curve within 100 ms, valid protection behavior. |
| I4: Adopted analog baseline | Finite P/T operating-point, loop, transient, endpoint, acquisition and victim-channel results using current config | Every attempted point has a justified PASS/FAIL/INVALID; no stability score at an invalid bias. Publish failures before tuning. |
| I5: Circuit iteration | Compare existing stabilized candidates and any revised topology against I4 under unchanged requirements | Margin across operating points, realistic source impedance/capacitance, readout settling and coupled dynamics; independently rerun winning candidate. |
| I6: Atomic adoption and physical repair | Adopt reviewed values across all sources; native valid zones; schematic/PCB synchronization; routing and package review | Fresh identity audit, ERC, full DRC/unconnected/parity checks, and parasitic-informed reruns. |
| I7: Release evidence | Deterministic corners, fault/power/SOA/error budgets, randomized campaign, assumptions register, usable bench procedure | All applicable Gate A evidence exists and is traceable; bench-only requirements remain explicitly untested. |

I1 and the firmware portions of I3 can proceed independently. I2 must precede trustworthy I4/I5 comparisons. Repairing invalid zone creation can happen now, but finish routing only after I5/I6 schematic choices settle. Do not start a large randomized campaign while evidence aggregation or nominal operation is broken.

## Extended testing with the highest value

1. **Evidence-failure tests first:** missing circuit, empty conditions, missing waveform column, stale file, timeout, nonfinite metric, invalid bias, absent AC crossing, partial coverage, and CLI failure propagation. These protect every later result.
2. **One adopted-circuit smoke matrix:** P/T; both return modes; low-voltage, MPP, near-cutoff and endpoints; 1 nF/10 nF/100 nF/1 µF/10 µF; actual profile values and model hashes. Gate loop analysis on measured bias and label unattainable states. Use artificial rectangular sources separately from realistic IV curves.
3. **Paired dynamics and readout:** ordinary adjacent steps in both directions, large positioning/return, current and voltage settling, 0↔stated-max/full-scale load, shared rails, both aggressor/victim directions, and actual mux/ADC activity. Hold the DYN-02 reference to the settled electronics response; report physical cell relaxation separately.
4. **Controller traces and hardware-emulation faults:** pulse widths, conversion completion, SPI framing, mux ownership, raw-code provenance, sample ages, missed deadlines, scheduler stall, boot-zero heartbeat, NaN/stale ADC, communication loss, stuck-high controls, and reset during each state. Add hardware bus capture when a backend exists.
5. **Calibration/error/model work:** nominal calibration retained across corners; separate command/readout/current transfer functions; terminal-KCL current correction; bounded INA190 behavior at 3.3 V and temperature; reference correlation, converter INL/noise, input leakage, resistor drift, shunt heating, actual package pin maps and MOSFET DC linear SOA. The current nominal INA190 macromodel cannot close these limits.
6. **Numerical and physical corners:** supply/temperature/harness endpoints, adverse correlated component/leakage/device variations, and extracted PCB impedance. Halve timestep and tighten tolerances 10× on worst cases, verify metrics/classification stability, and compare integration methods on suspect ringing. Run the specified reproducible statistical campaign only after deterministic coverage passes.
7. **Scientific performance:** off-MPP convergence, illumination changes, dark recovery, interrupted tracking, complete sampled curves with timestamps/statuses, Isc fit residual and extrapolation uncertainty, and forward/reverse/scan-rate dependence on actual coupons. Treat near-Voc loaded points correctly and retain preconditioning history.

The readout acquisition diagnostic deserves retention: its fresh numerical-integrity comparison is a useful example of narrowly stated evidence. Extend it with bounded mux/ADC injection, leakage, reference demand, converter errors, and calibrated end-to-end uncertainty rather than discarding a useful scoped test.

## Cleanup after preserving the evidence

* Save a reviewed source snapshot of the existing modified/untracked work before reorganizing. The last commit alone does not capture the current project. Review changes in small coherent batches; this review did not commit or delete user work.
* Keep active adopted circuits and explicitly registered candidates easy to identify. Consolidate repeated hardcoded profile dictionaries into generated configuration, then move obsolete experiments to a documented archive after confirming dependencies.
* Ignore/remove generated `.o`, executables, libraries, scratch waveforms and CAD exports from source control as appropriate; retain curated evidence with manifests. Keep local simulation outputs distinct from versioned verification summaries.
* Add repeatable entry points for unit tests, fresh schematic audit, adopted-circuit smoke tests and full PCB checks. A future CI run should show these as separate jobs, with explicit dependency skips and retained failure artifacts.
* Rewrite README/status links around this plan and a requirement ledger; mark older iteration notes as historical or superseded instead of silently mixing their completion claims.

The most useful immediate engineering investment is to make every PASS trustworthy and establish the current circuit's measured margins. That gives subsequent compensation, headroom, protection, and layout changes a defensible target and prevents the same apparent closure from being rediscovered as a failure in the next audit.
