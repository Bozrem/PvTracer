# Generalized screening implementation plan

Status: implemented and integrated after GPT-6.1 Sol review and two GPT-6 Luna implementation waves, 23 October 2026.

## Objective and boundary

Introduce reusable, environment-parameterized behavioral screening without replacing historical circuit-specific diagnostics or changing the circuit to make a test pass. Report measured error envelopes and acceptance margins, not fabrication yield or proven global worst cases. No Canvas is required; documentation and CLI reports are the deliverables.

The adapter maps a DUT to commands and reported voltage/current. A shared harness separately owns the artificial cell and zero-volt terminal-current truth probe. No adapter may substitute that probe for the DUT readout. Initial screening supports a selected single channel; coupled-channel and protection-controller qualification remain explicit unsupported coverage rather than inferred passes.

## Modules and data flow

Add `pvtracer_sim/screening/` with independent contracts/protocol, metrics, adapters and orchestration modules. Keep the existing isolated `runner.run_case`, strict named-waveform parser, legacy CLI commands and diagnostic cases.

1. Load a declarative screening experiment and validate it strictly.
2. Expand its explicit conditions (temperature, supply, settling delay, timestep, seed and DUT parameter overrides).
3. Construct a physical command schedule and sample timestamps. No automatic wait-until-success or adaptive use of truth.
4. Generate one top-level deck per condition. The harness owns a linear Norton cell `I(V)=I0-V/R`, optional cell capacitance, terminal truth and output capture. The adapter provides the DUT, its command transfer and actual readout expressions.
5. Execute through the existing isolated runner and archive the rendered deck and model dependencies. Preliminary legacy checks establish trace validity only; their PASS must never be presented as screening PASS.
6. Evaluate all declared sample windows, compare reported readings to simultaneous terminal truth, calculate endpoint/derived metrics and continuous terminal extrema, and apply independent limits.
7. Save per-condition samples, metric values/limits/margins, actual screening status, model coverage and aggregate maximum observed errors with the responsible condition.

## Frozen collaboration contract (version 1)

Use JSON-compatible dictionaries at module boundaries, standard-library Python only.

Experiment: `schema_version:1`, `id`, `adapter`, `description`, `source:{isc_a,resistance_ohm,capacitance_f}`, `protocol:{initial_voltage_v,commands_v,precondition_s,point_period_s,transition_s,sample_offsets_s}`, `conditions:[{id,temperature_c,supply_v,settle_s,max_timestep_s,seed,parameters}]`, `limits`, optional `adapter_parameters`. `sample_offsets_s` are additional offsets after each condition's settling delay. Reject unknown keys, nonfinite/bool-as-number values, duplicate IDs and impossible timing. Limits are independent acceptance inputs, never fitted to outcomes.

Limits: required `voltage_readout_v`, `current_readout_a`, `command_v`, each `{absolute,relative}` with allowance `absolute + relative*abs(reference)`. Optional `isc_a`, `sampled_pmax_w`, `raw_voltage_readout_v` and `raw_current_readout_a` use the same allowance shape; optional `terminal_min_v`, `terminal_max_v`, `settling_band_v`, `settling_limit_s`. Missing optional metrics remain explicitly not assessed; unbracketed required Isc is INVALID. No extrapolation or nearest-to-zero substitution. For v1, `isc_a` acceptance requires zero cell capacitance; reject nonzero capacitance with an Isc limit. A separately labeled protocol-dependent zero-crossing current may be diagnostic for dynamic cells. Analytic `I0` and `I0^2 R/4` are equilibrium references, never instantaneous dynamic-current acceptance oracles. Settling checks require both band and time limit and enough observation horizon before the next command.

`contracts.normalize_experiment(mapping)->dict`; `protocol.build_schedule(experiment,condition)->dict` returns `points:[{index,command_v,step_at_s,sample_times_s,observation_end_s}]`, `pwl:[(time_s,voltage_v)]`, `stop_s`. The initial COMMAND voltage is held through `precondition_s`; this never assumes actual terminal voltage. `step_at_s = precondition_s + index*point_period_s`. Each command transition starts at `step_at_s`; measurements occur after `settle_s`, relative to that start. Samples occur after transition completion and strictly before the next transition, and maximum timestep must resolve the shortest transition/sample spacing. Every point including the last has a full period observation horizon; `stop_s=precondition_s+len(commands_v)*point_period_s`.

`adapters.get_adapter(id)` returns a declarative `AdapterSpec` or mapping with ID, parameter validation, model coverage/limitations and rendering. `adapters.render_deck(experiment,condition,schedule,simulation_root:Path)->str` returns a complete runnable deck, includes with absolute paths allowed, no subprocesses or file writes. This function is COMMON HARNESS COMPOSITION: adapter-specific snippets are limited to DUT, command transfer and actual readout. The shared function alone adds the source, truth current probe and truth-export expressions. Core harness exports `trace.dat`, scale `time`, canonical columns `command_v truth_v truth_i reported_v reported_i` and optional `supply_power_w`. Export numbers with `numdgt=15`, `wr_vecnames`, `wr_singlescale`; final top-level controls end `quit` then `.endc` and `.end`. The harness's terminal-current probe captures all DUT-positive-terminal current, including readout loading. The Norton source and terminal truth are identical across adapters. Readout nominal coefficients are frozen independently of condition parameter overrides; no implicit per-condition gain refit.

`metrics.evaluate_trace(experiment,condition,schedule,data:dict[str,list[float]])->dict` returns `status`, `metrics` (each `id,value,unit,limit,margin,status`), `samples`, `reasons`, `coverage`. Each sample includes command, timestamp(s), raw paired acquisitions and signed errors, averaged reported and true V/I, signed point errors. Accuracy acceptance uses point averages (matching Rev5); also retain peak raw errors as diagnostics and evaluate per-acquisition acceptance whenever optional raw limits are declared. Do not average errors across points or conditions. Voltage/current readout errors compare matching timestamps; command error uses actual terminal voltage. Isc uses a unique exact zero or strict adjacent sign bracket (deduplicate a shared exact zero), independently for measured and true curves, with static Norton `I0` as an additional independent oracle. Missing/ambiguous required endpoints or nonfinite derived metrics are INVALID without erasing other failed checks. Sampled Pmax is max(mean(V)*mean(I)) for both readout and simultaneous truth; analytic continuous Pmax is separately identified. Extrema inspect the complete observed trace, not averaged samples; these are observed numerical extrema, not a mathematical continuous-time proof. Settling is actual terminal voltage against the scheduled command, measured from transition start, remaining in band through observation_end_s; a single final-boundary in-band point does not establish settling. Validate finite equal-length columns, monotone time, full horizon and actual trace spacing <= declared max timestep (allow numerical rounding). Use the existing strict parser/interpolator where appropriate. Never hide invalid evidence or turn a simulator failure into a successful negative test.

`engine.run_experiment(experiment,output_root,simulation_root,executable=None,timeout_s=None)->dict` validates, executes every condition and returns/persists `screening.json`. Keep raw `simulation_result` distinct from `screening_result`. Record experiment, schedule, adapter metadata and hashes of screening code, source experiment, generated decks, snapshots and waveform evidence. Aggregation reports per-metric observed maxima and worst condition, preserves FAIL/INVALID, and marks qualification NOT_ASSESSED. Replay/re-evaluation must use archived evidence and verify hashes; no live-circuit dependence.

Re-evaluation reuses archived waveforms and records current evaluator hashes; it is not a simulator rerun. Preserve the runner's current absolute archived-include relocation limitation. When a JSON source file is supplied, record its submitted bytes separately from normalized experiment hashing; mapping-only API calls do not claim original byte provenance. Report minimum signed margin and responsible condition separately from maximum observed absolute error. Adapter coverage names which environmental factors affect models and which are unmodeled.

Reviewer decision: retain averaged-point acceptance as specified in Rev5 rather than making every raw acquisition meet the averaged-point bound. To cover the reviewer's cancellation concern without redefining instrument requirements, preserve raw errors and support explicitly separate raw acceptance limits. Alternating-error tests must verify both behaviors.

## Initial adapters and reference circuits

- `ideal`: ideal nonmultiplexed voltage actuation and independently modeled readout; exact Norton expectations.
- `offset`: configurable voltage/current readout offsets and gains plus command offset. Temperature-dependent offsets are explicit synthetic parameters, not vendor fidelity claims.
- `slow`: one-pole readout/actuation delay with known time constant, evaluated against independent RC expectations.
- `compliance`: actuator saturates at an explicit bound; the screening requirement must fail where tracking is requested beyond it.
- `pvtracer-perovskite`: existing shared channel and real differential readout plus INA190 current model. Use a documented nominal fixed transfer and accessible-node bypass-current correction; never use terminal truth in the readout. State missing ADC/DAC quantization, omitted temperature behavior and unqualified calibration. Do not tune existing hardware or claim Rev 5 qualification.

Known-fault fixtures must assert specific metric IDs and numerical error magnitudes, not merely a nonzero run. Include positive and negative offset, threshold-boundary tests, slow settling, compliance, missing zero bracket, malformed evidence, and broken simulator output. For static Norton sources, validate Isc and continuous Pmax analytically; validate sampled Pmax separately from finite-grid error. With capacitance, do not compare instantaneous physical current to an assumed equilibrium current.

## Independent implementation slices and waves

Review first: GPT-6.1 Sol audits this plan, especially oracle independence, command timing, calibration/model limits, endpoint extraction, provenance, and fail-closed behavior. Update this file before implementation.

Wave 1 (three GPT-6 Luna agents; no overlapping file ownership):

1. Contracts/protocol: `screening/contracts.py`, `screening/protocol.py`, `tests/test_screening_contracts.py`; strict schema, schedules and analytical timing checks.
2. Metrics: `screening/metrics.py`, `tests/test_screening_metrics.py`; sample reconstruction, independent errors, endpoints, margins, extrema/settling and malformed-data behavior using synthetic analytical waveforms.
3. Adapters: `screening/adapters.py`, optional `simulation/screening/fixtures/*.cir`, `tests/test_screening_adapters.py`; shared oracle/harness, reference/mutant adapters and existing-channel adapter.

Primary agent owns package init, engine/orchestration, legacy CLI integration and coordination, and resolves contract issues without editing agent-owned files while they work.

Wave 2 (dependent on wave 1): GPT-6 Luna agent(s) implement declarative screening experiments and end-to-end analytical/failure tests; another documents adapter development, limits/coverage, CLI and migration mapping. Primary completes engine/re-evaluation/aggregation and integration.

## Validation and completion

Run legacy software regressions; new contract and measurement tests; actual ngspice positive and specific-failure fixtures; temperature/settling matrices; archived-evidence tampering checks; one live existing-channel screening run (PASS is not required, honest finite FAIL/INVALID is). Verify reports include both observed errors and limits, not only Boolean results. Keep generated runs in unique directories. Document exactly which generalized factors are supported and which remain deferred; keep historical diagnostics available.

## Implementation and review record

- GPT-6.1 Sol reviewed the plan before implementation. Accepted corrections cover dynamic Isc semantics, structural harness ownership, immutable nominal decoding, timing horizons, endpoint ambiguity, margin attribution and archived evidence. The raw-acquisition recommendation was adjusted explicitly above to retain the existing averaged-point requirement while supporting independent raw limits.
- Three GPT-6 Luna agents implemented independent contracts/protocol, metrics and adapter slices. A second wave added experiments/end-to-end tests and workflow documentation. The primary integrated CLI, execution, integrity checking, aggregation and re-evaluation and corrected integration defects.
- A final GPT-6.1 Sol read-only audit identified an RFB_PAR override masked by branch defaults. Both branches now inherit an explicit common override unless a branch-specific override is supplied; a regression test covers this.
- Implemented CLI: `screen list`, `screen list --adapters`, `screen run`, and `screen recheck`. Legacy diagnostics remain intact. Example files live in `simulation/screening/experiments/`; development/schema guidance is in `SCREENING.md`.
- Added a complete `standard_curve_screen`: 60 commands, four acquisitions per command, three temperatures and two settling delays. Its synthetic slow/readout model passed all six conditions. This is framework evidence, not real-board performance.
- Independent Norton and RC expectations validate measured errors numerically. Capacitive-current evidence validates the `-C*dV/dt` term. Signed boundary, malformed/ambiguous evidence, offset, delayed response, compliance and archive-tampering checks cover intended failure paths.
- Trace scope is command start through the final complete command horizon. Preconditioning/startup is explicitly excluded from terminal-extrema qualification; if the first command starts at zero, the trace must cover zero.
- Actual reference fixtures pass; deliberate offset/compliance/slow-response fixtures produce genuine screening FAIL, without expected-status inversion. The existing-channel adapter produces INVALID on an ngspice timestep failure inside the installed INA190 model; no vendor model or hardware topology was changed to conceal it.
- Selected-single-channel screening is implemented. Coupled channels, firmware status/protections, production-distribution campaigns, ADC/DAC acquisition fidelity, thermal/SOA and loop-margin qualification remain explicit future coverage; none is inferred from a screening pass.

Validation evidence is saved in unique directories under `simulation/runs/screening-validation/`. The automated suite includes the 44 pre-existing software tests and the new generalized-screening regressions.

Final validation: all 83 tests passed. The full synthetic standard-curve campaign and an archived-waveform recheck both passed. Running that same campaign with `--adapter pvtracer-perovskite --timeout 10` returned INVALID: cold/nominal cases timed out and hot cases reported simulator/convergence errors. The shorter existing-channel fixture also reported its INA190 timestep error. These are unresolved circuit/model execution limitations, not hidden screening passes or evidence that hardware accuracy failed a finite limit.
