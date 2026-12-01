# Longer-dwell baseline comparison — 11 November 2026

**Historical record.** The local run artifacts named below were removed
when the [November 13 baseline](../current-iteration.md) replaced them.

The unchanged adopted circuits were rerun with 10 ms and 20 ms sweep dwell,
using the existing sweep experiment. The comparison baseline is
`simulation/runs/verified-baseline-2026-11-09` (1.666667 ms dwell).
Open `simulation/runs/settling-comparison-2026-11-11` in the analysis viewer
for the new runs. `comparison.json` retains measured values, locations,
identity checks and manifest paths; `compare.py` reproduces that summary.

Framework fingerprint, descriptors, circuit/model dependency hashes,
simulator identity and numerical controls match the baseline. The only
condition changed in these four runs is dwell. Temperature is 27 °C, supply
3.3 V, seed 0, jitter 0, Norton source, sweep return, nominal harness;
preconditioning and additional final observation remain 20 ms each.
P uses 1 µF / 1.2 V / 3 mA; T uses 100 nF / 5.2 V / 17 mA.
Maximum timestep is 5 µs, abstol 1e-10 A, vntol 1e-5 V and reltol 1e-4,
with Gear integration. No circuit or framework source was edited.

## Sampled accuracy

The existing four paired samples are at 72%, 78%, 84% and 90% of each dwell.
Thus sampling moves from 1.2–1.5 ms to 7.2–9 ms and 14.4–18 ms after each
command update. Acquisition times are 99.833, 599 and 1198 ms respectively.
Indices below are zero-based.

| Dwell | P worst absolute sampled tracking error | Location | T worst absolute sampled tracking error | Location |
| --- | ---: | --- | ---: | --- |
| 1.667 ms | 1.500669 mV (negative) | point 1, command 0.943729 V | 12.856414 mV (positive) | point 56, command 0.211525 V |
| 10 ms | 0.158919 mV (positive) | point 59, command 0 V | 0.418510 mV (positive) | point 54, command 0.352542 V |
| 20 ms | 0.214839 mV (positive) | point 59, command 0 V | 0.469214 mV (positive) | point 59, command 0 V |

At 10 ms, P's worst is sampled at 617.2–619 ms, T's at 567.2–569 ms.
At 20 ms, both worst points are sampled at 1214.4–1218 ms.

| Dwell | P zero-command terminal voltage | T zero-command terminal voltage |
| --- | ---: | ---: |
| 1.667 ms | −1.444205 mV | +9.610033 mV |
| 10 ms | +0.158919 mV | −0.018799 mV |
| 20 ms | +0.214839 mV | +0.469214 mV |

At 20 ms dwell, worst sampled voltage readout errors are −0.165104 mV P
and −0.299333 mV T, both at the zero endpoint. Worst current readout errors
are −2.543854 µA P and −14.922574 µA T, also at that endpoint. These are
nominal analog model results, not complete calibrated instrument accuracy.

Most of the fast-sweep error disappears, supporting the settling explanation.
The remaining error does not decrease monotonically with dwell: the largest
10→20 ms point-voltage changes are 55.920 µV P and 488.013 µV T, both at
point 59. Longer dwell also changes elapsed time and history before each
point. This comparison alone cannot isolate residual ringing, slower drift
and numerical sensitivity or prove exact equilibrium.

For context, the 10 ms tandem endpoint sample is −18.799 µV, while its later
mean is +301.270 µV over 632.5–640 ms. At 20 ms dwell the endpoint sample
is +469.214 µV and its later mean is +455.527 µV over 1230–1240 ms, with
2.303 µV peak-to-peak variation in that late interval. Late means from sweeps
with different elapsed durations are not identical steady-state references.

## Continuous transients still matter

Longer waits improve the accepted samples but do not eliminate reverse
excursions during transitions. Minimum tandem voltage across the recorded
sweep and final hold is:

- Baseline: −75.707 mV at 118.474 ms.
- 10 ms dwell: −69.034 mV at 610.120 ms.
- 20 ms dwell: −68.400 mV at 1200.121 ms.

All occur during the final transition. These nominal values exceed the
specification's −20 mV reverse-voltage floor in magnitude. A slower sampling
schedule does not repair the transient. Exact tandem extrema are known to
be timestep-sensitive, so a separate 2.5 µs refinement of the 20 ms run is
recorded alongside this comparison.

The 2.5 µs refinement completed. The largest change in sampled terminal
voltage was 33.204 µV at point 56 (0.211525 V command, samples
1154.4–1158 ms); the zero endpoint changed from +469.214 to +490.813 µV.
The minimum remained −68.420 mV at 1200.121 ms, only 19.794 µV different
from the 5 µs run. This supports the observed slow-sweep reverse excursion
and the scale of the residual sampled error. It is a single refinement,
not full numerical qualification; tighter tolerances and an alternate
integration method have not been established here. Details are in
`numerical-sensitivity.json`. All five new requested runs completed.

## Recommended next work

Use slow sweeps as an accuracy reference while improving transient behavior.
There is enough evidence to begin a small circuit experiment; a broad new
metrics framework is not a prerequisite.

1. First screen tandem's paired RZ/RZ_PLUS at 470 Ω, 1 kΩ and 3.3 kΩ
   against the adopted 0 Ω. These are exploratory damping candidates, not
   selected design values. Keep the remaining components fixed and compare
   candidates with identical fixtures, dwell, seed and numerical controls.
2. If that does not sufficiently reduce excursions, separately try increasing
   CINT and C_PLUS together from 22 nF to 47 nF. Expect a speed tradeoff;
   measure both peak excursions and remaining error rather than assuming
   more capacitance is better. Leave perovskite unchanged initially.
3. Use existing sweep/step/compliance experiments to compare continuous
   excursions, sampled tracking/readout and zero-command performance. Check
   numerical sensitivity on the worst candidate conditions. Broaden voltage,
   capacitance, supply and temperature coverage after a candidate improves
   the nominal evidence.
4. Separately repair/validate the AC operating-point evidence and recover
   unavailable range/readout/coupling runs. These are specific gaps in
   trustworthy coverage, more valuable than adding many new scalar metrics.
   If a new settling definition or framework acceptance rule is desired,
   discuss it separately from circuit tuning.

Accuracy and transient integrity are both correctness requirements. A
599–1198 ms curve is useful characterization even though it does not meet
the current 100 ms fast-curve requirement. A permanent slower operating mode
would be an explicit requirements decision, not a change to the meaning of
the existing fast-sweep result.
