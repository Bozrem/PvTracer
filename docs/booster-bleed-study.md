# VCOMP bleed resistance and hold power

**Carry 270 Ω forward as a candidate.** In the standalone booster it saves 5.20 mW at 3.3 V with no external load. Increasing R12 to 330 or 470 Ω buys another 0.56 or 1.30 mW, but slows discharge when other circuits feed current into VCOMP. The adopted 100 Ω and 270 Ω circuits both produce excessive victim-channel disturbances in the coupled model. Resolve that disturbance before changing the baseline. [270 Ω adapter](../simulation/circuits/candidates/booster_270.json) · [Power budget](power-budget.md) · [Coupled results](coupling-diagnosis.md)

## Measured trade

Ngspice 47, 27 °C, 3.3 V, 250 mV reference, Gear, 5 µs maximum timestep, nominal capacitors and zero external backfeed. The existing fixture applies 25 mA at 20 ms and releases it at 40 ms, with 1 µs edges. Power is measured at the booster supply pin. The zero-load loop uses the declared feedback probe.

| R12 | Unloaded / loaded input (mW) | VCOMP error at application min / release max (mV) | Unloaded unity crossing / phase margin | Worst recovery error after 1 ms in the stress cases below (mV) |
| ---: | ---: | ---: | ---: | ---: |
| 100 Ω | 8.803 / 91.303 | −6.252 / +6.754 | 110.1 kHz / 86.1° | 0.077 |
| 220 Ω | 4.298 / 86.798 | −6.257 / +6.776 | 63.6 kHz / 82.6° | 0.077 |
| **270 Ω** | **3.603 / 86.103** | **−6.266 / +6.781** | **54.2 kHz / 81.3°** | **0.077** |
| 330 Ω | 3.047 / 85.547 | −6.268 / +6.785 | 46.2 kHz / 79.8° | 0.946 |
| 470 Ω | 2.302 / 84.802 | −6.267 / +6.793 | 34.6 kHz / 76.4° | 2.436 |

At 270 Ω the rail minimum occurs 48.6 µs after application and the maximum 49.4 µs after release. The initial power saving follows from the current that the 3.3 V linear supply provides to the 250 mV bleed. Across the four combinations of −15/+65 °C and 3.135/3.465 V with nominal capacitors, the largest 270 Ω excursions were −6.283/+6.792 mV at −15 °C, 3.135 V. The lowest unloaded phase margin was 80.6° at +65 °C. These simulations use the installed transistor and op-amp models. The component temperature limitations remain in the [model register](../simulation/models/README.md).

## Why the larger values recover more slowly

The NPN output stage sources current. After the load disconnects, the bleed also has to absorb any current arriving from held channels before it can discharge the output capacitors. For example, 270 Ω draws 0.926 mA at 250 mV, while 470 Ω draws 0.532 mA. An injected 0.25 mA is a sensitivity case, roughly the scale of eight 100 kΩ gate-to-source resistors with about 3 V across each. The actual net return current depends on gate voltages, sense paths and channel states.

The last column uses eight matched cases per resistance at +65 °C and 3.465 V. Scale C3 and C7 together by 0.8 or 1.2, their ESRs together by 0.2 or 5, and inject 0 or 0.25 mA DC from supply to output. C8 retains its nominal value. Recovery is the maximum absolute departure from the late release mean between 1 and 20 ms after release. Both 330 and 470 Ω have their largest residual with high capacitance, low ESR and injected current. These are circuit sensitivities. A held cell has its own transfer from rail motion to terminal voltage.

In the two-channel fixture at 27 °C, 3.3 V, 17 mA external-load release moved the 0.600 V perovskite victim by +12.10 mV with 100 Ω and +12.29 mV with 270 Ω. Tandem sweep entry gave −12.74 and −12.76 mV respectively. Two common initial-state sets gave the same peaks within 0.002 mV. The standalone power saving is real within the model. Neither bleed value brings the coupled peaks inside DYN-04's 5 mV limit.

## Reproduce

Run the two published adapters from the repository root. Use the same flags for each comparison.

```sh
for booster in simulation/circuits/booster.json simulation/circuits/candidates/booster_270.json
do
  python3 -m simulation.characterize.cli "$booster" load-step \
    --abstol-a 1e-10 --vntol-v 1e-5 --timeout-s 90
  python3 -m simulation.characterize.cli "$booster" loop --load-ma 0 \
    --abstol-a 1e-10 --vntol-v 1e-5 --timeout-s 90
done
```

For the stress comparison, make a copy of the candidate next to the original and set `RBLEED` on `X_BOOST`. Its nominal `C3_VALUE`, `C7_VALUE`, `R_ESR3_VALUE` and `R_ESR7_VALUE` are 47 µF, 10 µF, 5 mΩ and 10 mΩ. Apply the indicated factors on that instance, add `I_return supply output DC 250u` inside the wrapper for the injection case, and run `load-step --temperature 65 --supply-v 3.465` with the same numerical flags. Use the coupled command in the [coupling diagnosis](coupling-diagnosis.md) with `--booster` to compare the resistances at a shared starting state.
