# Simulation implementation contract

This is the shared interface for the simulation framework. Python uses the standard library; `python3 -m simulation.pvtracer_sim` is the entry point from the project root. Module imports also support the legacy launchers through that package name.

## Case definition (JSON-compatible)

- `schema_version`: 1
- `id`: stable lowercase identifier containing letters, digits, underscores, dots or hyphens
- `description`: human-readable purpose
- `deck`: path relative to `simulation/`
- `parameters`: numeric values substituted into `${NAME}` placeholders using `string.Template`; no arbitrary SPICE statements
- `requirements`: list of Rev 5 IDs to which this experiment supplies evidence
- `qualification`: boolean; false for migrated exploratory/subsystem cases
- `limitations`: list of material model/scope limitations
- `required_outputs`: list of relative output filenames written inside the run directory
- `checks`: list of measurement definitions (below)
- `timeout_s`: positive timeout, default 60 seconds
- `seed`: optional integer
- `expected_status`: optional string, `"PASS"` | `"FAIL"` | `"INVALID"` (defaults to `"PASS"` if omitted)

Case files live in `simulation/cases/*.json`; one file contains one case. Case loading/selection belongs to the CLI. The runner receives the already loaded mapping. No silent parameter or acceptance-limit fallback is permitted.

## Runner API

`run_case(case, *, simulation_root, output_root, executable=None, timeout_s=None) -> dict`

Implemented in `runner.py`. Each invocation creates a unique directory, snapshots inputs, resolves includes to the snapshot, writes `case.json`, `manifest.json`, `stdout.log`, `stderr.log`, and `result.json`, and runs ngspice without changing the parent process working directory. Missing includes and failed/nonconvergent/incomplete simulator execution are INVALID. Top-level control blocks shall end with `quit` immediately before `.endc`; require zero exit and the normal ngspice completion marker. Never broadly ignore a nonzero exit. Use `ngspice -n -D ngbehavior=psa -b` to configure compatibility before deck parsing without changing HOME or reading caller startup files. Snapshot all circuit/model dependencies recursively, preserve bytes, hash them, and record the executable/version and exact command. All generated result paths are inside this run. No shared temporary decks or output files.

After execution validates, call `measurements.evaluate_case(case, run_dir)`; final status is PASS, FAIL, or INVALID. No checks means INVALID. Include `run_dir`, `case_id`, `qualification`, `requirements`, `limitations`, and `schema_version` in the final report. Evaluation failures remain a readable result, not a false pass. Write result JSON atomically. Preserve failed runs and bounded timeout diagnostics. The runner must return INVALID for malformed inputs where practical; it must never return PASS on an exception.

When `expected_status` is `"FAIL"`, if the simulation execution and measurement evaluation fail as expected, the case verdict is marked PASS (meta-test passed) with `actual_status: "FAIL"` and `expected_status: "FAIL"`. If it unexpectedly passes, the verdict is FAIL with `actual_status: "PASS"` and `expected_status: "FAIL"`. If the simulator crashes or input is malformed, it remains INVALID.

## Measurement API and initial check kinds

`evaluate_case(case, run_dir) -> {status, metrics, reasons}` in `measurements.py`.

Use ngspice ASCII `wrdata` with `set wr_vecnames` and `set wr_singlescale`. Datasets have a named scale column and named numeric columns. Reject nonfinite, malformed/truncated rows, duplicate names, non-increasing scales (except a single operating-point row), absent vectors, and missing time/frequency coverage. Do not silently skip malformed rows.

Each check has a unique nonempty `id`, `kind`, `file`, `unit`, `operator` (`le`, `ge`, or `abs_le`), `limit`, and optional `requirements` and `prerequisites` lists. A prerequisite names an earlier check ID; if it is missing or did not PASS, the dependent check is INVALID. Each metric records value, limit, operator, units, margin, status, and evidence file.

Initial kinds:

- `value`: column `vector` interpolated at `at` on column `scale`.
- `delta`: same vector, value at `at` minus value at `baseline_at`.
- `minimum` / `maximum`: vector extrema over inclusive `[start, end]`.
- `iv_isc`: current `vector` interpolated at scale value zero.
- `iv_voc`: scale location of a positive-to-negative current crossing; reject missing/ambiguous crossings.
- `phase_margin`: `real_vector`, `imag_vector`, `scale` are the complex negative-feedback loop gain T and frequency. The supported lag/integrating-loop convention requires initial unwrapped phase in `(-180, 0]` degrees and gain coverage from above unity to below unity. Compute the minimum `180 degrees + arg(T)` over all unity crossings using log-magnitude/log-frequency interpolation. Reject positive or improperly wrapped crossing phase; missing crossings are INVALID, not stable by default. This method supports lag loops including `T=K/(s*(1+s/p))`; lead or nonminimum-phase cases whose initial phase lies outside that interval require a separately validated method. Diagnostic fixtures establish both the integrating-loop and wrong-return-sign behavior.
- `crossover`: same inputs and phase convention, highest unity-gain crossing frequency.
- `settling`: vector relative to explicit `target`, `band`, `step_at`, and `end`; return earliest elapsed time after which all values remain in-band through end. No settling is FAIL (with a finite lower-bound metric and explanatory reason), insufficient window is INVALID.

Additional general metrics may be added with tests and documentation. The migration agent and measurement agent shall coordinate any needed schema extension directly.

## Ownership during initial implementation

- Core agent: `pvtracer_sim/runner.py`, `tests/test_runner.py`.
- Measurement agent: `pvtracer_sim/measurements.py`, `tests/test_measurements.py`.
- Migration agent: `circuits/`, `cases/`, `config/` except schematic contract, legacy wrappers in `scripts/`.
- Primary agent: package entry points, CLI, coverage, schematic consistency checks, documentation, integration.

Keep vendor model files unchanged. Preserve historical outputs. Existing hand-written decks become clearly labeled exploratory references after migration. A passing migrated test is not a Rev 5 requirement sign-off.

## Generalized screening contract (schema version 1)

The screening workflow is an additional shared-harness API. It preserves the circuit-specific diagnostic API above. See [SCREENING.md](SCREENING.md) for the user guide, full example, current adapter descriptions, coverage limitations, metric interpretation, and command options.

An experiment is a JSON-compatible mapping with `schema_version: 1`, safe unique `id`, `adapter`, optional `description` (default `""`), `source`, `protocol`, nonempty `conditions`, `limits`, and optional `adapter_parameters`. The strict normalizer rejects unknown keys, duplicate IDs, nonfinite values, booleans as numbers, and invalid timing. Source fields are `isc_a >= 0`, `resistance_ohm > 0`, and optional `capacitance_f >= 0` (default `0`). Protocol fields are required `commands_v`, `point_period_s > 0`, and `transition_s > 0` with `transition_s < point_period_s`; optional `initial_voltage_v` and `precondition_s` default to `0`, and optional strictly increasing nonnegative `sample_offsets_s` defaults to `[0]`.

Every condition requires unique `id`, finite `temperature_c >= -273.15`, `supply_v >= 0`, `settle_s >= 0`, and positive `max_timestep_s`. `seed` defaults to integer `0`; `parameters` defaults to `{}`. Adapter parameters and condition parameters are JSON-compatible objects; condition parameters override experiment-level adapter parameters. The protocol's initial command is held during preconditioning. Point `i` starts at `precondition_s + i * point_period_s`; its samples occur at that start plus the condition settling delay and each configured offset. Samples must follow transition completion and precede the next transition. The final point retains its full observation period. The declared maximum timestep must resolve the shortest transition, spacing between sample offsets, gap after transition completion to the first sample, and gap from the last sample to the next command.

Required limits `voltage_readout_v`, `current_readout_a`, and `command_v` each contain exactly nonnegative `absolute` and `relative` values. The error allowance at a reference `x` is `absolute + relative * abs(x)`. Optional `isc_a`, `sampled_pmax_w`, `raw_voltage_readout_v`, and `raw_current_readout_a` use the same form. Optional `terminal_min_v` and `terminal_max_v` are scalar bounds; optional `settling_band_v` and `settling_limit_s` are a nonnegative scalar pair, with positive time limit strictly shorter than the point period. An Isc limit requires zero source capacitance in v1.

`protocol.build_schedule(experiment, condition)` returns scheduled points, a command PWL, and `stop_s`. `adapters.render_deck(...)` composes the DUT-specific command transfer and actual readouts with the common Norton cell, independent zero-volt terminal current probe, transient analysis, and canonical named trace. The common truth sensor is not a DUT readout substitute. `metrics.evaluate_trace(experiment, condition, schedule, data)` returns `{status, metrics, samples, reasons, coverage}`. It validates finite equal-length columns, strictly increasing time, complete schedule horizon, and trace spacing against the declared timestep.

Voltage and current readout acceptance uses the average of paired acquisitions at each scheduled point, compared with simultaneous terminal truth. Raw acquisition errors remain in samples; the optional raw limits independently check individual acquisitions, so cancellation can pass the averaged requirement yet fail the raw requirement. The `command_v` metric compares actual terminal voltage against the scheduled command. Isc requires one exact zero or strict adjacent sign bracket in both measured and truth curves and additionally checks the static Norton `I0`; there is no extrapolation or nearest-to-zero substitution. Isc acceptance is invalid for dynamic cells with capacitance. When declared, sampled Pmax is the maximum across sample groups of `mean(V) * mean(I)` for both DUT and truth. Analytic `I0^2 R / 4` is reported with sampled Pmax as a separate continuous equilibrium reference, not the sampled acceptance oracle. Terminal extrema use the recorded trace from the first command start through the final stop, excluding preconditioning; they describe observed numerical extrema only. Coverage records observed/required trace start and whether preconditioning was fully observed. Settling is measured from each transition start to the command target, must remain in band to the observation horizon, which must extend beyond the settling limit, and cannot be established by one final-boundary in-band value.

Each metric records its observed value, limit, signed margin, and status. For error checks, `value` is the absolute error at the worst-margin point, so its `limit` and `margin` describe that same point. `maximum_absolute_error` separately records the largest absolute error over all points. These can occur at different points when relative allowances vary; both the worst point/error and the largest observed error are retained. Do not average errors over points or conditions. A settling result without a sustained in-band suffix reports the observed horizon as a finite lower bound and fails. Invalid endpoints or evidence make screening `INVALID` without discarding independently failed checks.

`screening.engine.run_experiment(...)` keeps raw simulator completion under `simulation_result` and behavioral acceptance under `screening_result`. It archives normalized and submitted experiment inputs, schedules, adapter metadata, generated decks, simulator/waveform evidence, hashes, per-condition outcomes, and `screening.json`. Aggregate reports preserve the condition with minimum signed margin separately from the condition with maximum observed absolute error. Qualification remains `NOT_ASSESSED`. A JSON command-line experiment also preserves the submitted source bytes; mapping-only calls do not claim file-byte provenance.

`screening.engine.reevaluate(run_dir, output_root=None)` verifies the archive manifest and reevaluates saved waveforms using the current evaluator. It does not run ngspice or consult live circuits. Compiled includes retain absolute snapshot paths, so moving the archive is unsupported. The manifest detects changes but is not a signed attestation. All capability and model-coverage limits in [SCREENING.md](SCREENING.md) remain in force; a declared condition variable does not affect a model unless its adapter implements that behavior.
