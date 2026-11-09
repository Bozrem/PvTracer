# Current SPICE iteration

**Updated:** 8 November 2026

**Scope:** Characterization of the analog implementation in SPICE. This note is the working context for the current iteration; [`specification.md`](specification.md) remains the requirements and limits baseline. Its earlier history is background unless a requirement is explicitly current.

## Starting point

The 4 November review found a serious evidence problem: reports mixed circuit generations, some paths could report PASS without valid measurements, and tests often exercised candidates that were not the adopted circuits. Treat old reports and test verdicts as historical claims, not current characterization. The review is preserved in Git checkpoint `edd152eb9d06230f93f6dbd65aa205a8047883e5`; use `git show edd152e:<path>` to inspect retired source files. Ignored run artifacts are machine-local and were not included in that checkpoint.

## Known circuit evidence and open questions

- The adopted configuration at the review checkpoint was P: 100 kΩ / 47 nF / 3.3 kΩ RZ, and T: 20 kΩ / 22 nF / 0 Ω RZ. Fresh, valid adopted-P loop analysis failed DYN-01 at 1 nF and a 0.400 V command (16.32° phase margin, 4.891 kHz crossover). A separate 1 µF, 1.054 V case measured 56.89° and 429.81 Hz, below the nominal 60° margin. These are scoped operating points, not a full envelope result.
- Tandem stability is **unknown**: the two adopted-T attempts in that review timed out during initialization. Do not convert these invalid runs into a pass or a fail.
- Keep adopted values distinct from candidate values. A candidate result does not characterize or qualify the adopted circuit; do not transfer candidate results into the adopted record without an explicit reviewed design change.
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
