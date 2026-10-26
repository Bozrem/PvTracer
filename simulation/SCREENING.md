# Generalized behavioral screening

Generalized screening evaluates a selected DUT channel against a declared command schedule and an independent synthetic photovoltaic source. It reports measured errors and margins for the explicit conditions that were run. It does not establish fabrication yield, a guaranteed global worst case, or Rev 5 qualification. Circuit-specific diagnostics remain available through `run`, `audit`, `replay`, and `coverage`.

From the project root:

```sh
python3 -m simulation.pvtracer_sim screen list
python3 -m simulation.pvtracer_sim screen list --json
python3 -m simulation.pvtracer_sim screen list --adapters
python3 -m simulation.pvtracer_sim screen run ideal_reference
python3 -m simulation.pvtracer_sim screen run standard_curve_screen --adapter pvtracer-perovskite
python3 -m simulation.pvtracer_sim screen recheck /absolute/path/to/screening-run
python3 -m simulation.pvtracer_sim screen plot /absolute/path/to/screening-run
```

`screen run` accepts one or more experiment IDs and the `--all`, repeatable `--experiment FILE`, `--adapter ID`, `--channel-circuit PATH`, `--booster-circuit PATH`, repeatable `--parameter KEY=NUMBER`, `--ngspice PATH`, `--timeout SECONDS`, and `--output DIR` options. Exact option help is available from `python3 -m simulation.pvtracer_sim screen run --help`. Runs are written under `simulation/runs/screening/` by default, in unique directories. A failing experiment is a useful outcome when it demonstrates a known fault; CLI failure status still reflects screening `FAIL` or `INVALID`.

`screen plot RUN` reads a verified screening archive directory or its `screening.json` report and creates PNG and SVG plots in a fresh sibling directory. Use repeatable `--condition ID` to select conditions, `--output DIR` for a new output directory, and `--format png|svg|both` to select formats. The command checks the archive integrity manifest and saved schedule/sample consistency; it does not rerun SPICE or reevaluate the archived screening verdict. PASS, FAIL, and INVALID labels come from the saved report. Conditions with no usable sample evidence are listed as skipped; selecting only unusable conditions is an error. The output `index.json` records the source report and integrity-manifest hashes, generated files, and skipped conditions. Matplotlib is optional for the screening workflow; install `simulation/requirements-plotting.txt` to render plots. The plot overlays the analytical Norton equilibrium curve with saved paired terminal truth and DUT readings, and reports voltage/current residuals in acquisition order. With nonzero source capacitance, the analytical curve is an equilibrium reference; terminal samples remain the dynamic truth.

The built-in experiments are `ideal_reference`, `environment_matrix`, `known_offset_failure`, `slow_settling`, `compliance_failure`, `pvtracer_perovskite`, `capacitive_transient`, and `standard_curve_screen`. The standard curve contains 60 commanded voltage points and four acquisitions per point across three temperatures and two settling delays, using a synthetic slow/offset DUT. Replacing its adapter with `--adapter pvtracer-perovskite` screens the same protocol against the selected physical channel model; incompatible experiment-level parameters for the original adapter are cleared. Use `screen list` to see descriptions and `screen list --adapters` to see live adapter metadata.

## Experiment file contract

Experiment files are JSON objects with `schema_version: 1`. The loader is strict: unknown keys, nonfinite numbers, booleans used as numbers, duplicate IDs, and impossible timing are rejected. Required fields are shown below; only the stated defaults are applied.

```json
{
  "schema_version": 1,
  "id": "example_static_sweep",
  "adapter": "offset",
  "channel_circuit": "circuits/channel.cir",
  "booster_circuit": "ideal",
  "description": "Static readout check over a small command sweep",
  "source": {
    "isc_a": 0.002,
    "resistance_ohm": 500,
    "capacitance_f": 0
  },
  "protocol": {
    "initial_voltage_v": 0,
    "commands_v": [-0.2, 0, 0.2],
    "precondition_s": 0,
    "point_period_s": 0.2,
    "transition_s": 0.01,
    "sample_offsets_s": [0, 0.01]
  },
  "conditions": [
    {
      "id": "nominal",
      "temperature_c": 25,
      "supply_v": 3.3,
      "settle_s": 0.02,
      "max_timestep_s": 0.005,
      "seed": 1,
      "parameters": {}
    }
  ],
  "limits": {
    "voltage_readout_v": {"absolute": 0.01, "relative": 0},
    "current_readout_a": {"absolute": 0.00001, "relative": 0},
    "command_v": {"absolute": 0.02, "relative": 0},
    "isc_a": {"absolute": 0.00001, "relative": 0},
    "sampled_pmax_w": {"absolute": 0.001, "relative": 0}
  },
  "adapter_parameters": {
    "voltage_offset_v": 0,
    "current_offset_a": 0
  }
}
```

`source.isc_a` is nonnegative, `source.resistance_ohm` is positive, and optional `source.capacitance_f` defaults to zero and must be nonnegative. Together they define the common cell `I(V) = I0 - V/R`, with optional terminal capacitance. `protocol.commands_v`, the point period and transition are required. Initial command voltage defaults to zero, precondition time defaults to zero, and sample offsets default to `[0]`. The initial command is held during preconditioning. Each command starts a linear transition at `precondition_s + index * point_period_s`; the following point begins one period later. Sample times are each point's transition start plus the condition's `settle_s` plus each configured sample offset. Samples must follow transition completion and finish before the next command. Each point, including the last, is observed through the end of its full period. The trace must cover from the first command start through the final stop, within the declared timestep tolerance. A nonzero precondition excludes the earlier startup segment from this command-observation horizon.

Each condition requires a unique `id`, `temperature_c`, `supply_v`, `settle_s`, and positive `max_timestep_s`. `seed` defaults to integer zero and `parameters` defaults to an empty object. A seed is recorded as input provenance; it does not imply that an adapter draws random values or models a distribution. Temperature must be at least absolute zero; supply and settling delay must be nonnegative. The time step cannot exceed the shortest transition, spacing between sample offsets, gap from transition completion to the first sample, or gap from the last sample to the next command.

The required readout limits are `voltage_readout_v`, `current_readout_a`, and `command_v`; each is an object with exactly `absolute` and `relative`, both nonnegative. At a point with reference `x`, the allowed error is `absolute + relative * abs(x)`. Required limits are acceptance inputs chosen before looking at a run; the tool never fits them to the output.

Optional limits are:

- `isc_a`, `sampled_pmax_w`, `raw_voltage_readout_v`, and `raw_current_readout_a`: the same `{ "absolute": number, "relative": number }` form.
- `terminal_min_v` and `terminal_max_v`: scalar bounds on the minimum and maximum observed terminal voltage. A minimum must be at least its bound; a maximum must be at most its bound.
- `settling_band_v` and `settling_limit_s`: scalar values that must be supplied together. Both are nonnegative, and settling time must be positive and fit in each point's observation period.

Optional measurements without limits are recorded as not assessed. An optional metric that is declared but cannot be computed makes that condition `INVALID`; it does not erase independent failed checks. An explicit experiment-level `adapter_parameters` object may provide numeric adapter settings, and a condition's `parameters` override those values for that condition. Adapter keys and physical validity are checked by the selected adapter. An optional `channel_circuit` field specifies the channel subcircuit file as a path relative to `simulation/` (e.g. `circuits/candidates/channel_type2.cir`). It defaults to `circuits/channel.cir` when omitted. The path must be safe (relative and non-escaping). When running channel adapters (`pvtracer-perovskite` or `pvtracer-tandem`), allowed adapter parameters are derived from the selected subcircuit's `.subckt PVTRACER_CHANNEL ... PARAMS:` declaration and any explicit `* PARAMS:` declarations in the candidate file, allowing candidate-specific parameters (such as `R_SOURCE`, `C_PLUS`, `RZERO`, `CHF`) to be supplied and validated in `adapter_parameters` or condition `parameters`. Unaccepted parameters are rejected with `ValueError`. Nominal decoder coefficients (INA gain, shunt resistance, divider ratio) remain frozen independently of the selected circuit or its parameters. An optional `booster_circuit` field specifies the VCOMP compliance booster subcircuit file as a path relative to `simulation/` (e.g. `circuits/candidates/booster_dual_feedback.cir` or `circuits/booster.cir`), or `'ideal'`. It defaults to `'ideal'`. When a real booster circuit is selected, the adapter includes the booster netlist, instantiates `X_BOOSTER 3V3 VBIAS VCOMP <subcircuit>` connected to the harness VCOMP net, and omits the ideal 0.250 V DC VCOMP source. The settling time limit must be strictly shorter than the point period so output remaining in band can be observed after the limit.

## Adapter boundary and coverage

The common harness owns the artificial cell, its terminal current truth sensor, command waveform, transient run, and canonical trace export. An adapter supplies the DUT model, its command transfer, and its actual voltage/current readout expressions. It cannot substitute the truth sensor for a DUT readout. Readout nominal coefficients remain fixed across conditions unless the experiment explicitly describes a synthetic fault; parameter overrides do not refit calibration from truth.

| Adapter | What it models | Important limitations |
| --- | --- | --- |
| `ideal` | Ideal nonmultiplexed voltage actuation and independent voltage/current sensing. | No ADC/DAC quantization, channel coupling, calibration error, or electrical supply loading. |
| `offset` | Explicit command/readout offsets and gains; voltage/current temperature coefficients are synthetic. | Synthetic errors are not vendor specifications or hardware fidelity claims. |
| `slow` | One-pole actuator and voltage/current readout response, with explicit time constants. | Linear single-pole behavior only; no multiplexed coupling or converter quantization. |
| `compliance` | Actuation clipped at explicit voltage bounds. | A behavioral clip, not an analog rail or protection-controller model. |
| `pvtracer-perovskite` | Existing shared channel, differential voltage readout, INA190A4 current model, and fixed nominal accessible-node bypass-current correction. Condition supply is applied to the channel and INA190 supply. The command is mapped to VSET with the fixed nominal voltage transfer; VCOMP and harness return are held at 0.25 V. | Temperature changes the SPICE `.temp`, but device temperature behavior is omitted. The transient starts with ngspice UIC, so startup artifacts remain in the saved trace. No ADC/DAC quantization, multiplexed coupling, full calibration, qualified accuracy claim, or modeled firmware validity/protection state machine. INA190A4 temperature effects are omitted. TI's SPICE model cautions that simulated behavior may differ from published behavior below 5 V, while the silicon datasheet specifies 1.7 V to 5.5 V. The bypass correction uses fixed nominal coefficients (200 V/V INA gain, 3.01 ohm shunt, 499 kohm/698 kohm voltage ratio) and can differ from firmware. |

The generalized scope is one selected channel. Multi-channel disturbance and multiplexing, firmware protections and data-validity behavior, internal device stress and thermal paths, feedback-loop stability margins, PCB/assembly correspondence, production yield, and unmodeled component effects remain `NOT_ASSESSED`. Temperature, supply, settling delay and timestep only affect models when an adapter declares that behavior; a condition field by itself does not create realism. The real-channel adapter applies the selected supply and command mapping, but its UIC startup segment and preconditioning are outside the terminal-extrema acceptance window. Check `screen list --adapters` for the live adapter's supported factors and limitations.

## Reading a screening result

The trace preserves simultaneous voltage/current acquisitions. Readout accuracy is checked against the average of the declared sample points, independently at each scheduled command. Errors are not averaged across commands or conditions. Peak raw acquisition errors are retained in each sample; separate raw limits can reject alternating positive/negative acquisition errors that cancel in the averaged reading. Setting a raw limit does not change the averaged-point limit.

The `command_v` metric compares actual terminal voltage with the scheduled command. Terminal minimum and maximum checks examine the saved trace from the first command start through the final stop, including interpolated command-window boundaries, and exclude preconditioning. These numerical extrema describe the recorded trace at its timestep; they are not a proof of continuous-time global extrema. Coverage reports the observed start, required start, and whether preconditioning was fully observed. UIC startup artifacts remain in the waveform for diagnosis, but neither startup nor preconditioning is qualified by these extrema. Settling is measured from each transition start against that point's command and must remain in band through the full observation horizon. The horizon must extend beyond the settling limit; an in-band value only at the final boundary is insufficient evidence of settling.

When `isc_a` is declared, the evaluator independently extracts a unique zero-voltage point or strict adjacent zero bracket from both measured and truth curves, then also compares against the static Norton source's `I0`. No nearest-to-zero substitution or extrapolation is used. Version 1 rejects Isc acceptance whenever cell capacitance is nonzero. Dynamic-cell terminal current includes capacitance and must not be treated as equilibrium Isc.

When `sampled_pmax_w` is declared, sampled Pmax is computed from the product of mean voltage and mean current for each declared sample group, then the largest sampled product is compared between the DUT reading and simultaneous terminal truth. The metric also reports the analytic continuous Norton-source maximum `I0^2 R / 4` as a separate equilibrium reference. A finite command/sample grid need not land on the continuous maximum-power point.

For every error metric, `value` is the absolute error at the point with the worst signed margin, and its `limit` and `margin` refer to that same point. `maximum_absolute_error` independently reports the largest absolute observed error, which can occur at a different point when a relative allowance changes with the reference; `worst_error` identifies the point and signed error responsible for the margin. Aggregated reports keep the largest observed error and the minimum signed margin, with their responsible conditions, as separate quantities. A settling result that does not establish in-band behavior through its horizon reports the observed horizon as a finite lower bound and fails. These are observed envelopes over the declared conditions, not guarantees about unmodeled behavior or global worst cases.

`PASS` means the declared checks passed for usable evidence. `FAIL` means usable evidence violated at least one limit. `INVALID` means the evidence could not establish a result, including simulator failure, malformed or incomplete trace data, or an ambiguous/missing required endpoint. The simulator completion sentinel is kept in `simulation_result`; it does not decide the screening verdict in `screening_result`. The report's qualification status remains `NOT_ASSESSED` for all three outcomes.

Each run archives the normalized and submitted experiment, adapter metadata, schedule, generated decks, simulator evidence, waveform, per-condition result, aggregate `screening.json`, and an integrity manifest. When a channel circuit is simulated or explicitly specified, the selected circuit file is snapshotted into `channel_circuit.cir` and its SHA-256 hash is recorded in `screening.json` and the integrity manifest. Similarly, when a real booster circuit is selected, it is snapshotted into `booster_circuit.cir` with its SHA-256 hash recorded under `booster_circuit` in `screening.json` and the integrity manifest; an ideal booster records `{"type": "ideal", "voltage_v": 0.250}`. For a JSON file supplied on the command line, the submitted source bytes are retained separately from the normalized experiment hash. Rechecking verifies the archive hashes and reevaluates the archived waveform using the current evaluator; it does not invoke ngspice or consult a live circuit. This rechecks measurement logic, not simulator reproducibility. Keep the archive at its original location: compiled model includes currently retain absolute snapshot paths, so portable relocation is not supported. The integrity manifest detects accidental changes but is not a signed attestation.

## Adding a circuit adapter

Implement the revision's fragment in `pvtracer_sim/screening/adapters.py` and register its `AdapterSpec` (ID, description, supported factors, limitations and allowed parameter keys). Add the fragment dispatch in `render_deck`; the shared cell, truth capture, schedule and evaluator are reused. The built-in `_pv_adapter` is the current real-circuit example; `_generic_adapter` provides independent reference and fault examples.

The electrical boundary is `dut_plus` and remote `cell_n`. `command_v` carries the physical requested cell voltage waveform. A fragment maps that waveform into its DAC/setpoint implementation and exposes `reported_v` and `reported_i` as voltage-encoded, decoded engineering values. Sense current with a separate DUT sensor or the actual readout circuit. Include any bypass-current correction using signals the instrument could actually obtain. Do not reference `V_TRUTH`, a harness truth vector, or the analytic source current to synthesize a real DUT reading.

Keep nominal command/readout transfer coefficients independent of condition component overrides. Validate every accepted parameter and ensure it actually changes the rendered model. Declare which temperature, supply and other factors are represented; do not list an unused input as implemented physics. Add a nominal reference check, an override-sensitivity check and a deliberate measurable fault before using the adapter to compare candidate revisions. Adding a candidate should not require changing the shared acceptance limits or measurement algorithms.

The existing real-channel fixture currently reports INVALID because ngspice aborts with a timestep failure inside the installed INA190 model. That model issue remains visible rather than being replaced with ideal current truth. No actual-board screening pass is claimed.

For the full versioned data contract, see [CONTRACT.md](CONTRACT.md). The historical circuit-specific diagnostics and their original interface remain documented there and in the existing [simulation README](README.md).
