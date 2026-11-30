# Acquisition and reference review

**Keep the 2.560 V ADC reference and the 2.5 V DAC span. Move each ADC’s reference reservoir and input-filter capacitor next to its pins before fabrication. For the eight-channel build, evaluate a 1.05 Ω silicon shunt.** The existing 1.07 Ω value can exceed the 2.400 V analog-signal limit with ordinary initial tolerances. The two-channel engineering board has no silicon channel. [ARCH-04, ARCH-07, ACQ-02–04 and PCB-01](specification.md)

## Converter operating point

Both ADS8866IDGS devices tie AVDD (pin 2), DVDD (10) and DIN (9) to 3V3_A, with AINN grounded. At **3.135 V at the pins**, AVDD has 435 mV above its 2.7 V minimum and DVDD has 1.485 V above its 1.65 V minimum. Both allow 3.6 V. REF independently allows 2.5–5 V. Nominal REF has 60 mV above its minimum and 160 mV above the signal ceiling. Many ADC accuracy limits use 3 V supplies, a 5 V reference and 100 kSPS. [TI ADS8866, §§6–7.5](https://www.ti.com/lit/ds/symlink/ads8866.pdf) · [checkpoint netlist](https://github.com/Bozrem/PvTracer/blob/edd152e/hardware/PvTracer_RevA.dsn)

The AD5676RBRUZ straps select gain one and midscale reset. At 3.135 V supply (allowed 2.7–5.5 V), nominal top code is 2.499962 V at a 2.500 V reference, 635 mV below the rail. The largest nominal command, 2.348196 V at the 1.50 V perovskite electronics endpoint, leaves 151.8 mV to top code. ADI specifies DC performance with unloaded outputs unless stated otherwise. [ADI AD5676R, Table 3 and footnotes, Table 9](https://www.analog.com/media/en/technical-documentation/data-sheets/AD5672R_5676R.pdf) · [channel gains](current-iteration.md)

## Reference capacitors and simultaneous conversions

U1 senses its output before R3 (1 Ω). Both REF pins, three 22 µF capacitors and the 20 kΩ half-reference divider sit after R3. The divider draws 128 µA, lowering nominal REF to 2.559872 V. Using the DAC reference minimum of 2.4975 V and adverse 1% resistors gives 2.55612 V before buffer offset, drift and SAR loading. Both ADCs draw code-dependent charge on the same trigger. TI gives 35 µA typical per device at mid-code, 100 kSPS and 5 V REF. Peak current at 2.560 V remains unknown. [Checkpoint power/reference schematic](https://github.com/Bozrem/PvTracer/blob/edd152e/hardware/Power_Reference.kicad_sch) · [TI ADS8866, §§7.5 and 9.3.2](https://www.ti.com/lit/ds/symlink/ads8866.pdf)

| ADC REF pin | Nearest capacitor pad on VREF_ADC | Intended REF reservoir pad | AINP to input-filter pad |
| --- | ---: | ---: | ---: |
| U6.1, voltage | C4.1, 11.76 mm | C29.1, 44.15 mm | U6.3 to C20.1, 21.45 mm |
| U7.1, current | C4.1, 19.07 mm | C30.1, 45.38 mm | U7.3 to C21.1, 18.76 mm |

Distances use pad centers in checkpoint `edd152e`. TI places the REF capacitor within 2.54 mm, targets less than 2 nH to REF and places the input filter immediately at AINP. Relocate C20/C21 and C29/C30, extract the local loops and verify **at least 10 µF effective per pin** with bias, temperature and tolerance for the chosen capacitor. Probe each REF relative to its own ground during the first and subsequent paired conversions. At 2.400 V input, a 10 µV reference shift produces about 9.4 µV of input-equivalent error. [Pad coordinates](https://github.com/Bozrem/PvTracer/blob/edd152e/hardware/all_pads.json) · [TI ADS8866, §§6, 7.5 and 12.1](https://www.ti.com/lit/ds/symlink/ads8866.pdf) · [Murata capacitor data](https://www.murata.com/en-global/api/pdfdownloadapi?cate=luCeramicCapacitorsSMD&partno=GRM188R61A226ME15%23)

## Silicon current headroom

At 25 °C, assume the nominal 2.500 V raw reference, the archived 1% bias-divider resistors at 89.1 kΩ and 10.1 kΩ, a +0.1% shunt, and +0.3% INA190A4 gain error. This yields VBIAS = 0.254536 V. Use zero amplifier offset and ideal followers to isolate these three terms. TI gives the A4 gain limit for outputs 0.1 V to VS − 0.1 V, at its table conditions of 12 V input common mode and REF = VS/2. Board-specific common-mode, REF and offset errors remain separate terms. [Checkpoint BOM](https://github.com/Bozrem/PvTracer/blob/edd152e/hardware/BOM_PvTracer_RevA.csv) · [TI INA190, §6.5](https://www.ti.com/lit/ds/symlink/ina190.pdf)

| Silicon shunt at 10.000 mA shunt current | Nominal IMEAS | IMEAS with adverse initial tolerances | Margin to 2.400 V | Nominal µA/ADC LSB |
| --- | ---: | ---: | ---: | ---: |
| 1.07 Ω, current baseline | 2.3900 V | 2.40310 V | −3.10 mV | 0.1825 |
| 1.05 Ω, candidate | 2.3500 V | 2.36294 V | +37.06 mV | 0.1860 |

With `IMEAS = VBIAS + 200 × 1.003 × Ishunt × Rnom × 1.001`, the 1.07 Ω case crosses 2.400 V at 9.9856 mA through the shunt. At a 10.000 mA terminal test point, subtract the actual positive-terminal bypass to obtain shunt current. The signal exceeds 2.400 V if that bypass is below 14.4 µA. The ADC still has range at 2.40310 V. Check the 1.05 Ω candidate across temperature, compliance and current accuracy. Its current LSB increases 1.9%. The separate near-zero 10 mA forced-source comparison resolves terminal versus shunt current for this case. [Silicon shunt study](silicon-shunt-study.md) · [current and thermal budget](thermal-measurement-accuracy.md)

## Input settling and timing

The archived TMUX1108 → OPA2310 → 100 Ω / 1 nF C0G path was screened with its existing 0.100 ↔ 2.400 V steps, 7.10 µs acquisition and 27 °C vendor amplifier model. A comparison run used 9.5 Ω / 65 pF for the mux (archived 3 Ω / 13 pF) and a 96 Ω switch with 55 pF switched plus 4 pF fixed for the ADC (archived 50 Ω / 59 pF switched). The mux combines the −40 to +85 °C on-resistance limit with typical 25 °C capacitance. It omits charge injection (−2 pC typical with VS = 1 V, RS = 0 Ω and CL = 1 nF). [Archived deck](https://github.com/Bozrem/PvTracer/blob/edd152e/simulation/cases/decks/analog_readout.cir) · [TI TMUX1108, §6.6](https://www.ti.com/lit/ds/symlink/tmux1108.pdf) · [TI ADS8866, Fig. 40](https://www.ti.com/lit/ds/symlink/ads8866.pdf)

At 3.135 V the revised model's held-minus-settled residual was **−0.0108 µV rising** at the 12.100 µs aperture and **less than 0.001 µV magnitude falling** at 57.100 µs, evaluated against the settled path at 18 and 59 µs. The archived model and the 3.3 V repeats agreed within 0.001 µV, as did halving the 10 ns maximum timestep and tightening all three tolerances tenfold in ngspice 47. At 3.135 V the revised model's steady transfer offsets were +284 µV at 2.400 V and +248 µV at 0.100 V. ACQ-03 allows 9.766 µV of dynamic residual at nominal REF. Ground-channel recovery, finite source impedance, both REF loads, real bit decisions, mismatch and temperature remain unverified. [Archived run conditions and residual definition](https://github.com/Bozrem/PvTracer/blob/edd152e/simulation/cases/analog_readout_settling.json)

DIN high selects 3-wire CS mode. The shared CONVST rising edge samples both ADCs. ACQ-02 spaces samples by 100 µs, leaving at least 91.2 µs acquisition after the 8.8 µs maximum conversion. For fixed-time readout, hold CONVST high for 10.6 µs to include the 20% timing margin, then capture both DOUT lines on the same 16 clocks. Verify host timing and ≤1 µs sample alignment. TI specifies 1.2 µs minimum ADC acquisition. Its OPA2310 settling figure of 1.6 µs typical uses a 2 V step, 5.5 V supply, 10 pF load and a 0.01% band. [TI ADS8866, §§7.6 and 9.4.1.1](https://www.ti.com/lit/ds/symlink/ads8866.pdf) · [TI OPA2310, §6.7](https://www.ti.com/lit/ds/symlink/opa2310.pdf)
