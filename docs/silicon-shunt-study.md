# Silicon current shunt for the eight-channel build

Use **1.05 Ω as the preferred silicon shunt candidate**. At 10.000 mA through the shunt it gains 40.2 mV of raw current-output headroom in the adverse temperature calculation below. The ADC current increment grows by 0.0035 µA and the nominal 10 mA compliance test gives the same terminal voltage to the nearest microvolt. The [candidate adapter](../simulation/circuits/candidates/silicon-shunt-1r05.json) uses the adopted channel core and vendor INA190A4 with the shunt and its nominal decode changed together. The two-channel engineering board has no silicon channel. [Acquisition review](acquisition-review.md) · [Provisional baseline](current-iteration.md)

## Raw IMEAS at full scale

| At 10.000 mA **shunt** current | 1.07 Ω | 1.05 Ω |
| --- | ---: | ---: |
| Nominal IMEAS | 2.3900 V | 2.3500 V |
| Limited 25 °C corner in the acquisition review | 2.4031 V | 2.3629 V |
| Expanded adverse 25 °C screen below | 2.4095 V | 2.3694 V |
| Adverse excursion from 25 °C to either −15 or +65 °C | 2.4136 V | 2.3734 V |
| Remaining to 2.400 V at either temperature extreme | −13.6 mV | +26.6 mV |
| ADC increment at nominal 2.560 V reference | 0.1825 µA | 0.1860 µA |
| Current equivalent of 15 µV initial / 3.2 µV thermal input offset | 14.02 / 2.99 µA | 14.29 / 3.05 µA |

The expanded screen uses `IMEAS = VBIAS + G × (Ishunt × R + Vos)`. Start with a 2.5025 V raw reference, 89.1 kΩ top / 10.1 kΩ bottom divider, +0.1% shunt and +0.3% gain. At either 40 °C excursion, apply +825 ppm to the raw reference (full datasheet TC box), +1,000 ppm to the shunt and divider bottom, −1,000 ppm to the divider top and +280 ppm to gain. The resulting corner values are 0.255459 V bias and 200.656 V/V gain. Drift signs maximize output independently at either endpoint. The 25 ppm/°C resistor values are design allocations requiring part selection. [AD5676R Table 3](https://www.analog.com/media/en/technical-documentation/data-sheets/AD5672R_5676R.pdf) · [Thermal assumptions](thermal-measurement-accuracy.md)

Use +15 µV input offset with +80 nV/°C over 40 °C. Add input-referred allowances for common-mode rejection (12.2 V excursion at 132 dB), supply rejection (1.665 V × 5 µV/V) and reference rejection (1.4825 V × 3 µV/V). The resulting input allowance is +30.84 µV at 25 °C and +34.04 µV at either extreme. The current represented by the latter is a raw error prior to calibration. The shunt and gain drift together contribute approximately 12.8 µA at 10 mA after room calibration for either value. Each additional 1 µV of Kelvin pickup contributes 0.935 or 0.952 µA, respectively. The raw headroom screen leaves buffer offset, loading, nonlinearities, transients and temperature gradients to be bounded. [INA190 §6.5](https://www.ti.com/lit/ds/symlink/ina190.pdf)

## Matched ngspice results

Both adapters used ngspice 47, Gear, `reltol=1e-4`, `abstol=1e-10 A`, `vntol=1e-5 V`, 5 µs maximum step, nominal harness, 3.3 V, sweep return, seed 0 and zero jitter. The models use ideal 250 mV bias and return. The 27 °C fast sweep used the 1.9 V, 8.5 mA Norton fixture, 1 µF and 1.667 ms dwell. Range used 100 nF, electronics full scale and one forced calibration at 25 °C. Compliance used 100 nF and 10 mA Norton short-circuit current. [1.07 Ω runs](../simulation/runs/silicon-shunt-study/1r07/) · [1.05 Ω runs](../simulation/runs/silicon-shunt-study/1r05/)

| Measurement at 27 °C | 1.07 Ω | 1.05 Ω |
| --- | ---: | ---: |
| Fast sweep, point 59, 0 V, 8.49959 mA terminal, 1.2–1.5 ms after update | +0.252 mV | +0.252 mV |
| Minimum terminal voltage during final update and hold | −3.0525 mV at +0.4825 ms | −3.0524 mV at +0.4825 ms |
| Largest magnitude of sampled sweep current error, point 59 | −7.171 µA | −7.296 µA |
| Compliance at 0 V command, 9.99930 mA terminal, 114.4–118.0 ms | +0.134 mV | +0.134 mV |
| Forced range, raw points with full observation | 15/20 | 17/20 |

Read-only internal traces from the 10 mA forced range reveal how current bypasses the shunt. At 2.200106 V terminal, both circuits carried 9.998938 mA at the terminal and 9.995672 mA through the shunt. At the zero command, each carried 10.000000 mA at the terminal and 10.000003 mA through the shunt. The modeled IMEAS at that near-zero cell voltage was 2.38845 V and 2.34845 V respectively. The four samples span 34.4–38.0 ms. The same nominal node voltages and sample instants were replayed with the additional outputs `v(xdut.imeas)` and `(v(force_p)-v(xdut.drain))/Rshunt`. The modeled bypass at either point is too small to recover the 1.07 Ω initial-tolerance deficit. [1.07 Ω branch traces](../simulation/runs/silicon-shunt-study/1r07/range-dpsqf600/internal-observations/) · [1.05 Ω branch traces](../simulation/runs/silicon-shunt-study/1r05/range-iwujb6i0/internal-observations/)

The candidate's forced current fit gave gain 1.00007153 and intercept +6.509 µA. Its largest corrected current error among the 17 observed raw-command points was +0.166 µA at 2.200106 V and 9.998938 mA. Two clamped-zero-current points and the 5 mA / 0.110 V point were unavailable. The baseline's zero-current reference failed, preventing a calibrated comparison. Both shunts' −15 and +65 °C sweeps stopped at the initial timepoint inside the vendor INA190 model, which omits temperature effects. Hardware selection still needs a bounded shunt specification and a temperature test of terminal current and raw IMEAS with the actual shared bias and ADC driver. [Model limitations](../simulation/models/README.md)
