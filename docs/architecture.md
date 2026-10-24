# PvTracer architecture

## Intended instrument

PvTracer measures illuminated cell current–voltage curves while keeping each unselected cell at its own attainable hold voltage. Four-wire sensing measures voltage at the cell terminals. The selected channel sweeps through a dedicated return path; the other channels remain in hold. The final instrument is intended to have eight channels: four perovskite, two silicon, and two tandem. The 4/2/2 population remains a mission assumption.

The current engineering prototype contains a perovskite channel and a tandem channel. It is a design article for validating measurement, control, switching, and simulation-to-bench correlation. It does not demonstrate the eight-channel design, silicon stuffing, flight interfaces, or flight qualification.

## Circuit principles

Each channel has independent voltage feedback, load device, current shunt and amplifier, DAC setpoint, and four-wire cell connection. SENSE+ and SENSE− are measured independently at the cell. The cell remains floating; shared force return distribution does not replace Kelvin sensing.

VBIAS is the quiet measurement offset, nominally 0.250 V. VCOMP is a separate compliance power rail, also nominally 0.250 V. In powered hold, cell current circulates locally through the hold return. In sweep, the selected channel uses the sweep return. The schematic represents independent four-wire channels with separate measurement and compliance rails, and its connectivity contract checks the separation of sense returns, VBIAS/VCOMP, and return selection. This confirms intended topology only; exact device ratings, analog behavior, timing, and physical implementation remain open. Readout mux selection does not control the power-return switches. Switching must be break-before-make. See the requirement details in [ARCH-01 through ARCH-07](specification.md#3-required-architecture-and-component-baseline).

The measurement reports calibrated ADC voltage and current, not values inferred from the DAC command. Shunt current omits current through the positive sense network and any other positive-terminal paths; those contributions and their uncertainty must be included in total cell current. Voltage readout, current readout, and command-to-terminal behavior require separate calibration.

## Current implementation limits

The current schematic and its checks are documented in [hardware/README.md](../hardware/README.md). Exact load MOSFETs and Kelvin shunts, package audits, PCB layout, and physical performance remain open. The simulation model's MOSFET choice does not select the fabricated part. Current-sense model validity at the 3.3 V operating supply remains unresolved. Manual bench interfaces and a schematic connectivity pass do not implement or verify firmware timing, autonomous switching, timeout, controller-loss recovery, or protection.

The sink can hold only where the cell provides enough current and the force path has sufficient headroom. It cannot charge a cell to an arbitrary higher voltage or regulate every zero-light/open-circuit point. True zero and negative terminal voltage depend on compliance after switch, shunt, harness, PCB, and load-device drops. These are explicit operating and verification limits, not assumed capabilities. The full quantitative bounds are in [the specification](specification.md).

## Historical design rationale

Earlier reviews identified risks that remain useful as checks on the current implementation: joining negative sense leads destroys independent Kelvin correction; using a readout mux to switch power couples measurement selection to the return path; VBIAS and VCOMP must remain separate; and a calibration point forced directly at the terminals cannot prove closed-loop command tracking. Historical plans and reviews are available from Git commit `6e5eb7c` when their full reasoning is needed.
