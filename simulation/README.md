# SPICE characterization

The same fixtures can measure any circuit that implements the
[SPICE circuit API](CIRCUIT_API.md). Circuit development changes the netlist
and its adapter. The fixtures own the stimulus, cell and harness model,
independent terminal instruments, and sampling schedule.

Run from the repository root with Python 3.10+ and ngspice on PATH. The
[current baseline](../docs/current-iteration.md) uses the channel adapters
`simulation/circuits/perovskite.json`, `simulation/circuits/tandem.json`, and
`simulation/circuits/silicon.json`. The provisional silicon build uses the
1.07 Ω shunt with tandem voltage scaling. The shared compliance booster adapter
is `simulation/circuits/booster.json`. The channel benches use a separate ideal
250 mV return supply to isolate channel behavior. Use the booster fixture to
characterize that rail under load.

```sh
python3 -m simulation.characterize.cli simulation/circuits/perovskite.json readout
python3 -m simulation.characterize.cli simulation/circuits/tandem.json compliance
python3 -m simulation.characterize.cli simulation/circuits/perovskite.json step \
  --from-v 0.6 --command-v 0.5 --precondition-ms 3 --observation-ms 7
python3 -m simulation.characterize.cli simulation/circuits/perovskite.json sweep \
  --temperature 0 --temperature 27 --temperature 60 \
  --dwell-ms 1 --dwell-ms 2 --jitter 0.2 --seed 10 --seed 20
python3 -m simulation.characterize.cli simulation/circuits/booster.json loop
python3 -m simulation.characterize.cli simulation/circuits/booster.json load-step
python3 -m simulation.characterize.cli simulation/circuits/booster.json response --load-ma 17
python3 -m simulation.characterize.cli simulation/circuits/perovskite.json range \
  --cell perovskite --calibrate
python3 -m simulation.characterize.cli simulation/circuits/perovskite.json coupling \
  --cell perovskite --victim simulation/circuits/tandem.json --victim-cell tandem \
  --shared-supply-ohm 0.1 --shared-ground-ohm 0.01 --load-ma 17
```

Numerical execution controls are separate from circuit and measurement settings.
`--jobs` limits concurrent `ngspice` invocations across parameter-grid cases,
`range` points, calibration references, and coupling/loop sub-runs (defaulting
to up to 4 workers). `--timeout-s` sets the wall-clock limit per ngspice
invocation (default 30 s). `--abstol-a` and `--vntol-v` optionally set ngspice
absolute current and voltage tolerances; omitting them preserves simulator
defaults. Explicit values are recorded in both `run.json` and each `inputs.json`,
and written into the deck. Keep tolerances and timesteps identical across
candidates and check numerical sensitivity before interpreting small differences.
A longer timeout does not repair a `timestep too small` failure. No observation
windows are shortened by these flags.

Grid options `--temperature`, `--capacitance-nf`, `--dwell-ms`, `--seed`,
`--supply-v`, `--isc-ma`, `--voc-v`, `--mode`, `--max-step-us`, and `--fixture`
can each be repeated to run a Cartesian grid in one command; use `--fixture none`
to include the clean nominal fixture alongside JSON fixture files. Single-experiment
sweepable targets (`--command-v`, `--from-v`, `--load-ma`, `--victim-command-v`)
also repeat where supported.

For a coupling run, `--initial-conditions FILE` supplies a JSON map of SPICE
node names to initial voltages and selects `tran ... uic`. This skips the DC
startup solve and retains the full preconditioning interval. Check the state
reached before the first event. Keep the file identical across comparisons
that use the same internal nodes. The manifest records its hash and the case
records the node voltages. [Worked coupled example](../docs/coupling-diagnosis.md)

Each invocation creates a fresh directory in `simulation/runs/`. Its
`run.json` indexes each condition. Add `--label "Baseline before damping changes"`
to any experiment to save a short description for the whole run. The
[analysis workbench](../analysis/README.md) displays it in Saved runs and Run detail.
The condition's `result.json` holds measurements in SI units. Each simulator
invocation retains its deck,
dependency copies, logs and sampled waveform. An unavailable measurement
has a reason. The command exits nonzero if a requested simulation or
measurement is unavailable. An observed large error or oscillation is a
measurement and does not cause a nonzero exit.

A newly generated simulator directory can be moved with its `dependencies/`
tree. Replay from that directory with `ngspice -n -D ngbehavior=psa -b run.cir`.
Use a copy for replay to preserve the original waveform. Older decks can
contain absolute include paths. To regenerate the historical comparison grid
on a fresh checkout, see the [November 13 recipe](../docs/current-iteration.md#november-13-comparison-baseline).

To generate parameterized channel or booster candidate descriptors without
duplicating wrapper boilerplate, use `python3 -m simulation.circuits.candidate`.
To replay a staged deck into a fresh directory with extra internal-node vectors
(`--preset` supports `channel-fet`, `channel-power`, `channel-sense`,
`booster-q1`, `coupling-victim`, and `coupling-aggressor`) or diagnostic
`.options` overrides, use `python3 -m simulation.recipes.replay_probe`, and
inspect or compare saved results with `node analysis/cli.cjs`.

Time-domain runs also export `delays.csv` for plotting error against delay,
temperature, or sweep dwell. Add `--calibrate` to a channel time-domain run
to fit voltage and current at two separate reference points at 27 °C and
3.3 V. The same coefficients are then applied to every condition in that
invocation. Both nominal and corrected measurements are retained.

`range` uses electronics full scales (1.50 V / 3.5 mA perovskite,
2.20 V / 10 mA silicon, 6.00 V / 20 mA tandem). It measures each voltage
at 0%, 5%, 50%, and 100% full scale with a fresh operating point. The
artificial source delivers 1%, 10%, 50%, or 100% current independently
of voltage across the electronics range. Protective source limits apply
outside the range. Inspect actual terminal voltage and current together.
At requested zero current an ideal voltage source imposes each voltage.
The channel command is 5% of voltage full scale higher to turn off the
sink, including above full scale at the top point. The result retains
measured residual current and readout error.

`range --calibrate` fits voltage readout, current readout, and command
transfer functions separately. It takes the 0% and 80% voltage references
at 50% current, and the 0% and 80% current references at 50% voltage.
The fit uses measured reference pairs. A reference must be within 5 mV
plus 0.2% of full scale in voltage and 1% of full scale in current to be
used. One fit at 25 °C, 3.3 V, sweep return, nominal resistive harness and
zero added leakage is reused across the run. Corrected commands are rerun
on driven range points. Inspect `calibration.json` for measured references
and unavailable fits. To use these references to correct analog readout
in other channel experiments, add `--calibrate --calibration-protocol forced`.
Their default calibration remains the original cell-source fit.

- **Readout** uses known independent terminal voltage and current from the
  same sampling instants as the DUT readout. It measures naturally reached
  points at two source currents, using the design's nominal analog decoding.
- **Compliance** measures voltage tracking, especially the result of a 0 V
  command under high current, in the selected return mode.
- **Step** measures tracking and readout at increasing delays, peak error
  through the observation window, late drift or ripple, and supply power.
- **Sweep** commands 60 points from 80% of fixture Voc to 0 V. Each point
  averages four paired observations at 72%, 78%, 84%, and 90% of its dwell
  (1.2–1.5 ms in the nominal 1.667 ms dwell). The final command is held for
  additional observation. Random dwell jitter uses a recorded seed, repeated
  at each temperature and capacitance in the grid. Every result also includes
  `settling.points`, a finite-window estimate from the continuous raw terminal
  voltage and analog current-readout trace. For example, use `--dwell-ms 20`
  to characterize longer nominal dwells. Each actual dwell, including jitter,
  must be at least 10 ms for its reference to be evaluated. The reference is
  each signal's time-weighted mean over the final 5 ms of that dwell. The
  bands are ±0.5 mV and ±0.05% of electronics current full scale. Tail
  peak-to-peak must be no more than one quarter of the tolerance half-width:
  0.125 mV for terminal voltage and 0.0125% of current full scale for readout
  current. Settling time runs from the command edge to the last band entry,
  after which both signals remain in band through the last accepted sample.
  For the final point, the reference tail ends at its scheduled dwell end;
  the additional observation hold is excluded. Rows report `settled`,
  `not_settled`, `reference_uncertain`, or `no_transition`. The default 1.667 ms
  dwell reports `reference_uncertain` with null settling time for transitions;
  these statuses do not change the CLI exit policy. This is finite-window
  characterization, not an engineering requirement result. The first plateau
  has no preceding transition. A future characterization of short dwells
  needs a matched independent long-hold reference.
- **Load-step** measures application and release of 25 mA on the booster.
- **Response** measures closed-loop command-to-terminal transfer (V/V) or
  booster output impedance (Ω) with the loop closed.
- **Loop** uses the declared probe to measure the return ratio around a
  DC operating point. Inspect the reported bias and all observed crossings.
  The result describes the selected loop and operating point.
- **Coupling** uses two channels, the declared booster (the adopted
  booster by default), and shared supply and ground resistances. The
  aggressor enters sweep, executes the seeded sweep schedule, then restores
  its prior hold command and return. A separate run steps the booster load
  on and off while both channels hold. Results include paired sweep
  samples, victim voltage and current, supply and booster waveforms,
  signed extrema and time, and the largest deviation from the pre-event
  value after 1 ms. Use `--victim-command-v` to select the victim hold
  point. The adopted channel bias references are private ideal sources,
  and readouts are analog.

`--probe` is only valid for `loop`; closed-loop `response` always closes all
declared probe splits. Time-domain and AC experiments require traces covering
the requested end time or frequency interval, even when all sampling instants
occur before that endpoint.

Use `--fixture PATH` with any channel experiment to change harness and
leakage conditions. In coupling, `--fixture` configures the aggressor and
`--victim-fixture` configures the victim. Omitted settings use nominal
resistive leads with zero added leakage. This example adds asymmetric force
and sense impedances, lumped capacitance at the board end of the harness,
and two independent leakage paths.

```json
{
  "harness": {
    "force_r_ohm": [0.4, 0.8],
    "sense_r_ohm": [0.275, 2.0],
    "force_l_h": [5e-8, 2e-6],
    "interconductor_c_f": {"force_p-force_n": 2e-10},
    "chassis_c_f": {"sense_p": 5e-10}
  },
  "leakage": {
    "sense_amp_plus": {"current_a": 1e-9, "to": "ground"},
    "servo_minus": {"resistance_ohm": 3.3e9, "to": "supply"}
  }
}
```

Lead pairs are positive then negative. Use conductor names in API pin order
for capacitance pairs. Chassis capacitance returns to fixture node 0.
Positive leakage current flows from the exposed input toward the selected
rail. The adopted channel adapters expose `sense_amp_plus`,
`sense_amp_minus`, `servo_plus`, and `servo_minus`. Use the same fixture
configuration across candidates. Each requested leakage pin must be exposed
by the circuit adapter.

`run.json` records the framework version, framework content fingerprint,
source file hashes, simulator identity, and input descriptor and fixture
hashes. Every prepared simulator deck has an `inputs.json` with the exact
deck and staged dependency hashes alongside original dependency hashes.
Compare framework fingerprints and resolved conditions before comparing
measurements. Bump `FRAMEWORK_VERSION` in `characterize/provenance.py`
when changing a measurement definition, fixture default, or result
contract. The fingerprint also distinguishes source edits within a version.

Tracking error is terminal voltage minus command. Readout error is readout
minus independent terminal truth. The cell source defaults to an adjustable
linear Norton emulator with a parallel capacitance. Use `--source diode` for
the retained single-diode cell profile. In that profile `--isc-ma` sets the
photocurrent and `--voc-v` sets the command range. Current is measured before
the split into force and sense leads. The harness includes force and sense
resistance. The analog readouts omit ADC and firmware. Temperature results
depend on the [device models](models/README.md). A late mean is a statistic
over a stated interval and can coexist with sustained oscillation.

Run the framework checks with `python3 -m unittest discover -s simulation/characterize -v`.
The behavioral reference circuits have independently predictable behavior.
The intentionally defective references are expected to produce finite
measured errors. These checks exercise the same fixtures as the adopted
circuits.
