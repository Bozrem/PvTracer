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

Additional general metrics may be added with tests and documentation. Add new measurement kinds with analytical fixtures and malformed-data coverage.

## Generalized screening

Behavioral screening uses a separate strict experiment schema, common Norton-source harness, adapter interface, and archived evidence format. Its commands, experiment fields, metrics, adapter coverage, and archive semantics are documented in [SCREENING.md](SCREENING.md). Screening qualification remains `NOT_ASSESSED`.
