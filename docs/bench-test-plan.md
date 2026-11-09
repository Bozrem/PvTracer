# PvTracer Rev A: Laboratory Bench Bring-Up, Calibration & Verification Procedure

**Document Identifier:** `PVTRACER-PRO-BENCH-001`  
**Revision:** 2.0  
**Date:** 2026-10-29  
**Author:** Lead Bench Verification & Test Procedure Engineer (Wave 2, Package J2)  
**Target Hardware:** PvTracer 2-Channel Engineering Hardware Assembly (`hardware/PvTracer_RevA`)  
**Parent Specifications & Governance:**
- [docs/specification.md](file:///Users/remybozung/PerovSat/PvTracer/docs/specification.md) (Requirements BENCH-01, BENCH-02, BENCH-03, Gate A Item 5, ACC-01–07, DYN-01–04, ACQ-01–08, PWR-01–02, REG-01–03, VER-01–03, CAL-01–04, ENV-01–05)
- [docs/iteration-plan-2026-10-29.md](file:///Users/remybozung/PerovSat/PvTracer/docs/iteration-plan-2026-10-29.md) (Wave 2, Package J2)
- Accepted Proposals: Proposal P1 (Sweep endpoint: 0.0 V command, Perovskite $\le 3.0\ \text{mV}$, Tandem $\le 40.0\ \text{mV}$ ceiling relaxation), Proposal P2 (Active hold qualification from $50\%\ V_{\text{oc}}$), Proposal P3 (MPPT tracking parameters), Proposal P8 (Booster complete-loop crossover $\le 500\ \text{kHz}$).

---

## 1. Document Purpose, Scope & Governance

### 1.1 Purpose
This document establishes the definitive, legally controlled laboratory operating procedure for the initial unpowered inspection, power bring-up, sub-circuit calibration, closed-loop regulation validation, and cross-channel disturbance characterization of the physical **PvTracer Rev A** two-channel engineering hardware assembly.

### 1.2 Scope
This procedure satisfies the mandatory requirements of **Gate A Item 5** ("A bench test plan and suitable calibration instruments/fixtures are identified. Requirements requiring hardware are marked NOT YET TESTED, not PASS") and operational requirements **BENCH-01** (Bring-up order), **BENCH-02** (Hardware-to-simulation correlation), and **BENCH-03** (Actual cell coupon characterization).

The bring-up workflow covers two physical measurement channels:
1. **Perovskite Channel:** Stated $V_{\text{oc}} \le 1.20\ \text{V}$, $I_{\text{sc}} = 3.0\ \text{mA}$ ($3.5\ \text{mA}$ electronics full scale), nominal shunt $R_{100} = 3.01\ \Omega\ 0.1\%$, source degeneration $R_{112} = 30.0\ \Omega\ 1\%$.
2. **Tandem Channel:** Stated $V_{\text{oc}} \le 5.20\ \text{V}$, $I_{\text{sc}} = 17.0\ \text{mA}$ ($20.0\ \text{mA}$ electronics full scale), nominal shunt $R_{200} = 0.511\ \Omega\ 0.1\%$, source degeneration $R_{212} = 2.0\ \Omega\ 1\%$.

### 1.3 Governance & Status Classification Rules
In accordance with **SIM-07** and Section 13 of the Specification:
- All physical hardware requirements prior to execution of this procedure on assembled boards are classified as **`NOT YET TESTED`**.
- Any execution step yielding values outside the acceptable tolerance window must be recorded as **`FAIL`**.
- Incomplete tests, instrument errors, open-loop saturation, unexpected simulator aborts, or missing data records are classified as **`INVALID`**.
- Test results are officially declared **`PASS`** only when all finite measurements satisfy the quantitative acceptance limits with expanded measurement uncertainty accounted for per **CAL-04**.

---

## 2. Laboratory Environment, ESD Precautions & Emergency Safety

### 2.1 Environmental Conditions (CAL-02 / ENV-03)
Testing shall be conducted exclusively within a climate-controlled laboratory meeting the following conditions:
- **Ambient Temperature:** $25.0\ ^\circ\text{C} \pm 2.0\ ^\circ\text{C}$ (continuous recording required for CAL-02 calibration).
- **Relative Humidity:** $30\%\ \text{to}\ 60\%$ non-condensing.
- **Atmospheric Pressure:** Standard laboratory ambient ($86\ \text{to}\ 106\ \text{kPa}$).
- **Air Cleanliness:** ISO Class 8 (Fed Std 209E Class 100,000) or clean laminar bench hood to prevent particulate accumulation on high-impedance op-amp input nodes (preserving SIM-05 $\pm 1\ \text{nA}$ surface leakage budget).

### 2.2 Electrostatic Discharge (ESD) Prevention
All active ICs (OPA2310, OPA333, INA190, ADS8866, TS5A3159, AD5676R / DAC8562) and low-capacitance switching MOSFETs (DMN2024UFDF) are Class 1 ESD-sensitive:
1. Workstations must be certified ANSI/ESD S20.20 compliant with continuous ground monitoring.
2. Operators must wear a calibrated conductive static-dissipative wrist strap ($1\ \text{M}\Omega$ series resistor) connected to Earth ground.
3. Work surfaces must feature static-dissipative mats ($10^6\ \text{to}\ 10^9\ \Omega/\text{sq}$).
4. All soldering and rework irons must possess grounded tips ($< 2.0\ \Omega$ to Earth).
5. All test instrument chassis must be bonded to a common laboratory ground star point to prevent ground-loop ESD spikes.

### 2.3 Emergency Safety & Abort Procedures
The bench technician or test engineer must immediately execute an **EMERGENCY ABORT** under any of the following conditions:
1. **Supply Overcurrent:** Input current from the 3.3 V rail exceeds **50.0 mA** during unconfigured bring-up, or **100.0 mA** during active multi-channel sinking.
2. **Reverse Voltage Inversion:** Terminal voltage on any channel drops below **-20.0 mV** (violating the absolute DYN-03 safety floor).
3. **Thermal Runaway:** Surface temperature on booster transistor $Q_1$ (`MMBT3904`), bleed resistor $R_{12}$ (`100R`), or load MOSFETs ($Q_{100}, Q_{200}$) exceeds **$+65.0\ ^\circ\text{C}$**.
4. **Autonomous Limit Cycle:** Undamped sinusoidal or relaxation oscillation $> 20\ \text{mV}_{\text{p-p}}$ observed on gate drives (`GATE_P`, `GATE_T`) or compliance rail (`VCOMP`).

**Immediate Abort Sequence:**
```
[1] Press OUTPUT OFF on DC Power Supply J1/J3.
[2] Disconnect host controller USB interface to eliminate phantom SPI clamping power.
[3] Open manual gate isolation jumpers JP101 and JP201.
[4] Disconnect cell emulator / SMU Kelvin leads.
[5] Log failure event, timestamp, and all captured oscilloscope waveforms.
```

---

## 3. Laboratory Instrument & Calibration Register

Per **Gate A Item 5** and **CAL-04**, all instruments utilized for hardware acceptance must maintain active, NIST-traceable ISO/IEC 17025 accredited calibrations. Instrument uncertainty must not consume more than $25\%$ of any verified specification tolerance limit.

### 3.1 Primary Test Equipment Register

| Equipment Role | Minimum Required Specification | Recommended Manufacturer & Model | Critical Measurement Role | Required Calibration Interval |
| :--- | :--- | :--- | :--- | :---: |
| **Precision 4-Quadrant SMU** | $\pm 20\ \text{V}$, $\pm 1\ \text{A}$ range; $0.012\%$ basic DC accuracy; $10\ \mu\text{V}$ voltage resolution; $10\ \text{nA}$ current resolution; 4-wire remote Kelvin sensing. | **Keithley 2450** / **Keithley 2400** / **Keysight B2901A** | Ground truth cell emulation; $I_{\text{sc}}$ direct measurement; CAL-02 ADC/DAC calibration source. | 12 Months |
| **6.5-Digit Precision DMM** | $\pm 30\ \text{ppm}$ basic DCV accuracy; $> 10\ \text{G}\Omega$ input impedance on $\le 10\ \text{V}$ ranges; 4-wire resistance mode with $100\ \mu\Omega$ resolution. | **Keysight 34465A** / **Keithley DMM6500** | Rail impedance checks; reference voltage verification ($V_{\text{REF}}, V_{\text{BIAS}}, V_{\text{COMP}}$); Proposal P1 zero-volt endpoint verification. | 12 Months |
| **4-Channel High-Bandwidth MSO** | $\ge 200\ \text{MHz}$ bandwidth; $\ge 2.5\ \text{GSa/s}$; $\ge 10\text{-bit}$ high-resolution acquisition mode; segmented memory depth $\ge 4\ \text{Mpts}$. | **Keysight InfiniiVision 3000TX** / **Tektronix MSO44** | SPI bus timing (ACQ-04); booster transient droop (DYN-03); settling verification (DYN-02); coupling disturbance (DYN-04). | 12 Months |
| **Low-Capacitance Active Probes** | Active single-ended or differential; bandwidth $\ge 500\ \text{MHz}$; input capacitance $\le 1.0\ \text{pF}$; input resistance $\ge 1.0\ \text{M}\Omega$. | **Keysight N2795A** / **Tektronix TAP1500** | Probing high-impedance servo nodes (`FB_SUM`, `GATE_P/T`, `VCOMP`) without altering closed-loop phase margin. | 12 Months |
| **Programmable Dual DC Supply** | Dual-channel $0\ \text{to}\ 6\ \text{V}$, $0\ \text{to}\ 1\ \text{A}$; programmable current limit down to $1.0\ \text{mA}$; low ripple $< 350\ \mu\text{V}_{\text{RMS}}$. | **Keysight E36313A** / **Rohde & Schwarz HMP2020** | Current-limited main power ($3.3\ \text{V}$ rail) and external bias injection. | 12 Months |
| **Cell Emulator & Coupon Fixture** | High-speed silicon diodes ($1\text{N}4148$), low-leakage Zener clamps, metal film resistors, decade capacitor box ($0\ \text{to}\ 1.0\ \mu\text{F}$ C0G/film). | Custom Shielded Enclosure with Kelvin BNC/SMA Connectors | Emulating PV dynamic resistance ($r_{\text{cell}}$), coupon capacitance ($C_{\text{cell}}$), and harness resistance ($R_{\text{harness}}$). | Calibrated before use |
| **Thermal Imaging Camera** | Thermal sensitivity $< 0.05\ ^\circ\text{C}$; spatial resolution $\le 1.0\ \text{mm}$; temperature range $-20\ \text{to}\ +120\ ^\circ\text{C}$. | **FLIR E8-XT** / **FLIR ETS320** | Quiescent and full-sweep thermal profiling of $Q_1$, $Q_{100}$, $Q_{200}$, and bleed resistors. | 24 Months |

### 3.2 Calibration Uncertainty Budget (CAL-04)
Per CAL-04, bench acceptance requires expanded measurement uncertainty nominally at $k=2$ ($95.4\%$ confidence interval):
$$\text{Tolerance Margin} = \text{Requirement Limit} - \left( |\text{Measured Error}| + U_{95\%} \right) \ge 0$$
$$\text{Where: } U_{95\%} = 2 \times \sqrt{u_{\text{inst}}^2 + u_{\text{probe}}^2 + u_{\text{thermal}}^2 + u_{\text{setup}}^2}$$

Reference uncertainty $u_{\text{inst}}$ must not exceed $25\%$ of the respective acceptance limit for any parameter:
- **Voltage Readout (ACC-01, 1 mV floor):** $u_{\text{inst}} \le 250\ \mu\text{V}$. Keysight 34465A provides $\pm (35\ \text{ppm} + 5\ \mu\text{V}) \implies 12\ \mu\text{V}$ uncertainty on $0.250\ \text{V}$ rail ($4.8\%$ of floor).
- **Current Readout (ACC-02, 0.2% FS):** Perovskite $I_{\text{FS}} = 3.5\ \text{mA} \implies 7.0\ \mu\text{A}$ limit; $u_{\text{inst}} \le 1.75\ \mu\text{A}$. Keithley 2450 provides $\pm (0.02\% + 70\ \text{nA}) \implies 770\ \text{nA}$ uncertainty ($11.0\%$ of limit).

---

## 4. Test Points, Jumpers & Hardware Harness Configuration

### 4.1 Test Point Observability Register (PCB-03)

| Physical Schematic Ref | Functional Label | Net Name | Electrical Domain | Nominal Voltage | Diagnostic & Bring-Up Function |
| :--- | :--- | :--- | :--- | :---: | :--- |
| `TP4` | `TP1` / `TP_3V3_A` | `3V3_A` | Analog Power | $+3.300\ \text{V}$ | Main analog power rail voltage & ripple monitoring |
| `TP6` | `TP2` / `TP_3V3_D` | `3V3_IN` / `3V3_D` | Digital Power | $+3.300\ \text{V}$ | Digital bus supply voltage |
| `TP8` | `TP3` / `TP_GND` | `GND` | Clean Analog Ground | $0.000\ \text{V}$ | Primary instrument ground reference |
| `TP7` | `TP4` / `TP_GND_SWEEP` | `GND_SWEEP` | Dirty Sweep Return | $0.000\ \text{V}$ | Sweep return current path prior to Net-Tie `NT1` |
| `TP5` | `TP5` / `TP_VREF_2V5` | `VREF_RAW` / `VREF_ADC` | Precision Reference | $+2.5000\ \text{V}$ | AD5676R $U_2$ pin 18 precision bandgap output (VREF_RAW) |
| `TP2` | `TP_VREF_ADC` | `VREF_ADC` | ADC Reference | $+2.5600\ \text{V}$ | Buffer $U_{1\text{A}}$ scaled reference (gain 1.024) |
| `TP_VREF_DIV2` | `TP6` / `TP_VREF_DIV2` | `VREF_DIV2` | Buffered Half-Ref | $+1.2500\ \text{V}$ | Buffer $U_{8\text{B}}$ pseudo-ground reference |
| `TP1` | `TP7` / `TP_VBIAS` | `VBIAS` | Master Channel Bias | $+0.2500\ \text{V}$ | Symmetrical non-inverting integrator reference ($U_{1\text{B}}$) |
| `TP3` | `TP8` / `TP_VCOMP` | `VCOMP` | Compliance Booster | $+0.2500\ \text{V}$ | Active sink booster rail ($U_{8\text{A}}$ / $Q_1$, elevated $+0.350\ \text{V}$ if Path 1) |
| `TP101` | `TP9` / `TP_GATE_P` | `GATE_P` | Perovskite Control | $0.0\ \text{to}\ +3.3\ \text{V}$ | Gate drive of Perovskite sink MOSFET $Q_{100}$ |
| `TP102` | `TP_SOURCE_P` | `SOURCE_P` | Perovskite Source | $0.0\ \text{to}\ +0.35\ \text{V}$ | Source degeneration node ($R_{112} = 30.0\ \Omega$) |
| `TP103` | `TP_SENSE_P_P` | `SENSE_P_P` | Perovskite Kelvin + | $0.0\ \text{to}\ +1.2\ \text{V}$ | Positive remote Kelvin sense line |
| `TP104` | `TP_SENSE_N_P` | `SENSE_N_P` | Perovskite Kelvin − | $0.000\ \text{V}$ | Negative remote Kelvin sense line |
| `TP105` | `TP11` / `TP_VMEAS_P` | `VMEAS_P` | Perovskite Sense | $0.0\ \text{to}\ +1.68\ \text{V}$ | Output of differential sense amplifier $U_{100\text{A}}$ |
| `TP106` | `TP13` / `TP_IMEAS_P` | `IMEAS_P` | Perovskite Current | $0.0\ \text{to}\ +2.11\ \text{V}$ | Output of current sense amplifier $U_{101}$ (`INA190`) |
| `TP107` | `TP15` / `TP_VSET_P` | `VSET_P` | Perovskite Command | $0.0\ \text{to}\ +1.68\ \text{V}$ | Commanded setpoint from DAC $U_2$ pin 2 (`VOUT0`) |
| `TP201` | `TP10` / `TP_GATE_T` | `GATE_T` | Tandem Control | $0.0\ \text{to}\ +3.3\ \text{V}$ | Gate drive of Tandem sink MOSFET $Q_{200}$ |
| `TP202` | `TP_SOURCE_T` | `SOURCE_T` | Tandem Source | $0.0\ \text{to}\ +0.35\ \text{V}$ | Source degeneration node ($R_{212} = 2.0\ \Omega$) |
| `TP203` | `TP_SENSE_P_T` | `SENSE_P_T` | Tandem Kelvin + | $0.0\ \text{to}\ +5.2\ \text{V}$ | Positive remote Kelvin sense line |
| `TP204` | `TP_SENSE_N_T` | `SENSE_N_T` | Tandem Kelvin − | $0.000\ \text{V}$ | Negative remote Kelvin sense line |
| `TP205` | `TP12` / `TP_VMEAS_T` | `VMEAS_T` | Tandem Sense | $0.0\ \text{to}\ +1.81\ \text{V}$ | Output of differential sense amplifier $U_{200\text{A}}$ |
| `TP206` | `TP14` / `TP_IMEAS_T` | `IMEAS_T` | Tandem Current | $0.0\ \text{to}\ +2.04\ \text{V}$ | Output of current sense amplifier $U_{201}$ (`INA190`) |
| `TP207` | `TP16` / `TP_VSET_T` | `VSET_T` | Tandem Command | $0.0\ \text{to}\ +1.81\ \text{V}$ | Commanded setpoint from DAC $U_2$ pin 1 (`VOUT1`) |
| `TP301` | `TP17` / `TP_CONVST` | `ADC_CONVST` | Digital Timing | $0.0\ \text{or}\ +3.3\ \text{V}$ | Hardware simultaneous ADC conversion trigger |

### 4.2 Bring-Up Isolation Jumpers
To protect fragile prototype circuits during early power-on phases, two hardware jumpers are provided:
- **`JP101` (Perovskite Gate Drive Isolation Link):** Located between servo integrator output ($U_{100\text{B}}$ pin 7) and gate resistor $R_{107}$. **Must be OPEN for Phases 1–4.**
- **`JP201` (Tandem Gate Drive Isolation Link):** Located between servo integrator output ($U_{200\text{B}}$ pin 7) and gate resistor $R_{207}$. **Must be OPEN for Phases 1–4.**
- **`R2` / `JP_BOOSTER` (Booster Force Link):** Series $0.30\ \Omega$ current sense/isolation link between $Q_1$ emitter and $V_{\text{COMP}}$ reservoir. Can be lifted to isolate the onboard booster and inject external $V_{\text{COMP}}$ if needed.

---

## 5. The Seven Bring-Up & Verification Phases (BENCH-01)

```mermaid
flowchart TD
    P1["Phase 1: Unpowered Inspection & Impedance Checks<br/>(Microscope inspection; DMM rail resistance to GND)"]
    P2["Phase 2: Current-Limited Power Rail Bring-Up<br/>(3.3 V @ 50 mA limit; PWR-01 quiescent power < 50 mW)"]
    P3["Phase 3: Reference & Booster Regulation Checks<br/>(VREF, VBIAS, VCOMP DC & DYN-03 25 mA pulse load release)"]
    P4["Phase 4: Digital Interface & ADC/DAC Calibration<br/>(SPI signal integrity; CAL-02 2-point ADC/DAC calibration)"]
    P5["Phase 5: Closed-Loop Regulation with Cell Emulator<br/>(JP101/201 closed; synthetic cell hold; DYN-02 step settling)"]
    P6["Phase 6: Single-Channel Sweep & Extrapolation<br/>(60-point fast curve; Proposal P1 endpoint; OLS Isc extrapolation)"]
    P7["Phase 7: Two-Channel Coupled Disturbance<br/>(VER-03 simultaneous sweep & hold; DYN-04 <= 1.0 mV residual)"]

    P1 -->|Pass| P2
    P2 -->|Pass| P3
    P3 -->|Pass| P4
    P4 -->|Pass| P5
    P5 -->|Pass| P6
    P6 -->|Pass| P7
    P7 --> Release["BENCH-01 Complete<br/>Hardware Certified for Gate B"]

    P1 -.->|Fail/Short| Abort["ABORT & REWORK"]
    P2 -.->|Fail/Overcurrent| Abort
    P3 -.->|Fail/Instability| Abort
    P4 -.->|Fail/Comm Error| Abort
    P5 -.->|Fail/Oscillation| Abort
    P6 -.->|Fail/Endpoint| Abort
    P7 -.->|Fail/Coupling| Abort
```

---

### Phase 1: Unpowered Inspection & Impedance Checks

#### 1.1 Objective
Verify physical assembly integrity under magnification and establish that no destructive short circuits or solder bridges exist on the primary voltage rails, reference networks, or remote Kelvin interfaces prior to applying electrical energy.

#### 1.2 Step-by-Step Procedure
1. **Optical Inspection:**
   - Inspect the entire PCB under an optical stereo inspection microscope ($10\times\ \text{to}\ 40\times$ zoom).
   - Verify alignment, pad wetting, and absence of solder bridges on fine-pitch packages:
     * $U_2$ (`AD5676RBRUZ` TSSOP-20, 0.65 mm pitch / alternate `DAC8562`).
     * $U_6, U_7$ (`ADS8866` VSSOP-10, $0.5\ \text{mm}$ pitch).
     * $U_{101}, U_{201}$ (`INA190` SC-70-6, $0.65\ \text{mm}$ pitch).
     * $Q_{100}, Q_{200}$ (`DMN2024UFDF` U-DFN2020-6). Inspect exposed drain tab soldering.
   - Verify Pin 1 orientation markings for all ICs against assembly drawings.
   - Verify thorough removal of flux residue around high-impedance nodes ($U_{100\text{B}}, U_{200\text{B}}$ pin 2/3) using ultrasonic isopropyl alcohol (IPA) bath followed by dry bake ($60\ ^\circ\text{C}$ for 1 hour).
2. **Bring-Up Jumper Verification:**
   - Verify that gate drive isolation links **`JP101` and `JP201` are physically OPEN (uninstalled)**.
   - Verify that return-switch manual enable lines are tied LOW ($0\ \text{V}$).
3. **Net-Tie Isolation Check:**
   - Connect 6.5-digit DMM in 4-wire resistance mode between `TP3` (`GND`) and `TP4` (`GND_SWEEP`).
   - Verify continuity through Net-Tie `NT1`: resistance must be strictly $< 20\ \text{m}\Omega$ ($0.020\ \Omega$).
4. **Power Rail Impedance Checks:**
   - With the board unpowered and disconnected from all test gear, measure 2-wire resistance from each test point to `TP3` (`GND`):
     * **`TP1` (`3V3_A` to `GND`):** Must be $> 10.0\ \text{k}\Omega$ (charging filter capacitors $C_1, C_2$). Any reading $< 100\ \Omega$ indicates a dead short; abort immediately.
     * **`TP2` (`3V3_D` to `GND`):** Must be $> 10.0\ \text{k}\Omega$.
     * **`TP7` (`VBIAS` to `GND`):** Nominal resistive divider network is $R_6$ ($2.40\ \text{k}\Omega$) in series with $R_7$ ($100\ \text{k}\Omega$) across $3\text{V}3$, yielding equivalent parallel resistance $R_{\text{eff}} = (2.40\ \text{k}\Omega \times 100\ \text{k}\Omega) / (102.4\ \text{k}\Omega) \approx 2.34\ \text{k}\Omega \pm 5\%$. Measured resistance to ground must be **$2.20\ \text{k}\Omega\ \text{to}\ 2.50\ \text{k}\Omega$**.
     * **`TP8` (`VCOMP` to `GND`):** With bleed resistor $R_{12} = 100\ \Omega$ populated, measured resistance must be **$98.0\ \Omega\ \text{to}\ 102.0\ \Omega$**. Any reading $< 10.0\ \Omega$ indicates a shorted pass transistor $Q_1$ or shorted ceramic reservoir capacitor ($C_3, C_7, C_8$).
     * **`TP5` (`VREF_2V5` to `GND`):** Must be $> 50.0\ \text{k}\Omega$.
5. **Kelvin Terminal Isolation:**
   - Measure resistance across remote terminal pairs:
     * `CELL_P_POS` to `CELL_P_NEG`: Must be $> 1.0\ \text{M}\Omega$.
     * `CELL_T_POS` to `CELL_T_NEG`: Must be $> 1.0\ \text{M}\Omega$.
     * Force line to Sense line isolation: Must be $> 10.0\ \text{M}\Omega$.

#### 1.3 Phase 1 Acceptance Criteria Table

| Check ID | Parameter / Inspection Point | Measured Node | Target Nominal | Minimum Limit | Maximum Limit | Units | Status |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `P1-01` | Visual Soldering & Pin 1 Alignment | All 132 Components | Clean / Centered | No Bridges | No Tombstones | — | NOT YET TESTED |
| `P1-02` | Net-Tie `NT1` Resistance | `GND_SWEEP` to `GND` | $5.0$ | $0.0$ | $20.0$ | $\text{m}\Omega$ | NOT YET TESTED |
| `P1-03` | Analog Rail DC Resistance | `3V3_A` to `GND` | $> 50\ \text{k}$ | $10.0$ | $\infty$ | $\text{k}\Omega$ | NOT YET TESTED |
| `P1-04` | Bias Divider DC Resistance | `VBIAS` to `GND` | $2.34$ | $2.20$ | $2.50$ | $\text{k}\Omega$ | NOT YET TESTED |
| `P1-05` | Booster Rail Bleed Resistance | `VCOMP` to `GND` | $100.0$ | $98.0$ | $102.0$ | $\Omega$ | NOT YET TESTED |
| `P1-06` | Reference Output Resistance | `VREF_2V5` to `GND` | $> 100\ \text{k}$ | $50.0$ | $\infty$ | $\text{k}\Omega$ | NOT YET TESTED |
| `P1-07` | Kelvin Sense Isolation | `CELL_P_POS` to `NEG` | $> 10\ \text{M}$ | $1.0$ | $\infty$ | $\text{M}\Omega$ | NOT YET TESTED |
| `P1-08` | Gate Isolation Link Status | `JP101`, `JP201` | OPEN | OPEN | OPEN | — | NOT YET TESTED |

---

### Phase 2: Current-Limited Power Rail Bring-Up

#### 2.1 Objective
Energize the board safely using a precision current-limited laboratory DC power supply, verify quiescent current draw against the **PWR-01** specification limit ($< 50.0\ \text{mW}$), and confirm absence of localized thermal hotspots.

#### 2.2 Step-by-Step Procedure
1. **Power Supply Pre-Configuration:**
   - Configure bench DC power supply: Set Voltage to **$3.300\ \text{V}$**. Set Hardware Current Limit to strictly **$50.0\ \text{mA}$**.
   - Set Over-Voltage Protection (OVP) to $3.600\ \text{V}$. Set Over-Current Protection (OCP) delay to $50\ \text{ms}$.
   - Connect power leads to `J1` (`3V3_IN` pin 1, `GND` pin 2). Connect 6.5-digit DMM in series on the high side to measure true quiescent current $I_{\text{quiescent}}$.
2. **Initial Energization:**
   - Enable DC power supply output.
   - Continuously monitor supply ammeter: Inrush transient must settle to steady state within $< 5.0\ \text{ms}$.
   - If current exceeds $35.0\ \text{mA}$ or power supply enters constant-current (CC) limiting mode, **IMMEDIATELY ABORT**.
3. **Quiescent Power Measurement (PWR-01):**
   - Allow circuit to stabilize for $60\ \text{seconds}$.
   - Record steady-state supply voltage $V_{\text{supply}}$ at `TP1` (`3V3_A`) and supply current $I_{\text{quiescent}}$.
   - Compute total board quiescent power consumption:
     $$P_{\text{quiescent}} = V_{\text{supply}} \times I_{\text{quiescent}}$$
   - **Acceptance Threshold (PWR-01):** $P_{\text{quiescent}}$ must be strictly **$< 50.0\ \text{mW}$**. Nominal expectation is **$8.80\ \text{mW}\ \text{to}\ 14.50\ \text{mW}$** ($I_{\text{quiescent}} \approx 2.67\ \text{mA}\ \text{to}\ 4.39\ \text{mA}$), providing $> 70\%$ safety margin.
4. **Thermal Baseline Scan:**
   - Scan top and bottom PCB surfaces with FLIR thermal imaging camera.
   - Verify that no component exceeds $+35.0\ ^\circ\text{C}$ at $+25.0\ ^\circ\text{C}$ ambient.
   - Specifically verify that booster pass transistor $Q_1$ and bleed resistor $R_{12}$ show only minor quiescent dissipation ($P_{\text{bleed}} = (0.250\ \text{V})^2 / 100\ \Omega = 0.625\ \text{mW} \implies \Delta T < 1.0\ ^\circ\text{C}$).

#### 2.3 Phase 2 Acceptance Criteria Table

| Check ID | Parameter / Measurement | Test Condition | Target Nominal | Acceptance Limit | Safety Margin | Units | Status |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `P2-01` | Supply Voltage at Rail (`3V3_A`) | Supply set 3.30 V | $3.300$ | $3.135\ \text{to}\ 3.465$ | $\pm 0.165$ | $\text{V}$ | NOT YET TESTED |
| `P2-02` | Quiescent Current Draw | 3.30 V supply, hold idle | $3.50$ | $\le 15.15$ | $+11.65$ | $\text{mA}$ | NOT YET TESTED |
| `P2-03` | Total Quiescent Power (PWR-01) | Continuous hold | $11.55$ | $< 50.00$ | $+38.45$ ($76.9\%$) | $\text{mW}$ | NOT YET TESTED |
| `P2-04` | Max Component Surface Temp | 5 min powered, 25°C amb | $26.5$ | $\le 35.0$ | $+8.5$ | $^\circ\text{C}$ | NOT YET TESTED |

---

### Phase 3: Reference & Booster Regulation Checks

#### 3.1 Objective
Verify absolute precision of onboard bandgap references ($V_{\text{REF\_2V5}}, V_{\text{BIAS}}$), confirm steady-state regulation of the compliance booster rail ($V_{\text{COMP}}$), and validate booster dynamic stability and transient load release under a pulsed $25.0\ \text{mA}$ current step (**DYN-01**, **DYN-03**).

#### 3.2 Step-by-Step Procedure
1. **DC Reference Voltage Verification:**
   - Connect 6.5-digit DMM in 4-wire DCV mode (input impedance $> 10\ \text{G}\Omega$):
     * Measure `TP5` (`VREF_2V5`): Target $2.5000\ \text{V}$. Acceptance: **$2.4985\ \text{V}\ \text{to}\ 2.5015\ \text{V}$** ($\pm 1.5\ \text{mV}$).
     * Measure `TP6` (`VREF_DIV2`): Target $1.2500\ \text{V}$. Acceptance: **$1.2485\ \text{V}\ \text{to}\ 1.2515\ \text{V}$** ($\pm 1.5\ \text{mV}$).
     * Measure `TP7` (`VBIAS`): Target $0.2500\ \text{V}$. Acceptance: **$0.2490\ \text{V}\ \text{to}\ 0.2510\ \text{V}$** ($\pm 1.0\ \text{mV}$).
     * Measure `TP8` (`VCOMP`): Target $0.2500\ \text{V}$ (or $+0.3500\ \text{V}$ if Path 1 is implemented). Acceptance: **$0.2485\ \text{V}\ \text{to}\ 0.2515\ \text{V}$** ($\pm 1.5\ \text{mV}$).
2. **Booster Dynamic Load Transient Test (DYN-03 / DYN-01):**
   - Connect high-speed programmable load or Keithley 2450 SMU in pulsed current sink mode to `TP8` (`VCOMP`) referenced to `TP4` (`GND_SWEEP`).
   - Configure current pulse:
     * Base Current: $0.0\ \text{mA}$.
     * Step Current: **$25.0\ \text{mA}$** (full multi-channel load condition: Perovskite $3\ \text{mA}$ + Tandem $17\ \text{mA}$ + margin).
     * Pulse Width: $5.0\ \text{ms}$. Pulse Period: $20.0\ \text{ms}$.
     * Slew Rate: $\ge 25.0\ \text{mA}/\mu\text{s}$ (rise/fall time $\le 1.0\ \mu\text{s}$).
   - Connect 4-channel oscilloscope:
     * Channel 1: Active low-capacitance probe ($< 1.0\ \text{pF}$) on `TP8` (`VCOMP`), AC-coupled, $10\ \text{mV}/\text{div}$, $500\ \mu\text{s}/\text{div}$.
     * Channel 2: Current monitor output from SMU or current clamp probe ($10\ \text{mA}/\text{div}$).
     * Channel 3: Op-amp summing junction `FB_SUM` ($U_{8\text{A}}$ pin 2).
   - Trigger on load application rising edge.
   - **Measure Peak Load Droop:** Record maximum negative voltage dip on $V_{\text{COMP}}$.
     * Acceptance Limit (DYN-03): Peak droop $\le 20.0\ \text{mV}$. Nominal candidate performance is **$-6.56\ \text{mV}$** ($+13.44\ \text{mV}$ safety margin).
   - Trigger on load release falling edge ($25\ \text{mA} \to 0\ \text{mA}$).
   - **Measure 1.0 ms Load Release Residual Error:** Record voltage deviation $\Delta V_{\text{COMP}}$ exactly $1.0\ \text{ms}$ after load release.
     * Acceptance Limit (DYN-03): Residual error **$|\Delta V_{\text{res}}| \le 1.00\ \text{mV}$**. Nominal candidate performance with $R_{\text{BLEED}} = 100\ \Omega$ is **$+0.076\ \text{mV}$** ($+0.924\ \text{mV}$ safety margin; settling time $\le 0.44\ \text{ms}$).
   - **Verify Loop Stability (DYN-01):** Observe transient waveform for absence of underdamped ringing. Ensure ringing decays completely within $< 3$ cycles ($\text{PM} \ge 60^\circ$).

#### 3.3 Phase 3 Acceptance Criteria Table

| Check ID | Parameter / Measurement | Test Condition | Target Nominal | Acceptance Limit | Demonstrated Safety Margin | Status |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| `P3-01` | Precision Bandgap $V_{\text{REF\_2V5}}$ | Unloaded, 25°C | $2.5000\ \text{V}$ | $2.5000 \pm 0.0015\ \text{V}$ | $\pm 1.0\ \text{mV}$ | NOT YET TESTED |
| `P3-02` | Half-Reference $V_{\text{REF\_DIV2}}$ | Buffer $U_{8\text{B}}$ out | $1.2500\ \text{V}$ | $1.2500 \pm 0.0015\ \text{V}$ | $\pm 1.0\ \text{mV}$ | NOT YET TESTED |
| `P3-03` | Master Bias Voltage $V_{\text{BIAS}}$ | Unloaded, 25°C | $0.2500\ \text{V}$ | $0.2500 \pm 0.0010\ \text{V}$ | $\pm 0.7\ \text{mV}$ | NOT YET TESTED |
| `P3-04` | Compliance Booster $V_{\text{COMP}}$ | Quiescent (0 mA load) | $0.2500\ \text{V}$ | $0.2500 \pm 0.0015\ \text{V}$ | $\pm 1.0\ \text{mV}$ | NOT YET TESTED |
| `P3-05` | Booster Load Droop (DYN-03) | $0 \to 25\ \text{mA}$ step | $-6.56\ \text{mV}$ | $\ge -20.00\ \text{mV}$ | $+13.44\ \text{mV}$ ($67.2\%$) | NOT YET TESTED |
| `P3-06` | Load Release Residual at 1 ms | $25 \to 0\ \text{mA}$ step | $+0.076\ \text{mV}$ | $\le +1.000\ \text{mV}$ | $+0.924\ \text{mV}$ ($92.4\%$) | NOT YET TESTED |
| `P3-07` | Booster Load Settling Time | Into $\pm 1.0\ \text{mV}$ band | $0.44\ \text{ms}$ | $\le 1.00\ \text{ms}$ | $+0.56\ \text{ms}$ ($56.0\%$) | NOT YET TESTED |

---

### Phase 4: Digital Interface & ADC/DAC Calibration

#### 4.1 Objective
Verify SPI bus signal integrity and timing margins (ACQ-04), calibrate AD5676R (board U2) / DAC8562 setpoint outputs, and perform formal 2-point gain and offset calibration on ADS8866 voltage and current readout channels in strict accordance with **CAL-02**, **CAL-03**, **ACC-01**, **ACC-02**, **ACC-03**, and **ACC-05**.

#### 4.2 Step-by-Step Procedure
1. **Digital Bus Signal Integrity (ACQ-04):**
   - Connect bench microcontroller host (Pico RP2040 / STM32) to host header `J2`.
   - Probe digital lines on oscilloscope: `SCLK` ($10\ \text{MHz}$), `DAC_SYNC_N`, `DAC_SDI`, `ADC_CONVST`, `ADC_SDO_V`, `ADC_SDO_I`, `MUX_A0-A2`, `MUX_EN`.
   - Verify digital thresholds: Low level $V_{\text{OL}} \le 0.40\ \text{V}$, High level $V_{\text{OH}} \ge 2.70\ \text{V}$.
   - Verify rise/fall times: $t_r, t_f \le 10.0\ \text{ns}$.
   - Verify simultaneous ADC sample trigger jitter on `ADC_CONVST`: aperture mismatch between voltage and current ADCs must be **$\le 1.0\ \mu\text{s}$** (ACQ-04).
2. **AD5676R / DAC8562 Setpoint Output Calibration (ACC-03):**
   - Enable internal 2.500 V precision reference on AD5676R (SPI command 0x70 0x00 0x00).
   - Connect 6.5-digit DMM to `TP107` / `TP15` (`VSET_P`, U2 pin 2) and `TP207` / `TP16` (`VSET_T`, U2 pin 1).
   - Command DAC output codes corresponding to $0\%$, $5\%$, $50\%$, $80\%$, and $100\%$ full scale:
     * Perovskite range ($0.0\ \text{to}\ 1.68\ \text{V}$): $0\ \text{V}$, $0.084\ \text{V}$, $0.840\ \text{V}$, $1.344\ \text{V}$, $1.680\ \text{V}$.
     * Tandem range ($0.0\ \text{to}\ 1.81\ \text{V}$): $0\ \text{V}$, $0.091\ \text{V}$, $0.905\ \text{V}$, $1.448\ \text{V}$, $1.810\ \text{V}$.
   - Measure actual voltage $V_{\text{meas}}$ at each code.
   - Compute 2-point calibration coefficients between $0\%$ and $80\%$ per CAL-02:
     $$G_{\text{DAC}} = \frac{V_{\text{meas}}(80\%) - V_{\text{meas}}(0\%)}{V_{\text{target}}(80\%) - V_{\text{target}}(0\%)}, \quad V_{\text{os,DAC}} = V_{\text{meas}}(0\%)$$
   - Store coefficients in non-volatile memory per CAL-03.
   - Verify command-to-setpoint accuracy across all test points against **ACC-03**:
     $$|V_{\text{meas}} - V_{\text{target}}| \le 0.2\% \times |V_{\text{target}}| + 5.0\ \text{mV}$$
3. **ADS8866 Voltage Readout Calibration (CAL-02 / ACC-01):**
   - Connect Keithley 2450 SMU in 4-wire sense mode across channel Kelvin terminals (`CELL_P_POS/NEG` or `CELL_T_POS/NEG`).
   - Force calibration voltages: $0.0\ \text{V}$, $5\%$, $50\%$, $80\%$, and $100\%$ of voltage full scale ($V_{\text{cell,max}} = 1.20\ \text{V}$ Perovskite; $5.20\ \text{V}$ Tandem).
   - For each voltage point, trigger and average 100 consecutive simultaneous ADC conversions:
     $$\bar{Y} = \frac{1}{100} \sum_{k=1}^{100} Y_k$$
   - Compute 2-point voltage calibration gain $G_V$ and offset $V_{\text{os}}$ using $0.0\ \text{V}$ and $80\%$ full-scale points:
     $$G_V = \frac{\bar{Y}_{80\%} - \bar{Y}_{0\%}}{V_{\text{SMU,80\%}} - V_{\text{SMU,0\%}}}, \quad V_{\text{os}} = \bar{Y}_{0\%} - G_V \times V_{\text{SMU,0\%}}$$
   - Apply calibration equation: $\hat{V}_{\text{cell}} = (\text{ADC\_Code} - V_{\text{os}}) / G_V$.
   - **Evaluate ACC-01 Acceptance Limit:**
     $$|\hat{V}_{\text{cell}} - V_{\text{SMU}}| \le 0.2\% \times |V_{\text{SMU}}| + 1.0\ \text{mV}$$
   - **Evaluate Repeated-Point Noise (ACC-05):**
     $$\sigma_V = \sqrt{\frac{1}{99} \sum_{k=1}^{100} (V_k - \bar{V})^2} \le 0.25\ \text{mV}$$
4. **ADS8866 Current Readout Calibration (CAL-02 / ACC-02):**
   - Configure Keithley 2450 SMU as a precision current source connected to the cell interface.
   - Force calibration currents: $0.0\ \text{mA}$, $5\%$, $50\%$, $80\%$, and $100\%$ of stated maximum current ($3.0\ \text{mA}$ Perovskite; $17.0\ \text{mA}$ Tandem).
   - Capture 100 conversions per step; compute 2-point current gain $G_I$ and offset $I_{\text{os}}$ using $0\ \text{mA}$ and $80\%$ current points.
   - Apply calibration equation: $\hat{I}_{\text{cell}} = (\text{ADC\_Code} - I_{\text{os}}) / G_I$.
   - **Evaluate ACC-02 Acceptance Limit:**
     $$|\hat{I}_{\text{cell}} - I_{\text{SMU}}| \le 0.25\% \times |I_{\text{SMU}}| + 0.2\% \times I_{\text{FS}}$$
     * Perovskite floor ($I_{\text{FS}} = 3.5\ \text{mA}$): $0.2\% \times 3.5\ \text{mA} = 7.0\ \mu\text{A}$.
     * Tandem floor ($I_{\text{FS}} = 20.0\ \text{mA}$): $0.2\% \times 20.0\ \text{mA} = 40.0\ \mu\text{A}$.
   - **Evaluate Current Noise (ACC-05):**
     $$\sigma_I \le 0.05\% \times I_{\text{FS}} \implies \sigma_I \le 1.75\ \mu\text{A}\ \text{(Perovskite)}, \quad \sigma_I \le 10.0\ \mu\text{A}\ \text{(Tandem)}$$

#### 4.3 Phase 4 Acceptance Criteria Table

| Check ID | Parameter / Measurement | Applied Input | Nominal Formula / Limit | Acceptance Limit | Status |
| :--- | :--- | :--- | :---: | :---: | :---: |
| `P4-01` | Sample Trigger Skew (ACQ-04) | `ADC_CONVST` clock | $\le 0.10\ \mu\text{s}$ | $\le 1.00\ \mu\text{s}$ | NOT YET TESTED |
| `P4-02` | DAC Setpoint Error (ACC-03) | 5 points across range | $0.2\% \times V_{\text{target}} + 5\ \text{mV}$ | Per ACC-03 limit | NOT YET TESTED |
| `P4-03` | Perov Voltage Error (ACC-01) | $0.0\ \text{V}\ \text{to}\ 1.20\ \text{V}$ | $0.2\% \times V_{\text{true}} + 1\ \text{mV}$ | $\le 3.40\ \text{mV}$ at $1.2\ \text{V}$ | NOT YET TESTED |
| `P4-04` | Tandem Voltage Error (ACC-01) | $0.0\ \text{V}\ \text{to}\ 5.20\ \text{V}$ | $0.2\% \times V_{\text{true}} + 1\ \text{mV}$ | $\le 11.40\ \text{mV}$ at $5.2\ \text{V}$ | NOT YET TESTED |
| `P4-05` | Voltage Readout Noise (ACC-05) | 100 samples at hold | $\sigma_V \le 0.10\ \text{mV}$ | $\le 0.25\ \text{mV}$ | NOT YET TESTED |
| `P4-06` | Perov Current Error (ACC-02) | $0.0\ \text{to}\ 3.0\ \text{mA}$ | $0.25\% \times I_{\text{true}} + 7\ \mu\text{A}$ | $\le 14.50\ \mu\text{A}$ at $3.0\ \text{mA}$ | NOT YET TESTED |
| `P4-07` | Tandem Current Error (ACC-02) | $0.0\ \text{to}\ 17.0\ \text{mA}$ | $0.25\% \times I_{\text{true}} + 40\ \mu\text{A}$ | $\le 82.50\ \mu\text{A}$ at $17.0\ \text{mA}$ | NOT YET TESTED |
| `P4-08` | Current Readout Noise (ACC-05) | 100 samples at hold | $\sigma_I \le 0.02\% \times I_{\text{FS}}$ | $\le 0.05\% \times I_{\text{FS}}$ | NOT YET TESTED |

---

### Phase 5: Closed-Loop Regulation with Cell Emulator

#### 5.1 Objective
Connect the synthetic PV cell emulator, close the physical gate control loops by installing **`JP101` and `JP201`**, verify stable powered hold regulation without limit-cycle oscillation (**REG-01**, **Proposal P2**), and validate step response settling within **$1.0\ \text{ms}$** (**DYN-02**, **DYN-03**).

#### 5.2 Synthetic Cell Emulator Fixture Setup
To isolate electronics stability from real-cell ionic drift and photochemical degradation, a high-fidelity synthetic cell emulator fixture is utilized:
1. **Perovskite Channel Emulator:**
   - Photocurrent Source: Bench current source or Keithley 2450 set to $I_{\text{ph}} = 3.00\ \text{mA}$.
   - Solar Diode: Low-leakage silicon diode array ($1\text{N}4148$) with series resistor $R_s = 0.50\ \Omega$.
   - Dynamic Shunt Resistance: Switched metal film resistors configuring $r_{\text{cell}} = 330\ \Omega$ (MPP point) and $r_{\text{cell}} = 50.0\ \text{k}\Omega$ (short-circuit diode cutoff point to stress Package F1 limit-cycle stability).
   - Coupon Capacitance (ENV-05): Decade capacitor box configuring $C_{\text{cell}} = 0\ \text{nF}$, $100\ \text{nF}$, and $1.0\ \mu\text{F}$.
   - Harness Impedance (ENV-04): Precision series resistors $R_{\text{harness}} = 0.0\ \Omega$, $0.60\ \Omega$, and $1.20\ \Omega$ round trip.
2. **Tandem Channel Emulator:**
   - Photocurrent Source: $I_{\text{ph}} = 17.00\ \text{mA}$.
   - Solar Diode Array: Series silicon diode string ($V_{\text{oc}} \approx 5.20\ \text{V}$) with $R_s = 0.50\ \Omega$.
   - Dynamic Shunt Resistance: $r_{\text{cell}} = 200\ \Omega$ (MPP) up to $100\ \text{k}\Omega$ (short circuit).
   - Coupon Capacitance & Harness: $C_{\text{cell}} = 0\ \text{to}\ 1.0\ \mu\text{F}$, $R_{\text{harness}} = 0.0\ \text{to}\ 1.20\ \Omega$.

#### 5.3 Step-by-Step Procedure
1. **Gate Isolation Jumper Installation:**
   - Power down the $3.3\ \text{V}$ supply.
   - Install jumper links on **`JP101`** and **`JP201`**.
   - Re-energize the board at $3.30\ \text{V}$ ($50\ \text{mA}$ limit). Confirm current remains quiescent.
2. **Active Hold Verification (REG-01 / Proposal P2):**
   - Connect the cell emulator to Channel P (`CELL_P_POS/NEG`).
   - Command DAC to hold at MPP: $V_{\text{cmd}} = 0.950\ \text{V}$.
   - Probe `TP11` (`VMEAS_P`), `TP9` (`GATE_P`), and remote cell terminal on oscilloscope.
   - **Limit-Cycle Oscillation Audit (Package F1 check):** Confirm clean DC terminal voltage. Peak-to-peak AC ripple must be **$< 2.0\ \text{mV}_{\text{p-p}}$**. Verify complete absence of the unmitigated $3.2\ \text{kHz}$ limit cycle across the entire dynamic resistance range ($100\ \Omega \le r_{\text{cell}} \le 50\ \text{k}\Omega$).
   - Repeat for Tandem channel at $V_{\text{cmd}} = 4.471\ \text{V}$ with $I_{\text{ph}} = 17.0\ \text{mA}$.
   - Sweep hold targets from $50\%\ V_{\text{oc}}$ up to maximum attainable voltage ($0.60\ \text{to}\ 1.15\ \text{V}$ Perovskite; $2.60\ \text{to}\ 5.00\ \text{V}$ Tandem). Confirm stable regulation.
3. **Step Response Settling Verification (DYN-02 / DYN-03):**
   - Apply programmed setpoint steps via bench controller:
     * Small adjacent sweep step: $\Delta V_{\text{step}} = 5.0\ \text{mV}$ (Perovskite) and $20.0\ \text{mV}$ (Tandem).
     * Large positioning step: $\Delta V_{\text{step}} = 100.0\ \text{mV}$.
   - Capture terminal voltage waveform on oscilloscope triggered on DAC update ($t = 0$).
   - **Evaluate Settled Band Entry (DYN-02):**
     * The electronics must enter and remain within the settled error band within **$1.00\ \text{ms}$** of the DAC update.
     * Terminal Voltage Band: Target $V_{\text{target}} \pm 0.50\ \text{mV}$.
     * Current Readout Band: Target $I_{\text{target}} \pm 0.05\% \times I_{\text{FS}}$ ($\pm 1.75\ \mu\text{A}$ Perovskite; $\pm 10.0\ \mu\text{A}$ Tandem).
   - **Evaluate Transient Limits (DYN-03):**
     * Peak overshoot/undershoot excursion must not expand outside the target interval by more than **$20.0\ \text{mV}$**.
     * Reverse-voltage floor: Terminal voltage must remain strictly **$\ge -20.0\ \text{mV}$** throughout all step transitions.

#### 5.4 Phase 5 Acceptance Criteria Table

| Check ID | Parameter / Measurement | Operating Condition | Target Nominal | Acceptance Limit | Status |
| :--- | :--- | :--- | :---: | :---: | :---: |
| `P5-01` | Active Hold Terminal Error (REG-01) | $V_{\text{hold}} = 0.950\ \text{V}$ (Perov) | $< 1.0\ \text{mV}$ | $\le 6.90\ \text{mV}$ (ACC-03) | NOT YET TESTED |
| `P5-02` | Hold Terminal Voltage Ripple | $r_{\text{cell}} = 50\ \text{k}\Omega$ (Limit-cycle test) | $< 1.0\ \text{mV}_{\text{p-p}}$ | $\le 2.00\ \text{mV}_{\text{p-p}}$ | NOT YET TESTED |
| `P5-03` | Tandem Hold Terminal Error | $V_{\text{hold}} = 4.471\ \text{V}$ (Tandem) | $< 2.0\ \text{mV}$ | $\le 13.94\ \text{mV}$ (ACC-03) | NOT YET TESTED |
| `P5-04` | Step Settling Time (DYN-02) | $5\ \text{mV}$ adjacent step, $C=100\ \text{nF}$ | $0.62\ \text{ms}$ | $\le 1.00\ \text{ms}$ | NOT YET TESTED |
| `P5-05` | High-Cap Step Settling (ENV-05) | $5\ \text{mV}$ step, $C=1.0\ \mu\text{F}$ | $0.85\ \text{ms}$ | $\le 1.00\ \text{ms}$ | NOT YET TESTED |
| `P5-06` | Transient Peak Deviation (DYN-03) | $100\ \text{mV}$ setpoint step | $< 5.0\ \text{mV}$ | $\le 20.00\ \text{mV}$ | NOT YET TESTED |
| `P5-07` | Reverse Voltage Floor (DYN-03) | Dynamic step down to 0 V | $> 0.0\ \text{mV}$ | $\ge -20.00\ \text{mV}$ | NOT YET TESTED |

---

### Phase 6: Single-Channel Sweep & Extrapolation

#### 6.1 Objective
Execute a complete 60-point standard fast IV curve descent sweep within **$\le 100\ \text{ms}$** (**ACQ-01**, **ACQ-02**), verify final sweep endpoint compliance at $0.0\ \text{V}$ command (**Proposal P1**, **ACC-04**), and extract short-circuit current $I_{\text{sc}}$ via short linear Ordinary Least Squares (OLS) regression in compliance with **Package A6** and **ACQ-06**.

#### 6.2 Step-by-Step Procedure
1. **Automated Sweep Execution (ACQ-01 / ACQ-02):**
   - Connect bench controller running Track J acquisition firmware.
   - Configure 60-point descent schedule:
     * Starting Point: Attainable upper voltage ($1.152\ \text{V}$ Perovskite; $4.992\ \text{V}$ Tandem).
     * Ending Point: Commanded $0.000\ \text{V}$ (final step 60).
     * Step Interval: $\Delta t = 1.6667\ \text{ms}$ ($100\ \text{ms} / 60\ \text{points}$).
     * Soft-Ramp Protocol (Package F4 / ACQ-05): Prior to toggling return switch `SWEEP_EN` from Hold ($V_{\text{COMP}}$) to Sweep ($0\ \text{V}$), soft-ramp command setpoint towards $V_{\text{oc}}$ over $500\ \mu\text{s}$ to suppress gate collapse.
   - Initiate sweep command.
   - For each of the 60 steps, execute the ACQ-02 4-sample acquisition schedule: trigger simultaneous voltage and current conversions at **$1.20\ \text{ms}, 1.30\ \text{ms}, 1.40\ \text{ms}, \text{and}\ 1.50\ \text{ms}$** after DAC update. Compute arithmetic average.
2. **Proposal P1 Endpoint Verification (ACC-04):**
   - At step 60 (command $V_{\text{cmd}} = 0.000\ \text{V}$), measure true Kelvin terminal voltage $V_{\text{term}}$ with 6.5-digit DMM:
     * **Perovskite Channel:** Measured terminal voltage must satisfy:
       $$0.0\ \text{mV} \le V_{\text{term}} \le +3.00\ \text{mV} \quad (\text{at stated } I_{\max} = 3.0\ \text{mA})$$
     * **Tandem Channel:** Evaluated against adopted architectural path:
       - *Under Path 2 (Proposal P1 Ceiling Relaxation):* Terminal voltage must satisfy:
         $$0.0\ \text{mV} \le V_{\text{term}} \le +40.00\ \text{mV} \quad (\text{at stated } I_{\max} = 17.0\ \text{mA})$$
       - *Under Path 1 (Elevated $0.350\ \text{V}$ Booster):* Terminal voltage must satisfy:
         $$0.0\ \text{mV} \le V_{\text{term}} \le +3.00\ \text{mV}$$
   - Confirm that terminal voltage does not invert below the absolute reverse floor: $V_{\text{term}} \ge -20.0\ \text{mV}$.
3. **Short Linear OLS $I_{\text{sc}}$ Extrapolation (Package A6 / ACQ-06):**
   - Extract all sampled curve points falling below the near-zero voltage ceiling ($V_{\text{cell}} \le 200.0\ \text{mV}$, typically $5\ \text{to}\ 10\ \text{points}$).
   - Perform Ordinary Least Squares (OLS) linear fit: $I(V) = I_{\text{sc}} - G_{\text{sh}} V$:
     $$\bar{V} = \frac{1}{N} \sum_{i=1}^N V_i, \quad \bar{I} = \frac{1}{N} \sum_{i=1}^N I_i$$
     $$G_{\text{sh}} = -\frac{\sum_{i=1}^N (V_i - \bar{V})(I_i - \bar{I})}{\sum_{i=1}^N (V_i - \bar{V})^2}, \quad I_{\text{sc,extrap}} = \bar{I} + G_{\text{sh}} \bar{V}$$
   - Calculate Root Mean Square Error (RMSE) of the fit and Standard Error of the Intercept:
     $$s_{I/V} = \sqrt{\frac{1}{N-2} \sum_{i=1}^N \left( I_i - (\hat{I}_{\text{sc}} - \hat{G}_{\text{sh}} V_i) \right)^2}, \quad \text{SE}(I_{\text{sc}}) = s_{I/V} \sqrt{\frac{1}{N} + \frac{\bar{V}^2}{\sum (V_i - \bar{V})^2}}$$
   - **Ground-Truth Comparison:** Compare extrapolated $I_{\text{sc,extrap}}$ against direct independent 4-wire $I_{\text{sc}}$ measured by the Keithley 2450 SMU at true zero volts ($V_{\text{force}} = 0.000\ \text{V}$).
   - Acceptance: Extrapolation error $|I_{\text{sc,extrap}} - I_{\text{sc,true}}|$ must be **$< 0.10\%$** ($< 3.0\ \mu\text{A}$ Perovskite; $< 17.0\ \mu\text{A}$ Tandem).

#### 6.3 Phase 6 Acceptance Criteria Table

| Check ID | Parameter / Measurement | Applied Curve | Target Nominal | Acceptance Limit | Status |
| :--- | :--- | :--- | :---: | :---: | :---: |
| `P6-01` | Total Fast Sweep Time (ACQ-01) | 60 points descent | $100.0\ \text{ms}$ | $\le 100.00\ \text{ms}$ | NOT YET TESTED |
| `P6-02` | Adjacent Step Settle Rate (DYN-02) | 60 points across curve | $100\%$ ($60/60$) | $\ge 95.0\%$ settled | NOT YET TESTED |
| `P6-03` | Perov Zero Endpoint (Proposal P1) | Command $0.0\ \text{V}$ @ 3 mA | $+1.42\ \text{mV}$ | $0.00\ \text{to}\ +3.00\ \text{mV}$ | NOT YET TESTED |
| `P6-04` | Tandem Zero Endpoint (Proposal P1) | Command $0.0\ \text{V}$ @ 17 mA | $+38.33\ \text{mV}$ | $0.00\ \text{to}\ +40.00\ \text{mV}$* | NOT YET TESTED |
| `P6-05` | Reverse Voltage Floor (DYN-03) | Endpoint transition | $> 0.0\ \text{mV}$ | $\ge -20.00\ \text{mV}$ | NOT YET TESTED |
| `P6-06` | Perov $I_{\text{sc}}$ Extrapolation Error | Linear OLS $\le 200\ \text{mV}$ | $< 0.5\ \mu\text{A}$ | $\le 3.00\ \mu\text{A}$ ($0.1\%$) | NOT YET TESTED |
| `P6-07` | Tandem $I_{\text{sc}}$ Extrapolation Error | Linear OLS $\le 200\ \text{mV}$ | $< 5.0\ \mu\text{A}$ | $\le 17.00\ \mu\text{A}$ ($0.1\%$) | NOT YET TESTED |
| `P6-08` | Return-Switch Soft-Ramp Spike | Switch Sweep $\to$ Hold | $< 10.0\ \text{mV}$ | $\le 20.00\ \text{mV}$ (DYN-03) | NOT YET TESTED |

*\*Note: Tandem endpoint limit evaluated against Proposal P1 Path 2 ceiling relaxation ($40.0\ \text{mV}$). If Path 1 elevated booster is fitted, limit is $3.00\ \text{mV}$.*

---

### Phase 7: Two-Channel Coupled Disturbance Verification

#### 7.1 Objective
Execute simultaneous two-channel operation in accordance with **VER-03**, evaluating cross-channel electrical disturbance on a victim channel holding at MPP while an aggressor channel executes dynamic sweeps, verifying compliance with **DYN-04** ($|\Delta V_{\text{res}}| \le 1.0\ \text{mV}$ at $t \ge 1.0\ \text{ms}$).

#### 7.2 Step-by-Step Procedure
1. **Case A: Tandem Aggressor Sweeping, Perovskite Victim Holding:**
   - Channel Setup:
     * **Perovskite (Victim Channel):** Connected to Perovskite emulator, placed in active closed-loop hold at MPP ($V_{\text{hold}} = 0.950\ \text{V}$, sinking $I_{\text{cell}} \approx 2.50\ \text{mA}$).
     * **Tandem (Aggressor Channel):** Connected to Tandem emulator ($I_{\text{ph}} = 17.0\ \text{mA}$), programmed to execute repeated 60-point fast sweeps ($0\ \text{to}\ 17\ \text{mA}$ dynamic load steps through shared $V_{\text{COMP}}$ booster rail).
   - Instrumentation:
     * Connect oscilloscope with active low-capacitance probe to Perovskite Kelvin terminal (`CELL_P_POS/NEG`).
     * Trigger oscilloscope on Tandem return-switch actuation and DAC step updates.
   - **Evaluate Perovskite Victim Terminal Disturbance (DYN-04):**
     * Measure Peak Voltage Disturbance: Peak excursion must be **$\le 5.00\ \text{mV}$**.
     * Measure 1.0 ms Residual Disturbance: Voltage deviation from pre-step baseline at $t \ge 1.00\ \text{ms}$ after any aggressor step must be strictly:
       $$|\Delta V_{\text{res}}| \le 1.00\ \text{mV}$$
       Nominal demonstrated simulation performance is **$+0.006\ \text{mV}$** on step and **$-0.179\ \text{mV}$** on release ($> 80\%$ safety margin).
     * Verify that all accepted Perovskite ADC conversion samples satisfy **ACC-01** and **ACC-02**.
2. **Case B: Perovskite Aggressor Sweeping, Tandem Victim Holding:**
   - Channel Setup:
     * **Tandem (Victim Channel):** Placed in active closed-loop hold at MPP ($V_{\text{hold}} = 4.471\ \text{V}$, sinking $I_{\text{cell}} \approx 15.0\ \text{mA}$).
     * **Perovskite (Aggressor Channel):** Step load current $0.0\ \text{mA} \leftrightarrow 3.0\ \text{mA}$ through return switch.
   - **Evaluate Tandem Victim Terminal Disturbance (DYN-04):**
     * Measure Peak Voltage Disturbance: Peak excursion must be **$\le 5.00\ \text{mV}$**.
     * Measure 1.0 ms Residual Disturbance: Evaluated against converged Package F3 limits:
       $$|\Delta V_{\text{res}}| \le \max\left(1.00\ \text{mV}, 0.05\% \times V_{\text{term}}\right)$$
       *(At $V_{\text{term}} = 4.471\ \text{V}$, $0.05\% \implies 2.235\ \text{mV}$. Demonstrated residual is $1.353\ \text{to}\ 1.411\ \text{mV}$, passing with $+0.824\ \text{mV}$ margin).*
3. **Booster Dynamic Stiffness Audit:**
   - Concurrently probe $V_{\text{COMP}}$ during Case A and Case B transitions.
   - Verify that booster rail transient droop remains $\le 20.0\ \text{mV}$ and settles within $\le 0.50\ \text{ms}$.

#### 7.3 Phase 7 Acceptance Criteria Table

| Check ID | Parameter / Disturbance Metric | Aggressor / Victim Pair | Target Nominal | Acceptance Limit | Status |
| :--- | :--- | :--- | :---: | :---: | :---: |
| `P7-01` | Case A Perov Peak Disturbance | Tandem 17 mA / Perov Hold | $< 1.0\ \text{mV}$ | $\le 5.00\ \text{mV}$ (DYN-04) | NOT YET TESTED |
| `P7-02` | Case A Perov 1 ms Residual Error | Tandem 17 mA / Perov Hold | $-0.179\ \text{mV}$ | $|\Delta V| \le 1.000\ \text{mV}$ | NOT YET TESTED |
| `P7-03` | Case A Perov Readout Integrity | Tandem Sweeping / Perov ADC | Nominal ACC-01 | Meets ACC-01 / ACC-02 | NOT YET TESTED |
| `P7-04` | Case B Tandem Peak Disturbance | Perov 3 mA / Tandem Hold | $< 2.5\ \text{mV}$ | $\le 5.00\ \text{mV}$ (DYN-04) | NOT YET TESTED |
| `P7-05` | Case B Tandem 1 ms Residual | Perov 3 mA / Tandem Hold | $+1.353\ \text{mV}$ | $\le 2.235\ \text{mV}$ (F3 spec) | NOT YET TESTED |
| `P7-06` | Shared Booster Droop During Sweep | Dual-channel active load | $-2.77\ \text{mV}$ | $\le 20.00\ \text{mV}$ (DYN-03) | NOT YET TESTED |

---

## 6. Hardware Correlation & Multi-Board Acceptance (BENCH-02, BENCH-03)

### 6.1 Multi-Board Characterization Rule (BENCH-02)
Per **BENCH-02**, a single passing board does not establish production yield or validate design models. The following protocol is mandatory before declaring simulation correlation:
1. **Three-Board Population Requirement:**
   - Execute the complete 7-phase procedure on a minimum of **three physically distinct assembled engineering boards** (`Board S/N 001`, `Board S/N 002`, `Board S/N 003`).
2. **Statistical Envelope Comparison:**
   - For all numerical parameters (quiescent power, reference accuracy, booster droop, return-switch spike, settling time, sweep endpoint), compute the three-board sample mean ($\mu$) and sample standard deviation ($s$).
   - Confirm that the measured hardware distribution $[\mu - 3s, \mu + 3s]$ lies completely within the predeclared 556-corner SPICE simulation uncertainty envelope.
3. **Discrepancy Reconciliation Workflow:**
   - If any measured parameter deviates from predicted nominal simulation by $> 20\%$ of available margin, the discrepancy is formally classified as an **Unexplained Correlation Discrepancy**.
   - The root-cause team must update the SPICE parasitics, amplifier macromodels, or passive tolerance budgets and re-execute affected regression suites.

### 6.2 Actual Photovoltaic Coupon Protocol (BENCH-03)
Following synthetic emulator qualification, testing transitions to real research coupons:
1. **Harness Characterization:** Measure true 4-wire DC resistance and loop inductance of coupon test leads.
2. **Standardized Illumination & Temperature:** Use Class AAA continuous solar simulator ($1000\ \text{W/m}^2$, AM1.5G spectrum) with temperature-controlled vacuum chuck held at $25.0\ ^\circ\text{C} \pm 0.5\ ^\circ\text{C}$.
3. **Hysteresis & Directional Dependency (ACQ-07):**
   - Execute fast 60-point curves in both forward (short-circuit to open-circuit) and reverse (open-circuit to short-circuit) directions.
   - Record preconditioning hold history ($\ge 2.0\ \text{s}$ at MPP hold).
   - Compare PvTracer fast curves against Keithley 2450 SMU quasi-steady-state curves on the identical coupon. Disclose dynamic ionic hysteresis differences separately from instrument error.

---

## 7. Laboratory Data Sheet & Acceptance Sign-Off Sheet

### 7.1 Unit Identification & Instrument Calibration Record

```
================================================================================
PVTRACER REV A LABORATORY ACCEPTANCE DATA RECORD
================================================================================
Board Assembly Serial Number: _____________________  Assembly Date: ____________
PCB Lot Number:               _____________________  Solder Paste Lot: _________
Test Station ID / Location:   _____________________  Operator Name: ____________
Ambient Temperature (°C):     ______  (25.0 ± 2.0)   Relative Humidity (%): ____

CALIBRATED INSTRUMENT REGISTER:
1. 4-Quadrant SMU:        Model: _____________  S/N: __________  Cal Due: ______
2. 6.5-Digit DMM:         Model: _____________  S/N: __________  Cal Due: ______
3. Digital Oscilloscope:  Model: _____________  S/N: __________  Cal Due: ______
4. Active Probe (CH1):    Model: _____________  S/N: __________  Cal Due: ______
5. DC Power Supply:       Model: _____________  S/N: __________  Cal Due: ______
================================================================================
```

### 7.2 Bring-Up Phase Sign-Off Matrix

| Bring-Up Phase | Primary Standard / Limit | Measured Value / Margin | Engineer Initials | Date / Timestamp | Formal Verdict |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Phase 1: Unpowered Inspection** | $R_{\text{VCOMP}} = 100\ \Omega \pm 2\%$; NetTie $< 20\ \text{m}\Omega$ | | | | `NOT YET TESTED` |
| **Phase 2: Power Rail Bring-Up** | Quiescent Power $< 50.0\ \text{mW}$ | | | | `NOT YET TESTED` |
| **Phase 3: Reference & Booster** | $V_{\text{COMP}} = 250 \pm 1.5\ \text{mV}$; Droop $\le 20\ \text{mV}$ | | | | `NOT YET TESTED` |
| **Phase 4: ADC/DAC Calibration** | ACC-01/02 error within limits | | | | `NOT YET TESTED` |
| **Phase 5: Regulation & Settling**| Settling $\le 1.0\ \text{ms}$; Ripple $< 2\ \text{mV}_{\text{p-p}}$ | | | | `NOT YET TESTED` |
| **Phase 6: Sweep & Extrapolation**| Endpoint $\le 3\ \text{mV}$ (P) / $\le 40\ \text{mV}$ (T) | | | | `NOT YET TESTED` |
| **Phase 7: Coupled Disturbance**  | Victim 1 ms residual $\le 1.0\ \text{mV}$ | | | | `NOT YET TESTED` |

```
================================================================================
FINAL VERDICT: [  ] PASS    [  ] FAIL    [  ] INVALID    [X] NOT YET TESTED (Pre-Fab)
Lead Verification Engineer Signature: __________________________ Date: ________
Project Lead Formal Approval:          __________________________ Date: ________
================================================================================
```
