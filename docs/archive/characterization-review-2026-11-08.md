# Characterization framework review — 8 November 2026

**Historical record.** The local audit artifacts named below were removed
when the [November 13 baseline](../current-iteration.md) replaced the old runs.

## Assessment

Keep the present direction. A circuit adapter, a fixture-owned source and
terminal instruments, and quantitative results are a good foundation for
circuit iteration. The framework already distinguishes command tracking from
readout accuracy and retains oscillation instead of converting a late mean
into a stability verdict. The existing tests are meaningful checks, not
fabricated passes.

However, passing the framework tests means that selected measuring operations
work. It does not mean every experiment is fully validated, the operating
envelope is covered, or a candidate circuit meets the specification. Three
correctness defects were reproduced and fixed in this review. Larger changes
to measurement definitions and fixtures below remain proposals, separately
from circuit tuning. No circuit, existing reference circuit, sampling schedule,
acceptance limit, or observation window was changed.

## Execution and evidence

Baseline: commit `c0091f8`, clean working tree at the start. Simulator:
ngspice 47 with KLU. Ran every discovered test with:

```sh
python3 -m unittest discover -s simulation/characterize -v
```

All original **14 tests passed, with no skips**. After the fixes and focused
regressions, **18 tests pass, with no skips**.

The independent audit exercised ideal, offset, and ringing channels through
readout, compliance, step, sweep, and response: 15 combinations. It also ran
calibrated offset step, an analytical RC booster through load-step and response,
and a simple feedback booster through response and loop. The original loaded
feedback loop reference was exercised by the test suite. Thus every public
experiment has been executed against a behavioral reference in this review;
the channel references without probe pins appropriately cannot perform loop
analysis.

Evidence is in `simulation/runs/framework-audit-2026-11-08/`: `audit.py`,
`audit.log`, `results.json`, `calibration.json`, `error-checks.json`,
`tests-after.log`, and per-experiment decks, dependency copies, logs, waveforms,
and results. These generated artifacts are ignored by Git and are local to
this checkout. The one-off audit captured pre-fix behavior; the maintained
test suite is the repeatable post-fix check. This was a framework audit, not
a new performance campaign for the adopted perovskite/tandem circuits.

All channel numbers below use the same nominal fixture: Norton source,
Voc 1.2 V, Isc 3 mA, 1 µF, 27°C, 3.3 V, sweep return, seed 0,
5 µs maximum timestep. Steps command 0.600→0.780 V at 20 ms and end at
40 ms; late statistics use 35–40 ms.

| Reference / measurement | Observed value and location | Independent expectation / interpretation |
| --- | --- | --- |
| Ideal sweep endpoint | +29.99925 µV, 2.999925 mA at point 59; four samples at 119.533–119.833 ms | Finite 100 A/V sink gain gives approximately Isc/100 = 30 µV tracking error. |
| Offset step voltage readout | +10.000 mV late mean, 35–40 ms | Explicit +10 mV readout defect. |
| Offset step current readout | +400.000 µA late mean, 35–40 ms | Explicit +400 µA readout defect. |
| Offset step tracking | +5.010375 mV late mean, 35–40 ms | Explicit +5 mV command offset plus finite sink-gain error. |
| Calibrated offset step | Voltage late error 0 V; current late error about 9×10⁻¹⁵ A; tracking stays +5.010375 mV | Readout correction cannot repair physical tracking. |
| Ringing step | +107.43789 mV tracking peak at 21.00489 ms, 1.00489 ms after the step | Large physical overshoot remains visible despite voltage readout error below 2.3×10⁻¹⁶ V. |
| Ringing sweep | −9.58999 mV averaged tracking error at point 3; −7.98885 mV at endpoint point 59 | Dynamic tracking errors survive truthful readout. Final transition reaches −10.28947 mV at 119.48322 ms, illustrating that averages are not extrema. |
| Ringing closed-loop response | Peak 3.16693 V/V at 486.968 Hz | Resonant response is visible in the frequency-domain fixture. |
| 1 Ω / 100 µF booster load application | −25.000 mV late tracking error, 35–40 ms | 25 mA × 1 Ω. At 21 ms, error is −24.998869 mV. |
| Same booster load release | Approximately 0 V late error, 55–60 ms; −1.13083 µV at 41 ms | RC recovery, accounting for the fixture's 1 µs load ramp. |
| Same booster response | 0.999999803 Ω at 1 Hz; DC output 0.2375 V at 12.5 mA | Z = 1/(1+s·100 µs), and 0.250−0.0125×1 V. |

### Review of the original checks

- **Seven metric tests:** sound independent examples for interpolation,
  signed errors, RMS across points, time-weighted late means, trapezoidal
  energy, truncated windows, affine calibration, and a large adaptive grid.
  Missing signals intentionally remain absent in the general metric helpers;
  experiment completeness must be enforced above those helpers.
- **Three loop tests:** the strongest is the actual loaded SPICE feedback
  circuit compared across frequency to an independent analytical return ratio,
  with relative error required below 10⁻⁶. The two synthetic tests use the
  inverse measurement equation to construct desired gains; they test phase
  handling and crossings, but do not independently validate the injection
  formula. The loaded circuit supplies that independent check. None establishes
  arbitrary multi-loop stability or verifies a candidate's probe location.
- **Four experiment tests:** independent truth and injected offsets are
  meaningful, calibration leaves tracking unchanged, and the ringing test
  detects an actual dynamic defect. The ringing threshold is a qualitative
  detector, not an analytical validation of its amplitude. The seed check
  verifies identical dwell schedules at two temperatures, not component
  Monte Carlo or complete corner coverage.

Readout, compliance, booster load-step and closed-loop response previously had
no direct end-to-end reference assertions. Added focused checks for static
offsets using the known sink equation, RC booster load-on/off and impedance,
and the reproduced validity defects. Existing expected values were not relaxed.

Missing vectors, missing includes, stale run files, NaN data, nonmonotonic
scales, wrong columns, and an actual process timeout were also rejected in
one-off checks. A channel without a loop probe returns CLI status 1 with a
reason. Defective-but-measurable circuits continue to return status 0 by
design. These two outcomes should stay distinct.

## Correctness defects fixed

1. **`response --probe NAME` silently opened the loop.** `_ac` passed the
   supplied probe into the fixture, which omitted its closure, but response
   analysis did not install an injection source. On an analytical feedback
   booster this changed output impedance from **0.000999001 Ω to 0.999999803 Ω**
   at 1 Hz, and changed the bias from **0.249738 V to 249.9875 V**, while still
   reporting a measured response. Probe selection now belongs only to `loop`;
   other experiments reject it before execution.
2. **Static and calibration runs could accept incomplete observation.**
   Removing the last 1 ms of a compliance trace in memory left all accepted
   samples intact, so the old runner returned measurements. A step rejected
   equivalent truncation only because its summary happened to request the
   complete interval. All transient fixtures now require the requested stop
   time, with allowance for deck-number rounding.
3. **Partial AC data could conceal crossings.** A controlled truncation at
   971.628 kHz of a requested 10 MHz loop run returned an empty crossing list,
   while the complete reference crosses unity at **1.59155 MHz**. Loop and
   response now require their complete requested 1 Hz–10 MHz interval.
   This checks requested coverage; it does not assert that 10 MHz is sufficient
   for every possible circuit.

The truncation reproductions deliberately modified valid simulator outputs
before evaluation. They demonstrate missing validity checks, not a claim that
ngspice spontaneously truncated those successful runs.

## Architectural recommendations

### 1. Preserve the boundary, and make comparison explicit

Retain `circuit.py` → fixture/experiment → simulator trace → pure metrics →
report. Avoid building a large generic test framework or embedding engineering
limits inside the instruments. `readout` and `compliance` are presently
time-domain staircase observations, not a proof of DC equilibrium; make that
distinction prominent in results.

Add a small versioned campaign description containing explicit cell/source,
conditions, command history, observation/sampling schedule and seeds. Use the
same campaign for baseline and candidate. Provide a comparison that shows
measurement deltas, worst-case locations, coverage differences, and unavailable
cases. A comparison should refuse an unacknowledged fixture/measurement-version
change. Never discard an unavailable case from the aggregate ranking.

The current CLI defaults every unrecognized descriptor filename to perovskite.
A renamed tandem candidate therefore changes its source unless the operator
remembers `--cell tandem`. Put the profile explicitly in the campaign, independent
of the candidate filename. Jitter seeds currently randomize dwell only; label
that clearly rather than suggesting randomized components.

### 2. Freeze and identify the measuring system

Each run should record framework/metric version, descriptor contents, original
netlist/model content hashes, simulator version and command/options, resolved
campaign, and calibration identity. Existing dependency copies and logs are
valuable, but `run.json` mainly indexes paths, and dependency directory hashes
hash source paths, not model contents. Snapshot dependencies once per campaign
so a concurrent edit cannot change the circuit between cases.

This is also the main defense against agents weakening tests: circuit-tuning
work should modify candidate netlists/adapters, while framework/reference edits
receive separate review and a visible version change. A previous result must
remain tied to the measuring system that produced it. Quantitative output
alone cannot prevent gaming if the same agent can alter both the candidate
and its evaluator. Adapter review must also check that reported readouts come
from the actual sensing path, rather than substituting terminal truth or
silently changing nominal decoding.

### 3. Treat validity and coverage as first-class output

Use a consistent machine-readable availability summary with reasons and
completed/requested case counts. Currently static failures live under `loads`,
other failures are top-level, and calibration failure sets the process exit
status but subsequent case files still contain ordinary nominal results.
Standalone consumers can miss these distinctions. Record requested calibration
and whether it was applied in every case, and link the coefficient record.

Retain numeric errors for bad circuits. Separately report unavailable evidence.
Any eventual specification evaluator should be a separate layer with explicit
requirement versions and limits. Exit code 0 means successful characterization,
not project completion or release approval.

Simulator-dependent unittest cases currently skip when ngspice is missing,
allowing an overall successful test command. An authoritative framework-check
job should require the simulator and report/fail missing prerequisites, while
pure metric tests can remain usable without it.

### 4. Summarize all transitions and preserve their locations

For sweeps, `transient` starts at the **last command update**. Earlier points
have four-sample averages, but no corresponding transient extrema or tail-error
envelopes in the result. Raw waveforms retain the information, so this is a
reporting gap rather than lost data. A circuit can have unacceptable earlier
between-sample excursions while producing attractive averages and a good last
transition.

Propose per-event metrics through the next event/last accepted sample, plus
campaign-wide extrema. Return signed value, time, point/event, condition and
window for each extremum. The current transient extrema and supply peaks have
values but no timestamps. Sampled Pmax has no point location and multiplies
averaged V and I; that is a valid sampled-point definition, but is not average
instantaneous power or continuous-curve maximum.

Do not optimize the maximum tracking error at an instantaneous command edge
as if it were overshoot: even the ideal sink reference has about −178.49 mV
immediate tracking error during the upward 180 mV step while the cell capacitor
charges. Delay envelopes, excursions outside the old/new target interval,
absolute minimum voltage and reported sample errors answer different questions.
Keep them separate and label the observation horizon. A late mean can coexist
with ringing; it is not a settled reference by itself.

### 5. Add targeted independent checks, not a large imitation suite

The next useful references are a known sense/bypass leakage current, independent
gain and nonlinear readout errors, and a defect confined to an early sweep
transition. The existing ideal/offset/ringing references draw no sense current
and ignore `sweep_en`, so they cannot validate bypass-current accounting or
return switching. Test cell-source polarity/KCL/IV behavior independently of a
channel. Retain the analytical loaded-loop and RC examples.

Expose solver tolerances and integration method as recorded numerical settings,
separate from circuit knobs. Current runs fix Gear and reltol=1e-4; the CLI
only exposes maximum timestep. Compare a refined solution at important cases
and report metric deltas instead of treating one solver result as exact.

## Coverage gaps and whether they generalize

“Generalized” can mean a common scenario and measurement contract, even where
different circuits need adapters. It need not mean forcing every question
through the existing isolated-channel fixture.

| Missing or incomplete coverage | Generalized extension | Boundary / requirements |
| --- | --- | --- |
| Earlier sweep excursions and settling, forward/reverse scans, return-to-hold history | Shared event schedule and per-event tail/error/extrema metrics; add scan direction, start endpoint and hold history | Existing terminal API suffices for command changes; DYN-02/03, ACQ-01/05/07 |
| Electronics full-scale rectangle, zero-current readout, independent V/I calibration | Independent voltage/current forcing fixture, with explicit source mode and current compliance | Norton I=Isc−V·Isc/Voc couples V and I; it cannot provide high current at high voltage. Current calibration uses two naturally attained points, not CAL-02's independent protocol; ENV-01, CAL-01–04, REG-02 |
| Dark and illumination transitions, cutoff/recovery | Time-varying photocurrent and attainable/unattainable command episodes; measure recovery and reverse-voltage extrema | `Conditions` currently rejects Isc=0. Diode profile's requested `voc_v` sets commands, not its actual Voc; REG-03, SAFE-04 |
| Harness and source corners | Fixture parameters for force/sense R, L, capacitance and asymmetry; independent diode RS/RSH parameters | Active fixture hardcodes 0.30 Ω force and 0.275 Ω sense resistors. Retained `harness.cir` is not instantiated; ENV-04/05 |
| Supply/reference ripple, ramps, brownout, shutdown and external leakage | Programmable supply/reference waveforms, impedance and fault episodes; terminal minima, rail decay and recovery | Needs circuit models valid in these states and suitable control pins. Steady ideal sources currently omit this; ENV-02, STATE-01, SAFE-01/02 |
| Hold↔sweep switching, overlap/dead time and charge injection | Drive return control dynamically while holding a fixed attainable target | Current control is DC. Adopted channel uses simple voltage-controlled switches; retained detailed `ts5a3159.cir` is not instantiated; ARCH-03, DYN-03 |
| Tolerance, drift, leakage, correlated variations | Explicit circuit-owned parameter sets and instance seeds, reused across all conditions with one calibration per instance | No distributions/corners generated today. Temperature changes do not add effects missing from vendor models; SIM-02/04/05, VER-01/02 |
| Shared booster/reference/supply coupling, quiet victim channels | Separate integrated two-channel/board fixture using common schedules and the same terminal metrics | Channel bench uses ideal return and internal ideal bias; standalone booster evidence cannot establish coupling; DYN-04, VER-03/04 |
| Mux/ADC/DAC dynamics, quantization, aperture mismatch, repeated-sample noise | A readout-chain/board adapter with explicit acquisition stimulus and repeated observations; report sample errors, standard deviation and timing offsets | Existing outputs are continuous analog estimates. Four-sample averaging is not a noise test; ACC-05/06, ACQ-02–04 |
| Fault injection, component stresses and heating | Fixture-controlled lead opens/shorts; optional semantic DUT probes for VDS, ID, pin currents, power and fault detectors | Internal failures need circuit-owned fault adapters. SOA, ratings and thermal paths require device-specific analysis; SAFE-03, PWR-02/03 |
| Total board power and energy | Integrated source-power accounting including actual references, booster losses and converter/control activity | Current channel supply plus ideal return power omits ideal internal bias power and real booster input loss; PWR-01 |
| Numerical confidence and complete operating-point interpretation | Refined timestep/tolerances/method comparisons, stated frequency span, actual biases and optional internal operating-region diagnostics | Loop tests check selected external bias agreement, not every internal state or hidden unstable mode; SIM-06 |
| IV interpretation and MPPT | Source-only baseline curves, endpoint fit residuals, sampled-power location; later a controller-in-the-loop fixture measuring tracking loss and recovery | Current Pmax is only max sampled V×I; no Isc fit or MPPT execution; ACQ-06/08 |

Some requirements remain separate evidence even after these extensions:
schematic/netlist identity, exact pin/footprint/BOM inspection and ERC/DRC;
datasheet/model validity and absolute ratings; firmware ownership, watchdog,
SPI/data-validity behavior; device-specific SOA and thermal analysis; actual
coupon fitting and independent bench correlation; radiation, EMC/ESD,
mechanical and flight qualification. Parts of those can be automated, but
generic terminal SPICE metrics cannot establish them.

Recommended order: first explicit campaigns/provenance/availability and full
sweep event summaries; then independent forcing/calibration and harness/source
corners; then return/light/supply transitions; then shared-board and conversion
chain fixtures. Keep the handful of analytical and deliberately defective
reference checks attached to each new measuring capability. This improves the
iteration process without recreating a collection of circuit-specific tests
whose assertions are adjusted whenever a candidate disappoints.
