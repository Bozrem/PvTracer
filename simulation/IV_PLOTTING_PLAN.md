# IV curve plotting implementation plan

23 October 2026. User requested this plan followed by GPT-6 Luna implementation.

Status: implemented by GPT-6 Luna, integrated and visually verified by the primary agent. The CLI renders PNG/SVG figures plus an index from verified archives; test archives are generated in temporary directories rather than depending on local simulation outputs. Matplotlib remains an optional dependency.

## Interface

Add `python3 -m simulation.pvtracer_sim screen plot RUN_DIR [--condition ID ...] [--output DIR] [--format png|svg|both]`. Accept an original screening run directory or its screening.json path. Read verified archived experiment/report/schedules through the existing engine integrity helpers; never consult current circuit files or rerun SPICE. Do not modify an evidence archive. Default outputs go in a fresh sibling plot directory, explicitly selected output directories inside the evidence archive are rejected.

Expose `plotting.prepare_plot_data(run_dir, condition_ids=None)` without importing plotting dependencies, and `plotting.plot_archive(run_dir, output_root=None, condition_ids=None, format='both')` for rendering. Keep plotting optional: Matplotlib is lazy-imported only for rendering, with an actionable missing-dependency error. Add `simulation/requirements-plotting.txt`; core simulation remains standard-library Python. No Canvas.

## Per-condition figure

- Main axes: terminal voltage in V, delivered current in mA.
- Dashed source equilibrium reference from the archived Norton parameters, `I(V)=I0-V/R`.
- Independent terminal truth at each accepted point, using saved mean voltage/current.
- DUT-reported mean voltage/current overlaid with distinct markers and line style. Preserve acquisition order rather than sorting or silently interpolating reported points into a different curve.
- Separate residual panels for reported-minus-true voltage and current versus acquisition point, with unambiguous units and optional declared accuracy bounds. These panels explain nearly invisible curve differences.
- Title/subtitle identifies experiment, DUT adapter, condition ID and PASS/FAIL/INVALID. Annotate temperature, supply, settle delay, preconditioning, sample offsets/count, timestep and source I0/R/C. Include condition parameter overrides when present, with wrapping/layout that stays legible.
- For capacitive sources, label the analytical curve as equilibrium reference only; simultaneous terminal samples are the dynamic truth. Never present an equilibrium curve as the dynamic measurement oracle.
- Plot usable samples from FAIL cases; if screening INVALID has complete usable sampled evidence, label it explicitly as diagnostic/INVALID. Skip conditions with no usable evidence and report their reasons. Reject unknown condition IDs and never render empty or fabricated curves. All-invalid selection produces a clear nonzero CLI result.

## Files and verification

Luna owns `screening/plotting.py`, new plotting tests, CLI plotting additions and plotting documentation/optional requirements. Save one PNG and/or SVG per selected plottable condition plus a JSON index describing source archive/hash, condition labels, output files and skipped conditions. An offline HTML gallery is optional if straightforward; no network assets.

Tests must independently verify correct paired data, known offset residuals, equilibrium formula, acquisition ordering, capacitive labeling, invalid/missing samples, condition filters, tampered archives, output-path safety and optional-dependency handling. Rendering tests run in a temporary plotting environment. Primary agent will run regressions, generate real examples from the existing 60-point and deliberate-offset archives, visually inspect PNGs and show at least one image inline in chat. Do not change scientific verdicts, the DUT adapters, vendor models or saved evidence.

Final verification: 96 regression tests pass with Matplotlib, including 13 new plotting tests. The standard-library-only environment also passes (one rendering test correctly skipped). Examples were rendered as PNG/SVG in `simulation/plots/iv-curve-example/` and `simulation/plots/iv-failure-example/` and visually inspected. The latter shows known -20 mV/+500 µA readout errors against the saved source and terminal truth; its archived FAIL status is preserved.
