---
name: candidate-benchmark
description: >-
  Workflow for creating, running, probing, and comparing PvTracer SPICE circuit
  candidates against adopted baselines with matched provenance and conditions.
  Use when asked to tune, evaluate, or compare a channel or booster candidate.
---

# PvTracer Candidate Benchmark

Follow this procedure when developing or comparing a circuit candidate without altering framework measurement definitions.

## 1. Prepare environment
Ensure `/opt/homebrew/bin` is on `PATH` when invoking `python3`, `ngspice`, or `node` in a non-login shell (`Makefile` handles this for `make` targets).

## 2. Create or select the candidate descriptor
* Generate parameterized variants cleanly without copying wrapper boilerplate:
  ```sh
  python3 -m simulation.circuits.candidate <stem> --base <perovskite|silicon|tandem|booster> \
    --set KEY=VALUE --output-dir simulation/circuits/candidates
  ```
* Include the cell profile name (`perovskite`, `tandem`, `silicon`) as a hyphen/underscore token in `<stem>`, or pass `--cell` explicitly to the CLI.

## 3. Run matched baseline and candidate experiments
Execute both the baseline (`simulation/circuits/<build>.json`) and candidate using identical fixture, conditions, numerical controls (`--abstol-a`, `--vntol-v`, `--max-step-us`, `--timeout-s`), and `--seed` (use repeatable grid flags like `--temperature`, `--supply-v`, `--isc-ma`, `--fixture` and `--jobs` rather than ad-hoc bash loops):

```sh
python3 -m simulation.characterize.cli simulation/circuits/tandem.json sweep \
  --temperature 27 --capacitance-nf 1000 --seed 0 --label "Baseline tandem"
python3 -m simulation.characterize.cli simulation/circuits/candidates/<candidate>.json sweep \
  --cell tandem --temperature 27 --capacitance-nf 1000 --seed 0 --label "Candidate tandem"
```

## 4. Verify comparability and summarize deltas
Use the shared analysis CLI instead of writing custom parsing scripts:

```sh
node analysis/cli.cjs compare <baseline-run-dir> <candidate-run-dir> --all-cases --strict
node analysis/cli.cjs matrix <study-dir> --baseline <baseline-run-dir> --strict
node analysis/cli.cjs inspect <candidate-run-dir> --all-cases
```

Confirm `Comparability: MATCH` (matching `framework_fingerprint`, conditions, and simulator settings). Report exact measured values, signed deltas, and point indices or timestamps.

## 5. Slice waveforms or probe internal nodes when diagnosing transients
* Query raw or derived waveform windows without reading full `.dat` files:
  ```sh
  node analysis/cli.cjs waveform <run-dir> --case case-001 --from-ms 20 --to-ms 21.667 \
    --signal terminal_v --signal "Tracking error"
  ```
* To observe internal FET, sense, power, or booster Q1 nodes on an existing staged scenario without altering the original run (`--preset` supports `channel-fet`, `channel-power`, `channel-sense`, `booster-q1`, `coupling-victim`, `coupling-aggressor`):
  ```sh
  python3 -m simulation.recipes.replay_probe <run-dir>/case-001/trace /tmp/probe-out --preset channel-fet
  node analysis/cli.cjs waveform /tmp/probe-out --signal idrain --signal vgs
  ```

## 6. Validate checks before finishing
Run `make check && make test` before finishing.
