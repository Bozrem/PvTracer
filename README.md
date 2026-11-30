# PvTracer

PvTracer is a solar-cell current–voltage tracer. This iteration develops and
compares analog circuit candidates in SPICE. The experiments report measured
error in volts and amps, time in seconds, and power and energy in SI units.
Circuit measurements have no pass/fail score.

Start with the [current design and open decisions](docs/current-iteration.md),
the [characterization guide](simulation/README.md), and the
[engineering requirements](docs/specification.md).
The previous working tree, including the prototype hardware and controller
sources, is recoverable from Git checkpoint `edd152e`.

Simulation requires Python 3.10+ and ngspice. Node runs the analysis workbench tests. Run these commands from the repository root.

```sh
python3 -m simulation.characterize.cli simulation/circuits/perovskite.json step \
  --from-v 0.6 --command-v 0.5 --precondition-ms 3 --observation-ms 7
python3 -m simulation.characterize.cli simulation/circuits/booster.json load-step
python3 -m unittest discover -s simulation/characterize -v
node --test analysis/test/*.test.cjs
```
