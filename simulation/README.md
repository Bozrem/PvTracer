# SPICE characterization

The same fixtures can measure any circuit that implements the
[SPICE circuit API](CIRCUIT_API.md). Circuit development changes the netlist
and its adapter. The fixtures own the stimulus, cell and harness model,
independent terminal instruments, and sampling schedule.

Run from the repository root with Python 3.10+ and ngspice on PATH. The adopted
channel adapters are `simulation/circuits/perovskite.json` and
`simulation/circuits/tandem.json`. The shared compliance booster adapter is
`simulation/circuits/booster.json`. The channel benches use a separate ideal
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
```

Each invocation creates a fresh directory in `simulation/runs/`. Its
`run.json` indexes each condition. The condition's `result.json` holds
measurements in SI units. Each simulator invocation retains its deck,
dependency copies, logs and sampled waveform. An unavailable measurement
has a reason. The command exits nonzero if a requested simulation or
measurement is unavailable. An observed large error or oscillation is a
measurement and does not cause a nonzero exit.

Time-domain runs also export `delays.csv` for plotting error against delay,
temperature, or sweep dwell. Add `--calibrate` to a channel time-domain run
to fit voltage and current at two separate reference points at 27 °C and
3.3 V. The same coefficients are then applied to every condition in that
invocation. Both nominal and corrected measurements are retained.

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
  at each temperature and capacitance in the grid.
- **Load-step** measures application and release of 25 mA on the booster.
- **Response** measures closed-loop command-to-terminal transfer (V/V) or
  booster output impedance (Ω) with the loop closed.
- **Loop** uses the declared probe to measure the return ratio around a
  DC operating point. Inspect the reported bias and all observed crossings.
  The result describes the selected loop and operating point.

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
