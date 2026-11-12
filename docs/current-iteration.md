# Current SPICE iteration

**Updated:** 12 November 2026

**Scope:** Characterization of the analog implementation in SPICE. This note is the working context for the current iteration; [`specification.md`](specification.md) remains the requirements and limits baseline. Its earlier history is background unless a requirement is explicitly current.

## Starting point

The 4 November review found a serious evidence problem: reports mixed circuit generations, some paths could report PASS without valid measurements, and tests often exercised candidates that were not the adopted circuits. Treat old reports and test verdicts as historical claims, not current characterization. The review is preserved in Git checkpoint `edd152eb9d06230f93f6dbd65aa205a8047883e5`; use `git show edd152e:<path>` to inspect retired source files. Ignored run artifacts are machine-local and were not included in that checkpoint.

## Adopted tandem compensation

The [tandem adapter](../simulation/circuits/tandem_characterization.cir) uses
**1 kΩ in series with 100 nF** in each servo compensation branch
(`RZ`/`CINT` and `RZ_PLUS`/`C_PLUS`). The servo input resistors remain
20 kΩ. The perovskite profile uses 100 kΩ, 47 nF, and 3.3 kΩ.

The matched comparison used the 60-point sweep, a Norton cell with 5.2 V
Voc and 17 mA Isc, nominal resistive harness, sweep return, 27 °C, 3.3 V,
seed 0 and no dwell jitter. Runs used ngspice 47, Gear integration, a
5 µs maximum step, `reltol=1e-4`, `abstol=1e-10 A`, and
`vntol=1e-5 V`. The saved comparison uses characterization framework
1.2.0 (fingerprint
`8ba1772dfc5cdff3357c922f7f5090cb61173ba054bc0e82f078730162c8e886`).

| Tandem compensation, per branch | Minimum at 100 nF cell capacitance | Minimum at 1 µF cell capacitance | Worst settling at 100 nF | Worst settling at 1 µF |
| --- | ---: | ---: | ---: | ---: |
| Previous, 0 Ω / 22 nF | −75.707 mV | −165.592 mV | 10.517 ms | Reference uncertain at all 59 transitions |
| 1 kΩ / 47 nF | −9.767 mV | −28.774 mV | 0.321 ms | 1.719 ms |
| 1 kΩ / 68 nF | −1.342 mV | −21.172 mV | 0.408 ms | 1.412 ms |
| Adopted, 1 kΩ / 100 nF | +0.134 mV | −13.807 mV | 0.672 ms | 1.288 ms |

Minima use the 1.667 ms dwell sweep through the final observation hold.
They all occurred at the zero-command step. At 1 µF, the adopted circuit
reached its minimum 0.431 ms after that step, compared with 18.743 ms for
the previous circuit. Halving the timestep gave −13.797 mV for the adopted
circuit. Settling times use the separate 20 ms dwell runs with the final
5 ms as the per-point reference. Both adopted settling maxima occurred at
the first transition, to 4.0895 V.

In the fast sweep, the adopted circuit's worst sampled tracking error
was +0.134 mV at the zero command with a 100 nF cell, and +0.443 mV
at 4.0895 V with a 1 µF cell. The matched 1 nF and 10 nF sweeps also
completed. All four 10 µF runs stopped before the first transition.
Retries at maximum steps of 2.5 µs and 1.25 µs also stopped during
startup. The 1 µF settling result exceeds the 1 ms engineering target.
These isolated nominal results leave loop margin, shared-return behavior,
and cell and harness corners open.

The local waveform and manifest bundle is
`simulation/runs/tandem-ringing-comparison-2026-11-12`. Load that folder
in the analysis viewer and select `fast` for the 1.667 ms dwell runs or
`settling` for the 20 ms dwell runs. The bundle records the original
baseline and candidate identities.

## Review-checkpoint evidence and open questions

- The adopted configuration at the review checkpoint was P: 100 kΩ / 47 nF / 3.3 kΩ RZ, and T: 20 kΩ / 22 nF / 0 Ω RZ. Fresh, valid adopted-P loop analysis failed DYN-01 at 1 nF and a 0.400 V command (16.32° phase margin, 4.891 kHz crossover). A separate 1 µF, 1.054 V case measured 56.89° and 429.81 Hz, below the nominal 60° margin. These are scoped operating points, not a full envelope result.
- The review's two attempts to measure the previous tandem configuration's loop stability timed out during initialization. Valid loop-gain measurements are still needed for the current tandem profile.
- Keep adopted values distinct from candidate values and preserve the measured circuit identity when promoting a candidate.
- Characterization must read actual simulated terminal voltage and current from the named circuit nodes at every operating point. A command value, ideal source value, stale fixture, or calculated expectation is not a measurement. Include true hold/regulated cases only where measured current and terminal voltage establish attainable regulation; label unattainable points explicitly.
- The sweep endpoint is a zero-volt command with a required measured terminal result of 0 to +3 mV at the stated maximum current (ACC-04). Measure both terminal voltage and current, including at the endpoint; do not infer endpoint compliance from the command or an open-circuit voltage.
- VCOMP load release is required evidence alongside load application. The booster requirement is at least 25 mA continuous output and its release response must be characterized. A static rail check, standalone ideal-load result, or old PASS label does not close release overshoot, settling, or return-to-target behavior.

## Model boundaries

The following measurements were made with the new framework at 27 °C and
3.3 V using ngspice 47:

| Experiment | Observed result |
| --- | --- |
| Perovskite, Norton source, 1 µF, sweep return, 0.600 V → 0.500 V command | Late mean tracking error +0.087 mV, voltage readout error −0.075 mV, current readout error −2.43 µA. The step follows 3 ms of preconditioning and is observed for 7 ms. |
| Booster, 0 ↔ 25 mA | −6.50 mV droop on application and +6.50 mV overshoot on release, relative to the respective pre-step values. |
| Booster, 12.5 mA DC load | 212.7 kHz unity crossover and 89.75° phase margin at the declared feedback probe. |
| Perovskite, single-diode source, 1 nF, hold return, 0.400 V command | The AC solver found a bias at 0.104 V with an implausible analog readout. This is an unregulated modeled point, so the run does not reproduce the earlier regulated loop measurement. |
| Tandem, nominal Norton source, sweep return, default step | Transient unavailable after ngspice reached the 30 s run timeout. |

Other channel conditions can also hit timestep or convergence errors. The
initial benchmark covers the isolated channel and booster separately. The
channel fixture's ideal return rail and analog readout omit shared-rail
coupling and the conversion chain.

SPICE establishes behavior only for the instantiated topology, models, parameters, source profile, and numerical setup. Record circuit identity, adopted/candidate status, model provenance and omissions, operating point, simulator settings, timestep, and tolerances with each result. Cell models are not measured coupons; validate polarity, KCL, IV shape, Voc/Isc, and slopes independently. Vendor models may omit temperature and other nonideal behavior. Parasitics, leakage, tolerances, switch charge injection, real supply/reference impedance, measurement-chain errors, and PCB coupling remain unproven unless explicitly bounded and included. A model result is not hardware correlation or release qualification.

## Current work boundaries

Keep this iteration focused on SPICE characterization and trustworthy measured outcomes. PCB routing/layout closure and firmware/controller implementation are deferred. The PCB and firmware trees and the retired simulation workflow have been removed from the working tree; consult the checkpoint when historical context is needed. The active requirements remain in [`specification.md`](specification.md). Active simulation configuration, shared models/subcircuits, and current circuits remain in the working tree.
