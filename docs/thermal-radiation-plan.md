# PvTracer thermal and radiation research plan

17 November 2026 · Pre-fabrication planning

Start with three questions that can change the first PCB: how much hot/cold
drift the calibrated instrument can tolerate, whether the load devices can
safely shed heat, and whether the payload can contain a radiation fault
without damaging a cell or disturbing the spacecraft bus. Use datasheets,
existing SPICE fixtures, and published radiation tests first. Borrow lab
equipment for the remaining measurements and reserve paid testing for
specific risks that could change a part or a layout decision.

The [current SPICE baseline](current-iteration.md) gives useful nominal analog
results. Some calibration and coupling results are unavailable, and the channel
adapters use private ideal VBIAS sources and analog readout. The
[engineering specification](specification.md) defines the release gates and
acceptance limits for the complete instrument.

The [measurement-accuracy evaluation](thermal-measurement-accuracy.md)
quantifies drift against the 25 °C calibration and records the first hot
and cold runs. Voltage-sense leakage, resistor ratio tracking, and the
shared VBIAS divider are the first pre-layout accuracy priorities.

## 1. Get the mission inputs and exact parts

| Ask | Who to get it from | How it will be used |
| --- | --- | --- |
| Orbit altitude or perigee/apogee, inclination, mission duration and credible orbit range | Mission and integration team | Estimate radiation exposure over the mission and sun/eclipse durations. Record assumptions and tool versions. |
| Board and coupon locations, enclosure materials and thickness by direction, openings, board stackup and mount geometry | Mechanical and integration teams | Bound shielding at the electronics separately from shielding at the exposed coupons. Identify heat paths through mounts, copper, harnesses and nearby surfaces. |
| Hot/cold mount and surrounding surface temperatures, sun and eclipse profiles, attitude assumptions and nearby electronics dissipation | Spacecraft thermal team | Set board and coupon temperature boundaries. Until available, use ENV-03 for electrical screening and mark the orbital temperature prediction open. |
| Hold, sweep, eclipse, startup and fault duty, allowed payload fault current and bus disturbance | Power and flight software teams | Set dissipation cases and verify that the OBC can shut the payload down when the tracer is hung or partially powered. |
| Exact part/order codes and packages, especially the load MOSFET, booster BJT and power switch. Obtain coupon stack, encapsulation, limits and spare-sample availability. | PvTracer and payload science teams | Match radiation reports to the hardware, find package-specific thermal data and choose representative samples for bench work. |

Keep provisional inputs in the Gate A assumptions register with a range,
origin, owner and decision if the range is exceeded. Keep radiation results
conditional on the modeled orbit and geometry. Treat the provisional silicon
SPICE stuffing as its own configuration when assessing results.

## 2. Thermal work before fabrication

### Estimate operating temperatures and check layout

1. Build a power map from the schematic, datasheets and SPICE. Track input
   power and local dissipation separately. Cell-supplied power dissipated in
   the load path still heats the board even though PWR-01 excludes it from
   payload input power. Record the load MOSFET's actual `VDS × ID` along the
   IV curve, shunt `I²R`, the VCOMP booster transistor loss at maximum
   supply, and quiescent/converter power. Start with hold, a normal sweep,
   repeated sweeps, full-scale continuous selected sweep, and cold startup.
   The tandem 120 mW full-scale rectangular bound in PWR-02 is a starting
   bound. Check the actual operating trajectory and worst attainable hold.
2. Start with a small spreadsheet or thermal-resistance/capacitance model
   for hot devices, the precision analog area, PCB, mounts, spacecraft
   structure and illuminated coupons. Include conduction through the board,
   mounting/contact and harness, and radiative exchange with the enclosure
   or space. Use spacecraft temperature boundaries where available. For the
   exposed coupons, include sun, eclipse, Earth IR and albedo as applicable.
   Vary contact conductance and copper spreading first. Add a detailed model
   only if those uncertainties or a local hot spot could change the layout.
   A datasheet's still-air junction-to-ambient number depends on its test
   PCB. Use the modeled conduction and radiation paths to estimate flight
   junction temperatures. [NASA SmallSat thermal
   control](https://www.nasa.gov/smallsat-institute/sst-soa/thermal-control/) ·
   [TI package thermal metrics](https://www.ti.com/lit/pdf/spra953)
3. Check the chosen MOSFET's DC linear safe operating area (SOA) at the
   actual voltage, current, gate drive and estimated hot junction temperature.
   Flag missing applicable DC SOA data before freezing the part. Check the
   booster transistor's SOA, continuous load and load release. Apply the
   PWR-03 junction margin of at least 20 °C below absolute maximum at the
   extended ambient endpoints. Review copper area, heat flow to the mounts
   and location of the reference and matched resistors. Identify where board,
   hot-device and coupon temperature can be measured on the engineering
   article, and check that instrument access preserves leakage-sensitive nodes.

### Estimate drift with one room-temperature calibration

Use the ENV-03 board temperature points of −15, +25 and +65 °C for accuracy.
Use −40 and +85 °C for safe startup, bounded outputs and recovery. Use local
component temperature estimates for drift and self-heating. Calibrate each
as-built parameter set once at 25 °C and nominal supply, as in CAL-02/03,
then reuse those coefficients at hot/cold and in later radiation drift cases.

- **Readout and accuracy.** Bound the shunt TCR, resistor ratio tracking
  and local gradients, op-amp/current-amp offset and bias, switch/mux and
  PCB leakage, DAC/ADC errors and reference drift. Propagate shared reference
  changes together and compare against independent Kelvin voltage/current.
  Apply ACC-06/07, including the 25% pre-fabrication reserve. Keep typical
  values and unsupported parameters visible in the budget. The installed
  INA190A4 model omits temperature and warns of discrepancies below 5 V.
  The OPA2310 model also omits key temperature behavior. Verify data for
  the selected part at the actual supply, common mode and signal swing.
  [Model register](../simulation/models/README.md) ·
  [INA190 datasheet](https://www.ti.com/lit/ds/symlink/ina190.pdf)
- **Voltage-sense leakage.** A 1 nA change at each sense input in opposite
  directions gives 0.998 mV cell-referred error with 499 kΩ input
  resistors. ACC-07 leaves 0.750 mV at zero for the entire readout error.
  The [hot leakage sweep](thermal-measurement-accuracy.md#controlled-leakage-injection-65-c)
  confirms the size of the shift in silicon and tandem. Verify cleanability,
  hot leakage, and low-light loading before choosing the sense impedance.
- **Control and shared rails.** Check cold gate headroom, hot leakage,
  compensation and reservoir capacitance/ESR across temperature, and
  switch on-resistance and switching behavior. Early screens should include
  the tandem zero endpoint, both directions of the VCOMP load step, and a
  sweep with a second channel holding. Check both the accepted samples
  and continuous terminal excursions. Finish applicable coverage with the
  integrated reference and converter chain per ACQ-03 and VER-03.

Use [existing characterization](../simulation/README.md) for forced
`range`, `compliance`, `step`, `sweep`, `loop`, booster `load-step`
and `coupling`. The forced calibration protocol uses the 25 °C reference.
Check model support before interpreting a `--temperature` run. Use the
existing harness/leakage fixture inputs and put circuit-side perturbations
in the netlist and adapter under the [circuit API](../simulation/CIRCUIT_API.md).
Match fixture, condition, seed, sampling schedule and numerical controls for
candidate comparisons. Record the measured value, margin, channel/mode,
operating point, sample window or extremum time, and run link. Keep missing
results open under the specification. Discuss any required new measurement
definitions, observation windows or reference circuits separately.

## 3. Radiation work before fabrication

### Estimate exposure and collect part evidence

Use ESA SPENVIS with the credible orbit range and lifetime. Start with
SHIELDOSE-2 dose-versus-depth for silicon behind aluminum to screen full-life
total ionizing dose (TID). Use plausible shielding thicknesses at the board
and retain model, geometry, confidence assumptions and units. Refine with
actual directional geometry if thin paths or location change a decision.
Keep proton/electron fluence spectra for displacement-damage assessment and
proton/heavy-ion environments for single-event assessment. Estimate event
rates only where relevant cross-section data and the corresponding environment
are available. Keep a separate exposure estimate for the coupons and their
cover stack. [ESA SPENVIS](https://www.spenvis.oma.be/) ·
[ESA SHIELDOSE-2](https://nom.esa.int/models/sd2)

Build a one-row-per-part, per-effect evidence register. Record order code,
manufacturer, package, die/process and lot where known, circuit consequence,
test source, dose/fluence/particle energy or LET, dose rate, bias, temperature,
anneal, conditions monitored and result. Grade evidence as applicable,
analogous or missing. A related part or a report at a different bias can
guide a sensitivity study. Give it flight credit only after documenting
applicability, including any relevant lot or process differences. Search
vendor reports, NASA GSFC/JPL and ESA before pricing a test. Start with
the AD5676R DAC/reference and ADS8866 ADCs, the VBIAS/VCOMP chain, the
TS5A3159 return switch and TMUX1108 readout mux, the selected load MOSFET
and upstream power-control hardware. Include the OPA2333 and INA190A4 in
the precision drift review and the exact booster BJT in the displacement
damage and dose review.
[NASA GSFC test results](https://ntrs.nasa.gov/citations/20250006510) ·
[JPL Radiation Effects Database](https://www.jpl.nasa.gov/go/space-radiation/radiation-database/) ·
[ESA radiation reports](https://esarad.esa.int/) ·
[ECSS radiation hardness assurance guidance](https://ecss.nl/standard/ecss-q-st-60-15c-rev-1-radiation-hardness-assurance-20-march-2025/)

### Test what the circuit can tolerate

| Effect | Pre-fabrication work | Decision it informs |
| --- | --- | --- |
| **TID**, gradual drift from accumulated ionizing dose | Inject data-backed changes in offset, gain, leakage, reference, supply current, switch resistance or MOSFET threshold. For missing data, vary the relevant parameters until an accuracy, startup, stability or power limit is crossed. Keep the beginning-of-life calibration. | Put the tolerable drift beside the available test data. Replace, selectively shield, monitor or test a shared part if small drift consumes the margin. An independent reference check is valuable where shared drift can escape existing checks. |
| **Displacement damage**, cumulative damage to the material | Bound booster BJT gain loss and check base-drive headroom, dissipation and VCOMP regulation. Study coupon IV and relaxation changes with stack-relevant evidence and surrogate cell cases. | Determine whether BJT data or a different booster device is needed. Identify which coupon effects could limit the mission measurement or be mistaken for electronics drift. |
| **Recoverable single-event effects**, brief analog glitches or digital state corruption | Inject bounded pulses at relevant analog nodes through circuit candidates. Exercise wrong ADC samples, DAC/register upset, bad mux selection, stuck return command and controller reset with firmware or interface tests. Include an event during a sweep and during hold. | Check terminal minima, victim disturbance, detection and first invalid sample, data discarded, restored DAC/return state and recovery time against DYN, STATE and SAFE requirements. Use pulse amplitudes and durations as sensitivity variables unless a report supports them. |
| **Potentially destructive single-event effects**, such as latchup or power-device damage | Emulate sustained overcurrent and verify independent current limiting/shutdown, switched-rail decay, lack of backfeed, terminal safety and controlled restart. Review energy delivered before removal at worst credible temperature and supply. Screen the selected MOSFET for relevant event data at actual bias. | Define which faults the OBC/power design can contain and where a part substitution or targeted test is needed. A shutdown test measures the response to a simulated fault. Device susceptibility and survival require applicable radiation evidence. |

Combine the most consequential data-backed aging or drift bounds with hot
leakage, cold headroom and adverse supply where those conditions can coexist.
Keep the absolute voltage/current errors and reverse-voltage exposure
visible. A parameter threshold from SPICE describes circuit tolerance.
Conversion to dose or event rate requires measured device response.

## 4. Get useful lab evidence before ordering a PCB

- **Electronics.** If compatible vendor evaluation boards or purchased
  samples are available, borrow lab temperature equipment and measure the
  INA190A4 and the reference/readout bottleneck first. Use a stable isolated
  input or source and independent instruments, record actual device
  temperature, and repeat the same room-temperature checks after hot/cold
  exposure. Use the measurements to tighten or reject screening bounds.
  Treat board leakage, gradients, solder joints and vacuum heat paths as
  correlation items for the actual assembly.
- **Solar cells.** Use spare representative perovskite, silicon and tandem
  coupons with an independent source-measure unit and controlled illumination
  if available. Record coupon temperature, light level and spectrum,
  pre-bias/hold time, scan rate and direction, encapsulation and time since
  exposure. Compare IV and power around maximum power, low-current
  behavior, and voltage-step relaxation at cold, room and hot temperatures.
  Use a repeat at the original temperature and a matched unexposed control
  for any irradiation campaign to separate reversible temperature/history
  effects from lasting degradation. Transfer only supported IV and transient
  ranges into the tracer fixtures. Published results are specific to the
  cell stacks, particles and exposure conditions tested.
  [Perovskite stability reporting](https://doi.org/10.1038/s41560-019-0529-5) ·
  [Perovskite tandem proton irradiation study](https://doi.org/10.1016/j.joule.2020.03.006)
- **Paid testing.** Purchase beam time only once an unresolved part or
  coupon risk has a named design decision and a test with useful conditions
  and measurable limits. Ask partner labs about shared runs and simple
  part-level fixtures first. For a precision part, log parametric drift as
  well as function. For a transient or latchup risk, log powered behavior
  in the relevant mode and record recovery or permanent damage. Use actual
  parts/lots where practical and preserve pre/post baselines.

## Decisions before spending on hardware

| When | Evidence to have in hand |
| --- | --- |
| **First work pass** | Build the mission-input and part-evidence registers. Start the thermal error budget with leakage, the INA190A4 and shared references. Calculate tandem MOSFET and booster dissipation/SOA. Use those results to choose the first simulations and any borrowed lab setup. |
| **Before two-channel engineering fabrication (Gate A)** | Use the existing gate. Record the thermal/PWR and accuracy margins or unresolved failures, freeze parts and footprints, and resolve any need for changes to sensing impedance, heat paths, monitoring or shutdown. For unresolved flight radiation questions, retain the part substitution or test decision and identify PCB choices that could make it expensive later. |
| **Before scaling and before flight (Gates B and C)** | Correlate first-board hot/cold electrical and thermal behavior on actual assemblies, then update the model and rerun the eight-channel cases. Correlate and verify flight thermal behavior with representative mounts and thermal-vacuum testing. Close radiation evidence gaps or obtain mission-level disposition for residual risks. Keep the flight release decision tied to the actual configuration. [NASA thermal balance testing](https://s3vi.ndc.nasa.gov/ssri-kb/topics/58/) |
