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

Focused iteration diagnostics are available as modules:

```sh
python3 -m simulation.diagnostics.model_initialization
python3 -m simulation.diagnostics.readout_acquisition
python3 -m simulation.diagnostics.booster_response
python3 -m simulation.diagnostics.booster_feedback
python3 -m simulation.diagnostics.channel_transient
python3 -m simulation.diagnostics.channel_integral
```

The initialization diagnostic deliberately retains unresolved simulator failures.
The readout diagnostic uses the normal case runner and compares timestep and
tolerance settings. The booster diagnostic compares the existing circuit with
an unreleased C6 candidate and reports loop failures separately from finite
transient measurements. These commands do not authorize fabrication. See the
[iteration evidence](../docs/iteration-evidence.md) for scope and current findings.

[SCREENING.md](SCREENING.md) describes experiments, adapters, metrics, and archived reports. [CONTRACT.md](CONTRACT.md) documents the circuit-case runner and measurement interfaces. The project requirements and planned verification work are in [the specification](../docs/specification.md) and [the verification roadmap](../docs/verification.md).
