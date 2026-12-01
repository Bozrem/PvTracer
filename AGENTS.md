# PvTracer circuit iteration

Use the SPICE characterization workflow in `simulation/README.md`. Circuit
changes go in netlists and their adapters, using the boundary in
`simulation/CIRCUIT_API.md`. Compare candidates with the same fixture,
conditions, and seed. Report measured values and where they occurred.

Routine circuit iteration uses the existing experiments. Changes to the
measurement definitions, observation windows, or reference circuits are
framework changes and should be discussed separately from circuit tuning.
Keep the few framework checks focused on independent known values and
deliberately defective reference circuits. The engineering requirements in
`docs/specification.md` are separate from characterization output.

## Toolchain and environment

- Run static checks and tests with `make check` and `make test` (or `make test-py` / `make test-js`).
- On macOS non-login shells, ensure `/opt/homebrew/bin` is on `PATH` so
  Python 3.10+, `ngspice`, and `node` resolve instead of `/usr/bin/python3`
  (3.9.6), or use `make runs`, `make inspect RUN=...`, `make compare BASE=... CAND=...`,
  and `make matrix DIR=...`.

## Repository and workflow conventions

- Active baseline adapters live in
  `simulation/circuits/{perovskite,tandem,silicon,booster}.json` (sharing
  `channel.cir` and `booster.cir`); candidates live in
  `simulation/circuits/candidates/`.
- Generate new parameterized candidate `.cir`/`.json` pairs with
  `python3 -m simulation.circuits.candidate` instead of copying boilerplate or
  regex-patching netlists.
- Replay staged decks with extra internal vectors or diagnostic `.options` via
  `python3 -m simulation.recipes.replay_probe`.
- Never run recursive searches (`grep`/`rg`) across `simulation/runs/`
  (gigabytes of staged dependency copies and `.dat` waveforms).
- Start documentation lookups from `docs/README.md` (notably
  `docs/current-iteration.md` and `docs/project-handoff-report.md`).

## Provenance and analysis

- `run.json` records `framework_fingerprint` (derived from non-test files in
  `simulation/characterize/`, `simulation/subcircuits/`, `simulation/models/`,
  and `cell-ranges.json`) and `circuit_fingerprint` (for the DUT netlist and
  its include tree). Always check matching fingerprints, resolved conditions,
  fixture hashes, and seeds before interpreting candidate deltas.
- Use `node analysis/cli.cjs` (`list`, `inspect`, `compare`, `matrix`, `waveform`) to
  query saved runs, check comparability (`--strict`), build trade tables, and slice
  waveforms instead of writing ad-hoc parsing scripts.
