# Simulation

The simulation package provides two workflows: reusable behavioral screening and circuit-specific SPICE diagnostics. Run commands from the repository root with Python 3 and ngspice installed. KiCad CLI is only needed for the schematic audit.

Start with the generalized screen:

```sh
python3 -m simulation.pvtracer_sim screen list
python3 -m simulation.pvtracer_sim screen run ideal_reference
python3 -m simulation.pvtracer_sim screen run standard_curve_screen
```

For circuit-specific diagnostics, list cases before selecting one:

```sh
python3 -m simulation.pvtracer_sim list
python3 -m simulation.pvtracer_sim run CASE_ID
python3 -m simulation.pvtracer_sim audit
```

Run software regression checks with `python3 -m unittest discover -s simulation/tests -v`. Runs are archived under `simulation/runs/`; they contain generated evidence and are not source inputs.

[SCREENING.md](SCREENING.md) describes experiments, adapters, metrics, and archived reports. [CONTRACT.md](CONTRACT.md) documents the circuit-case runner and measurement interfaces. The project requirements and planned verification work are in [the specification](../docs/specification.md) and [the verification roadmap](../docs/verification.md).
