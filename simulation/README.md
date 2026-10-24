# PvTracer simulation development

The simulation framework runs declarative experiments against shared circuit blocks, preserves the exact inputs for every run, and evaluates named waveform data. It uses Python 3.10+ standard-library modules and the ngspice executable. KiCad CLI is needed only for schematic auditing.

From the project root:

For the reusable behavioral screen, start with:

```sh
python3 -m simulation.pvtracer_sim screen list
python3 -m simulation.pvtracer_sim screen run ideal_reference
python3 -m simulation.pvtracer_sim screen run standard_curve_screen
python3 -m simulation.pvtracer_sim screen run standard_curve_screen --adapter pvtracer-perovskite
python3 -m simulation.pvtracer_sim screen recheck /absolute/path/to/screening-run
python3 -m simulation.pvtracer_sim screen plot /absolute/path/to/screening-run
```

This keeps the simulated terminal truth independent from each DUT's reported readings. The standard curve uses 60 voltage commands, four sample acquisitions per command, and a temperature/settling matrix. Its default adapter is a known synthetic model that verifies the screening process. The `pvtracer-perovskite` adapter runs the existing channel model with documented limitations; its result is behavioral evidence, not hardware qualification. The installed INA190 model currently aborts that real-channel run with a timestep failure, reported as INVALID. The older circuit-specific diagnostics remain available below and in [SCREENING.md](SCREENING.md).

`screen plot RUN` renders verified archived paired measurements as PNG and SVG figures with residual panels; use `--condition ID`, `--output DIR`, and `--format png|svg|both` to select conditions, destination, and formats. Matplotlib is an optional dependency listed in `simulation/requirements-plotting.txt`. Plotting preserves the archived verdict and does not rerun the simulator. See [SCREENING.md](SCREENING.md) for archive checks and plot details.

The existing circuit-specific diagnostic commands remain available:

```sh
python3 -m unittest discover -s simulation/tests -v
python3 -m simulation.pvtracer_sim list
python3 -m simulation.pvtracer_sim run --suite subcircuits
python3 -m simulation.pvtracer_sim run --all --jobs 3
python3 -m simulation.pvtracer_sim audit
python3 -m simulation.pvtracer_sim replay /absolute/path/to/a/case-run-directory
python3 -m simulation.pvtracer_sim coverage /absolute/path/to/campaign.json
```

Use `--ngspice /path/to/ngspice`, `--timeout SECONDS`, and `--output /path/to/results` on `run` as needed. `audit` accepts `--kicad-cli`. Runs default to `simulation/runs/`, which is generated data. A campaign has a unique directory and every case has its own unique subdirectory, so parallel processes do not overwrite decks or waveforms. No global working-directory changes are used. The runner disables personal startup files and explicitly selects PSpice compatibility before parsing.

## Code organization

- `config/channels.json`: shared nominal stuffing/model parameter profiles. Cases select a profile and declare explicit experiment overrides.
- `circuits/`: reusable channel and compliance-booster implementations. Stimulus sources belong in case decks.
- `subcircuits/`: shared photovoltaic and harness models.
- `models/`: unchanged vendor model files. Their presence does not establish validity at all operating conditions.
- `cases/*.json`: experiment descriptions, parameter overrides, required outputs, acceptance checks, limitations, and requirement associations.
- `cases/decks/`: fixtures and analyses that instantiate the shared blocks.
- `pvtracer_sim/runner.py`: snapshots, subprocess execution, timeouts, provenance, and result persistence.
- `pvtracer_sim/measurements.py`: strict waveform parsing, metrics, and acceptance evaluation.
- `pvtracer_sim/schematic.py`: fresh KiCad export and scoped channel value/pin comparison.
- `pvtracer_sim/cli.py`: case selection, parallel campaigns, replay, and coverage.
- `tests/`: software regression tests, including an analytical two-pole SPICE circuit that checks loop-gain sign and phase-margin extraction.

The complete case and measurement interface is defined in [CONTRACT.md](CONTRACT.md). The legacy scripts in `scripts/` launch the new suites and propagate their failure status. Old files under `testbenches/` and `output/` remain historical experiments; they are not the active source of circuit truth.

## Generalized screening workflow

For reusable environment-parameterized behavioral checks, use `python3 -m simulation.pvtracer_sim screen list` and `python3 -m simulation.pvtracer_sim screen run EXPERIMENT_ID`. Run `screen list --adapters` to inspect adapter coverage and `screen recheck RUN_DIR` to verify and reevaluate archived waveform evidence without rerunning ngspice. The screening report keeps simulator execution status separate from readout/command acceptance and always leaves qualification `NOT_ASSESSED`.

The legacy `run`, `audit`, `replay`, and coverage commands remain available for existing circuit-specific diagnostics and migration work. Screening adds a common independent Norton-source harness; it does not remove historical diagnostics or imply hardware qualification. See [SCREENING.md](SCREENING.md) for the exact experiment schema, limits, adapter coverage, metrics, archive behavior, and CLI options, and [CONTRACT.md](CONTRACT.md) for the versioned programmatic contract.

## Adding tests or assigning agents

Give each agent a separate case/deck or analysis module. Shared runner, measurement interfaces, and circuit blocks should have one owner during concurrent edits. Agents can run cases concurrently; they should not simultaneously edit the same shared block.

1. Choose the Rev 5 requirement and required verification scope. Record model assumptions and limitations.
2. Reuse the shared circuit and a profile. Put only sources, fault injection, and analysis controls in the fixture. Do not copy the channel into a new deck.
3. Add a JSON case with numeric parameters, unique check IDs, limits with units, and required output files. Record purposeful component changes in the case overrides.
4. Export named data using `set wr_vecnames` and `set wr_singlescale`; end the top-level control block with `quit` before `.endc`. Keep output paths relative to the run directory. Circuit files are trusted executable simulator input, not an OS sandbox.
5. For AC checks, first verify the actual operating point and declare those checks as `prerequisites`. The validated loop convention is `T = -V(return)/V(injected_input)`. Phase margin supports the lag/integrating loop class described in the contract; broader stability claims need a separately validated method.
6. New measurement algorithms need analytical fixtures and malformed/missing-data tests. Do not implement an independent parser or simulator wrapper inside a case.
7. Run the relevant unit tests, the new case, and schematic audit if shared channel values/topology changed. A deliberately changed component or broken output must be detected.

New corner campaigns should expand immutable case mappings rather than edit a deck in place between subprocess calls. Preserve calibration coefficients per virtual board when implementing temperature and tolerance tests. Do not lower a limit merely to obtain a green smoke run.

## Evidence and interpretation

Every case produces `case.json`, `manifest.json`, `stdout.log`, `stderr.log`, waveform files, and `result.json`. The manifest records simulator version/command, original dependency hashes, rendered input hashes, Python version, and runner/measurement code hashes. Replay verifies saved input and case hashes, then uses the archived rendered circuit, independent of current working circuit files. It uses the current framework evaluator and records its code hashes; it does not restore an older Python environment or evaluator. The archived run directory must remain available because compiled includes reference that snapshot; portable bundle relocation is not implemented.

PASS means the declared checks passed. FAIL means usable evidence violated a limit. INVALID means the evidence could not establish a result, including missing output, malformed data, invalid bias prerequisites, missing crossings, simulator errors, or timeout. Both FAIL and INVALID return a nonzero command status. Cases are preserved for diagnosis.

Coverage reports associate evidence with requirements and leave untested requirements `NOT_RUN`. They deliberately do not promote case passes into full Rev 5 qualification. All migrated cases have `qualification: false`. Calibration, converter sampling, coupled channels, corner campaigns, model validity and flight qualification still need their specified evidence.

The schematic audit compares the two channel subsets against a fresh export and records its scope and model substitutions. It does not establish ERC, PCB, package, readout, or booster equivalence. `hardware/verify_connectivity.py` separately performs the full existing connectivity contract and now fails on fresh-export failures or unresolved ERC violations.

## Migrated experiment status

The initial migration includes three PV model cases, a harness check, two booster bleed choices, two channel transient cases, and two channel stability cases. The framework exposes existing electrical limitations: the booster residual and transient checks currently fail; stability analysis lacks a regulated DC bias and is INVALID. These are follow-up circuit/model investigations. They do not invalidate the passing software regression tests or establish that the hardware meets Rev 5.
