# PV Tracer A0 - two-channel engineering schematic

> Current requirements: [PvTracer specification, Rev 5](../PvTracerSpecRev5.md). The description below is the historical A0 baseline and does not fully describe later schematic edits. Use the actual schematic/BOM and Rev 5 circuit-consistency checks to determine the released configuration. This README does not establish fabrication readiness.

Created 16 October 2026 with the KiCad MCP and KiCad 10.0.7. Open
`PvTracer_RevA.kicad_pro`, then its root schematic. The six-page review PDF is
`../output/pdf/PvTracer_RevA.pdf`.

This is an initial circuit for review and simulation, not a fabrication release.
There is no PCB layout, component qualification, simulation result, or measured
performance in this revision.

The flight architecture moved on 19 October 2026. Rev 4 of the plan
(`../PvTracerPlanRev4.md`) rescales the eight-channel instrument to the cell
limits in `../cell-ranges.json`: 1.2 V / 3 mA perovskite, 1.9 V / 8.5 mA
silicon, and 5.2 V / 17 mA tandem, with a commanded zero inside ±5 mV. On 22
October 2026 the always-on shared return was rejected for battery reasons;
hold current circulates locally through a per-channel switch. This schematic
is still the two-channel bench article. Its 0.100 Ω and 0.030 Ω shunts and
its unity-gain voltage path match the retired current levels, not Rev 4.

## Circuit included

- One perovskite channel, nominal 100 mA full scale, 0.100 ohm shunt.
- One tandem channel, nominal 350 mA full scale, 0.030 ohm shunt.
- Independent four-wire cell connectors and differential Kelvin voltage feedback.
- One OPA2310 dual amplifier per channel: difference amplifier plus CV servo.
- One gain-200 INA190A4 per channel with a quiet 0.250 V output bias.
- AD5676R octal 16-bit DAC; two outputs used, six intentionally disconnected.
- Two TMUX1108 8:1 readout muxes and two ADS8866 ADCs with a shared CONVST and
  separate data outputs. A third OPA2310 buffers the two ADC inputs.
- A fourth OPA2310 buffers the reference and quiet bias. ADC reference is
  nominally 2.560 V, providing margin above the ADS8866's 2.5 V minimum rather
  than relying on an exactly 2.500 V nominal source at its lower limit.
- Bench power, external compliance-rail input, manual return selection, removable
  gate ARM links, analog debug headers and explicit reset/pull states.

The project-local `PvTracer.kicad_sym` and relative `sym-lib-table` contain the
five added IC symbols. Generic KiCad resistor, connector, capacitor, and MOSFET
symbols supply the remaining parts. Specific orderable load MOSFETs and
four-terminal shunts, and their footprints, are deliberately unselected. Other
assigned footprints are candidates pending physical package audits. The generic
MOSFET pin numbers are logical placeholders, not a selected device's pinout.

## Changes from Rev 3

Each SENSE- lead terminates in its own differential amplifier. There is no common
negative-sense merge. Shared FORCE- power distribution does not replace Kelvin
sensing. Ideal unity-gain relationships are:

```
VMEAS = VBIAS + SENSE+ - SENSE-
VSET  = VBIAS + desired_cell_voltage
IMEAS = VBIAS + 200 * shunt_resistance * force_current
```

VBIAS is the quiet measurement offset; VCOMP is the high-current compliance rail.
They are separate nets. Calibrate actual bias, reference, voltage and current
transfer functions. The approximately microamp sense-network current bypasses
the force-current shunt and belongs in the error budget. Sharing the voltage
feedback/readout amplifier can conceal its offset without an independent
terminal-voltage calibration.

The unity-gain circuit targets up to approximately +2.25 V differential with the
2.5 V DAC span. Higher-voltage tandem operation is not implemented. A higher
range needs a matched gain change on both sides of the differential amplifier,
revised setpoint/calibration equations and verified input/common-mode limits.

The unsuitable high-current analog return switches, coupled mux/decoder sweep
selection, shared Kelvin merge, AD5686R octal assumption, and 3.3 V ADS8353 supply
assumption are not carried into this schematic.

## Bench interfaces and return selection

J1 supplies current-limited 3.3 V. J2 supplies an independent nominal 0.250 V
compliance rail capable of at least the selected channel's current, with a
common instrument GND. During a 350 mA sweep the compliance source can supply
approximately 350 mA; this rail is a bench interface, not a completed low-power
spacecraft regulator. Characterize its transient behavior and ability to absorb
return disturbances.

J100/J200: pin 1 FORCE+, pin 2 SENSE+, pin 3 SENSE-, pin 4 FORCE-. Each coupon
must remain floating; connect both sense leads at that coupon's actual terminals.

JP100/JP200 are 3-pin return headers: short 1-2 for HOLD, or 2-3 for SWEEP to
GND. Never short all three. Measurement mux addresses do not change these
connections. Only one channel is intended to use sweep compliance at a time.
JP101/JP201 are gate ARM links, open by default, with a gate-to-source pull-down.
Establish the rails and DAC setpoints before arming. Return changes are a
near-zero-current bench procedure whose transients still need measurement.
These manual interfaces do not implement an automatic switching protocol,
timeout, or controller-loss recovery.

True terminal zero requires sufficient worst-case compliance after shunt,
MOSFET, jumper/contact and both force-lead drops. A 0.250 V rail at 350 mA
allows no more than 0.714 ohm total for zero crossing, or 0.571 ohm for a -50 mV
margin, before other headroom allowances. These are budgets, not proof that the
unselected MOSFET and harness meet them. Holding a voltage requires available
photocurrent; the circuit cannot source arbitrary positive bias in darkness.

J3 is a 20-contact bench logic interface, not the prior ten-signal flight
connector. Its schematic net labels specify the pinout. Pin 19 is a 3V3_A
monitor, not an invitation to connect another power source. Power through J1.
The draft has no off-state I/O isolation, rail discharge/protection circuit or
onboard eFuse; external I/O must follow the powered bench rail.

## Readout and firmware contract

Both muxes share address A2:A0 and active-high EN. Address 0 selects perovskite,
1 tandem, 2 GND, 3 VBIAS, 4 VREF_ADC, 5 VCOMP, and 6/7 GND. VREF_ADC readback
is a clipping/ratio check, not an independent absolute reference calibration.

Both ADCs use DIN tied high for three-wire CS operation. Drive their common
CONVST and capture their separate data pins with a compatible RP2350 PIO/GPIO
implementation. Follow the ADS8866 conversion and readout timing; allow mux,
driver, reference and RC settling before sampling. No firmware or timing tests
are included. A common trigger does not establish the complete system's aperture
matching or settling performance. DAC reset selects midscale, GAIN is low and
LDAC is low. Program the intended voltage before closing the ARM links.

## Checks and remaining work

Run `python3 hardware/verify_connectivity.py` from the repository root. Set
`KICAD_CLI` if KiCad is installed elsewhere. It regenerates the real XML netlist,
ERC report, draft BOM, and connectivity report under `hardware/verification/`.
The JSON connection contract is `design-intent.json`; update it intentionally
when circuit topology changes.

A0 checks passed with six schematic sheets, 86 physical components, 64 checked
net groups and 300 checked pin assignments. ERC reports zero errors/warnings
with the KiCad default ignored checks recorded in `verification/erc.json`.
Independent topology assertions also check the separate negative sense leads,
quiet-bias/power-return separation, ADC trigger/data wiring, and return/ARM
header behavior. Each schematic loads through kicad-cli; PDF pages were rendered
and visually inspected. These checks do not establish analog performance or
correct physical pin/footprint implementation.

Before layout: choose and audit load MOSFET linear SOA, gate-drive headroom and
thermal-pad net; choose real Kelvin shunts; verify all package dimensions and
pin maps against exact orderable parts. Simulate the channel, reference/bias,
sampling and shared compliance dynamics. The 2.2 nF compensation, 47 ohm gate
resistor and 100 ohm/1 nF ADC filters are starting values, not validated results.
Rebuild the accuracy and bus-power budgets, validate faults/power sequencing,
then choose automatic compliance selection and protection. Layout should use
the proposed four-layer stack; thermal copper must follow each device's actual
electrical pad net. No layout or DRC has been performed.

## Primary component references

- [OPA2310/OPAx310 datasheet, Rev H, Table 5-3](https://www.ti.com/lit/ds/symlink/opa310.pdf)
- [INA190 datasheet, Rev D, DDF pin table](https://www.ti.com/lit/ds/symlink/ina190.pdf)
- [AD5676R datasheet, Rev E, TSSOP Table 9](https://www.analog.com/media/en/technical-documentation/data-sheets/ad5672r_5676r.pdf)
- [TMUX1108 datasheet, Rev B, TSSOP Table 5-1](https://www.ti.com/lit/ds/symlink/tmux1108.pdf)
- [ADS8866 datasheet, Rev C, Section 6 and three-wire interface](https://www.ti.com/lit/ds/symlink/ads8866.pdf)
