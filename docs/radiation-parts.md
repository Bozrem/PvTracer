# Radiation evidence for the shared analog chain

18 November 2026 · Pre-fabrication review

Keep an independent absolute-reference check and an independent path to
inhibit the loads and remove payload power. The DAC reference affects every
cell command and both readout channels. A proportional shift can move the
actual cell voltage while the reported voltage still agrees with the command.
Use the [thermal and radiation plan](thermal-radiation-plan.md) for the mission
environment and the [specification](specification.md) for acceptance limits.

## Baseline parts

The vendor documentation and exact part-name searches of public NASA and ESA
records yielded no applicable total ionizing dose (TID), displacement damage,
or single-event effects (SEE) results for these four baseline families. The
search covered the [2025 GSFC compendium](https://ntrs.nasa.gov/citations/20250006510),
[2026 GSFC compendium](https://ntrs.nasa.gov/api/citations/20260005927/downloads/2026-Ryder-NSREC-DWposter_RevB.pdf),
[JPL public database page](https://www.jpl.nasa.gov/go/space-radiation/radiation-database/)
and [ESA public index](https://esarad.esa.int/?id=255). The GSFC legacy database
link returned 404 and ESA gates report downloads. Exact order codes and lots
remain open under ARCH-04. Radiation susceptibility remains unknown.

| Baseline device | Consequence and first decision |
| --- | --- |
| **AD5676R**, octal DAC and 2.5 V reference | All commands, VBIAS and both ADC reference branches depend on this device in the baseline topology. Use the 20-lead TSSOP for ARCH-07 and STATE-01. Its `RSTSEL` pin selects hardware midscale reset. LFCSP and WLCSP power up at zero. `AD5676RBRUZ` and `AD5676RBRUZ-REEL7` are orderable B-grade TSSOP candidates. Check reference drift, output gain and offset, code or gain changes, reference enable, analog output glitches and supply current. [ADI datasheet, hardware reset and ordering guide](https://www.analog.com/media/en/technical-documentation/data-sheets/ad5672r_5676r.pdf) |
| **ADS8866**, separate voltage and current ADCs | Check each converter's gain, offset, linearity, conversion failures and supply current, including conversions during a DAC update or mux transition. With an independent stable input and separately observed ADC-reference pin voltage, the fixture can distinguish converter drift from reference-buffer drift. [TI datasheet](https://www.ti.com/lit/ds/symlink/ads8866.pdf) |
| **TS5A3159**, one hold/sweep return switch per channel | Exercise stuck and unintended return selection, increased on-resistance and leakage, and changes in switching time. Faults can disturb the selected cell through its return path and other cells through VCOMP. The distinct enhanced-product `TS5A3159MDBVREP` has an electrical JESD78 latch-up test in its datasheet. TI's linked reliability report requires sign-in and its irradiation coverage is unverified. [Catalog part](https://www.ti.com/product/TS5A3159) · [EP datasheet](https://www.ti.com/lit/gpn/TS5A3159-EP) · [EP report listing](https://www.ti.com/product/TS5A3159-EP) |
| **TMUX1108**, shared readout multiplexers | A wrong address can return a plausible value from a different channel. Exercise address and enable faults with deliberately distinct input levels. Measure powered leakage through the actual impedances, full-range step settling and output disturbances during conversions. [TI datasheet](https://www.ti.com/lit/ds/symlink/tmux1108.pdf) |

Ask ADI and TI for data on the proposed order codes, package, die revision
and wafer lot, including parametric shifts and SEE conditions. Any proposed
transfer from another package, grade or family needs an applicability review
covering die, process, lot and bias. A vendor test endpoint describes its
tested devices and conditions. Orbit, shielding and lifetime are needed to
determine whether the test covers flight.

## Published results relevant to design options

| Tested part | Published result and PvTracer consequence |
| --- | --- |
| **ADC168M102R-SEP**, TI two-converter simultaneous-sampling SAR with integrated mux | Five biased devices per dose-rate split passed vendor parametric limits at 30 krad(Si), with Co-60 at room temperature, at 10 mrad(Si)/s and 170–260 rad(Si)/s. The SEL report gives zero latch-ups on three boards at 125 °C, AVDD 5.5 V, DVDD 3.6 V, and an effective LET of 48 MeV·cm²/mg using Ag ions. Table 5-1 lists 10⁷ ions/cm² for each board. The product rating lists 43 MeV·cm²/mg. The four pseudo-differential inputs per ADC could simplify a banked readout. Eight cells plus calibration inputs still need extra inputs or banks. The existing 2.560 V reference exceeds the candidate's 2.525 V external-reference maximum. The 47.2 mW typical figure at 3.6 V and maximum throughput warrants checking power at the intended duty against PWR-01. Recheck input common mode, accuracy, timing and recovery. [TID report](https://www.ti.com/lit/pdf/SBAK035) · [SEL report](https://www.ti.com/lit/pdf/SBAK033) · [TI product rating](https://www.ti.com/product/ADC168M102R-SEP) · [Datasheet §6.5](https://www.ti.com/lit/gpn/ADC168M102R-SEP) |
| **TMUX582F-SEP**, TI 8:1 readout mux candidate | Vendor samples passed parametric limits to 30 krad(Si) under Co-60 at room temperature (191 rad(Si)/s and 9.94 mrad(Si)/s). The heavy-ion report observed zero SEL at effective LET 43 MeV·cm²/mg, 125 °C, approximately 10⁷ ions/cm² per run at maximum recommended bias. Its specified 8–22 V supply range requires another rail for the 3.135–3.465 V payload. [TID report](https://www.ti.com/lit/pdf/SCDK004) · [SEE report](https://www.ti.com/lit/pdf/SBOK083) · [TI product limits](https://www.ti.com/product/TMUX582F-SEP) |
| **LM4050WG2.5RLQV**, TI 2.5 V shunt reference | TI lists 100 krad(Si) low-dose-rate qualification. The characterization report lists 0.68% output drift at 100 krad(Si) for the low-dose-rate split exposed at 10 mrad(Si)/s and biased and measured at 15 mA. This exceeds the entire tandem shared-reference screening ceiling below at that dose and operating point. An independent monitor reference needs its own drift budget at the mission dose, bias and operating current. [TI product rating](https://www.ti.com/product/LM4050QML-SP) · [ELDRS report, Fig. 4 and Table IV](https://www.ti.com/lit/pdf/SNAA180) |

## Sensitivity targets for an electrical screen

These are calculated thresholds with one parameter varied and otherwise ideal
branches. Use the beginning-of-life 25 °C calibration and use the unallocated
portion of ACC-07 for any actual positive or negative drift budget. The
[thermal budget](thermal-measurement-accuracy.md#illustrative-adverse-subtotals)
already consumes part of the allowance. Verify the reference topology on the
integrated schematic before carrying these values forward.

| Injected change | What to measure and where the threshold occurs |
| --- | --- |
| **Shared 2.5 V reference** | If the reference scales by `1 + p`, the ideal true regulated voltage scales by `1 + p` while readout at a fixed true voltage scales by `1 / (1 + p)`. At the tandem 6.00 V electronics endpoint, a reference decrease of 1,622 ppm (4.06 mV on 2.5 V) uses all 9.75 mV of ACC-07 voltage-readout allowance. Test at a fixed independent terminal voltage for readout and at a fixed DAC command for safe regulation. The shared 2.5 V reference at this threshold still provides a derived ADC reference above the ADS8866 minimum of 2.5 V. |
| **2.560 V ADC reference branch only** | At tandem zero, the unchanged 250 mV VBIAS is present at the ADC input. With `g = 174/499`, a reference decrease of 1,045 ppm (2.68 mV at the ADC reference pins) uses all 0.750 mV of ACC-07 voltage-readout allowance. Measure both ADC reference pins and the raw codes. Check at zero and full scale with an independent source. |
| **Return switch on-resistance** | An added 1 Ω costs 20 mV of force-path compliance at tandem 20 mA. Measure the switch drop and true terminal voltage at the final command. REG-02 still requires at least 50 mV of remaining compliance. At the stated 17 mA maximum, check the 0–3 mV end point independently per ACC-04. |
| **Mux/reference settling** | At nominal 2.560 V, 0.25 ADC LSB is 9.77 µV at the ADC input. Use a full-range mux step with the actual selection schedule, driver and filters. Compare the first accepted conversion, 1.2 ms after the DAC update, with the settled value. Inspect all four accepted conversions for a transient or false channel. |

The illustrative matched, lower-impedance thermal subtotal leaves 0.076 mV
at tandem zero before omitted terms. If the ADC reference branch consumed
that entire remainder, a decrease of about 106 ppm (0.27 mV at the reference
pin) would use it up. Set the actual test limit after completing ACC-06.
[Thermal error budget](thermal-measurement-accuracy.md#illustrative-adverse-subtotals)

## First-board bench work and flight disposition

1. **Expose the signals needed to diagnose drift.** Preserve probe access to
   raw reference, VBIAS, VCOMP, each ADC reference pin and DAC setpoints.
   Provide an input for an independent known voltage that reaches both
   acquisition chains. Use an external traceable source on the engineering
   article. An onboard source for flight needs an end-of-life error budget and
   a threshold that leaves margin for ADC, mux and measurement uncertainty.
   VBIAS and half-reference checks remain constant in ADC codes under ideal
   common drift. If providing external DAC-reference substitution, isolate its
   drive until the AD5676R internal reference is disabled. The internal source
   enables at power-up and its state must be dealt with during reset/recovery.
   [AD5676R reference setup](https://www.analog.com/media/en/technical-documentation/data-sheets/ad5672r_5676r.pdf)
2. **Inject drift and control faults with a cell emulator.** Retain the
   25 °C coefficients at −15 and +65 °C and supply endpoints. Exercise a
   wrong DAC code, wrong mux address, ADC interruption and stuck return in
   hold and during the tandem sweep with another channel holding. Include a
   zero-scale DAC code, which requests a negative target in the nominal
   servo because VBIAS is 250 mV. Record continuous Kelvin minima and time,
   victim disturbance, the first affected sample, the samples invalidated and
   time to safe hold. Verify limits and recovery against DYN, STATE and SAFE.
3. **Test the independent shutdown path.** Draw a sustained fault current on
   the switched rail with a programmable load while the acquisition task is
   stalled. Test with the normal electrical load and adverse externally driven
   pins. Verify independent interruption and gate inhibition, record peak
   current, time and energy before cut-off, and check the SAFE-01 rail decay
   below 0.1 V within 250 ms with no backfeed. Apply the cell reverse-voltage
   limit during power faults and verify controlled restart. Set the trip
   current and allowable energy using the selected parts and spacecraft bus
   limits. This emulation measures containment of the injected fault.

For Gate C, use the mission environment and the surviving drift margin to
choose between applicable vendor/lot data, a part change or targeted testing.
If the baseline is retained and applicable data remain unavailable, prioritize
biased AD5676R TID testing with reference and code-transfer measurements, and
powered SEE evaluation of the critical shared chain in hold and sweep. Define
dose, dose rate, LET/energy, fluence, bias, temperature and acceptance limits
before scheduling. Record the actual package and lot, an unexposed control,
and pre/post and anneal timing. Retain heavy-ion/proton SEE and displacement
damage dispositions as separate flight items based on the mission environment.
