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

Use `node analysis/cli.cjs` (`list`, `inspect`, `compare`, `waveform`) to
query saved runs, check comparability, and slice waveforms instead of writing
ad-hoc parsing scripts.
