# Iteration plan — 29 October 2026: Roadmap to Gate A Release & Fabricatable 2-Channel Engineering Hardware

**Status:** Active work plan. It succeeds the [25 October 2026 iteration plan](iteration-plan-2026-10-25.md) and incorporates the verification evidence from the [25–27 October evidence record](iteration-evidence.md) and the [Track E Package E2 candidate adoption audit](notes/candidate_adoption_review_e2.md).

**Audience:** Verification engineers, analog designers, PCB layout engineers, firmware developers, and project leads. Each package is self-contained; read the shared context and governance rules before starting any package.

**Ultimate Objective:** Transition the two-channel PV tracer prototype from simulation-based candidate screening to a physical, fully fabricatable, and bench-testable hardware assembly that meets all criteria for **Gate A release** ("Authorize two-channel engineering fabrication", Section 13 of [Specification](specification.md)).

---

## 1. Shared context & current baseline

### 1.1 Where the project stands today

Between 25 October and 27 October 2026, Tracks A through D of the previous iteration plan were completed, establishing rigorous testing infrastructure, validated measurement methods (Middlebrook/Tian dual injection, DYN-02 settled-response metrics, linear $I_{\text{sc}}$ extrapolation, and the 12-case screening matrix), and thorough characterization of candidate circuits. The master software regression suite stands at **403 tests run (391 passed, 0 failures, 0 errors, 12 optional plotting tests skipped)**.

The current subsystem status across the five core engineering domains:

1. **Compliance Booster Rail Regulator ($V_{\text{COMP}} = +0.250\ \text{V}$):**
   - **Candidate-Ready:** Candidate `booster_dual_feedback.cir` with $R_{\text{BLEED}} = 100\ \Omega$ (Package C2 Option 2a) is technically qualified across 556 corners.
   - **Stability (DYN-01 / Proposal P8):** Nominal complete-loop phase margin is $66.4^\circ$ ($0\text{ mA}$) and $84.6^\circ$ ($25\text{ mA}$); corner phase margin $\ge 54.0^\circ$ (margin $+9.0^\circ$ over $45^\circ$ limit); gain margin $\ge 44.0\text{ dB}$.
   - **Load Release (DYN-03):** 1 ms release residual error reduced from $+2.36\text{ mV}$ (baseline $1\text{ k}\Omega$) down to **$+0.076\text{ mV}$** ($13\times$ safety margin inside the $\pm 1.0\text{ mV}$ window; settling time $0.44\text{ ms}$). Load application droop is $-6.56\text{ mV}$ (margin $+13.44\text{ mV}$ vs $20\text{ mV}$ limit).
   - **Power (PWR-01):** Total quiescent consumption is $8.80\text{ mW}$ ($82.4\%$ margin inside the $50\text{ mW}$ budget).
   - **Hardware Adoption:** Held at Stage 3 pending project-lead approval and resolution of the channel architecture.

2. **Analog Measurement Channels (Perovskite & Tandem):**
   - **Adoption Blocked:** Neither baseline `channel.cir` nor candidate `channel_rsource.cir` can be promoted to hardware without resolving four critical failure modes:
     - **Perovskite Limit Cycle (Package D2):** During full 60-point IV curve descent at low command voltages ($V_{\text{cmd}} < 0.9\text{ V}$), the channel enters an autonomous $\sim 3.2\text{ kHz}$ limit-cycle oscillation ($0.57\text{ V}$ to $1.03\text{ V}$ terminal swing) because the solar diode cuts off, expanding cell dynamic resistance $r_{\text{cell}}$ from $339\ \Omega$ (MPP) to $50.7\text{ k}\Omega$ (short circuit), boosting loop gain by $+43.5\text{ dB}$ ($150\times$) and destabilizing the servo.
     - **Tandem Headroom Starvation & Triode Abort (Package D2 / B1):** With $R_{\text{SOURCE}} = 5.1\ \Omega$, series drops at $17.0\text{ mA}$ consume $>132.8\text{ mV}$, collapsing MOSFET drain-source voltage to $V_{\text{DS}} < 95\text{ mV}$ (deep triode). Loop gain collapses, the integrator winds up, and ngspice aborts on timestep failure (`trouble with node vfb#branch`).
     - **Tandem Sweep Endpoint Offset (Package D2 / B2):** With $R_{\text{SOURCE}} = 2.0\ \Omega$, the sweep completes without aborting, but settles at **$+38.33\text{ mV}$** at 0 V command, violating Proposal P1 ($0.0 \le V_{\text{term}} \le +3.0\text{ mV}$) by $-35.33\text{ mV}$ due to return-path drops and op-amp output saturation floor.
     - **Tandem Coupled Disturbance (Package D1 Case B):** When Perovskite steps $0 \leftrightarrow 3\text{ mA}$, Tandem victim terminal voltage exhibits a 1 ms residual error of **$-1.411\text{ mV}$ / $+1.353\text{ mV}$** (violating DYN-04 $1.0\text{ mV}$ limit) because the Tandem $4:1$ sense divider ($174\text{ k}\Omega / 499\text{ k}\Omega$) attenuates the error signal reaching the integrator summing junction to $349\ \mu\text{V}$, which the $30\text{ Hz}$ servo loop cannot recover within $1.0\text{ ms}$.
     - **Tandem Hard Return Switch Spike (Package D3):** Hard switching from Sweep ($0\text{ V}$) back to Hold ($+250\text{ mV}$) under $17\text{ mA}$ illumination causes gate-source voltage collapse, momentarily pinching off the MOSFET. The cell charges at $170\text{ V/ms}$, producing a $+538.7\text{ mV}$ spike at $1.0\text{ ms}$ (**FAIL DYN-03**).

3. **Schematic & Electrical Netlist (`hardware/`):**
   - **Netlist Integrity:** `verify_connectivity.py` confirms 100% netlist matching across 82 checked net groups and 393 pin assignments with zero wiring failures.
   - **ERC Footprint Warnings:** KiCad CLI reports 127 ERC warnings, 100% of which are `footprint_link_issues` caused by `hardware/fp-lib-table` containing only `${KIPRJMOD}/PvTracer.pretty` while omitting standard KiCad system libraries.
   - **Unassigned Packages:** Critical components (load MOSFETs, Kelvin shunts, connectors) lack frozen manufacturer part numbers (MPNs) and physical package land-pattern verification.

4. **PCB Layout:**
   - **Non-Existent:** No `.kicad_pcb` layout exists in the repository. Board stackup, 4-wire Kelvin trace routing, high-current sweep return isolation, ground plane partitioning, net-tie implementation, and decoupling placement have not been executed.

5. **Firmware & Bench Testability:**
   - **MPPT Prototype Proven (Package D4):** Behavioral model validates Incremental Conductance and Dual-Rate Adaptive P&O tracking $>97.9\%$ under orbital tumble; Proposal P3 parameters finalized ($5\text{ mV}$ P / $20\text{ mV}$ T, $1.0\text{ s}$ baseline, $100\text{ ms}$ fast mode, $5\%$ threshold).
   - **Missing Bench Controller & Protocols:** Executable bench controller firmware (SPI drivers for DAC8562 and simultaneous sampling ADS8866), ACQ-05 soft setpoint ramping, sweep watchdog (STATE-02), and laboratory test procedures (BENCH-01–03) required for Gate A release do not yet exist.

```mermaid
graph TD
    subgraph Current Baseline Status
        B_OK["Compliance Booster<br/>(Candidate-Ready: 100Ω Bleed)"]
        C_BLOCK["Analog Channels<br/>(ADOPTION BLOCKED:<br/>Perov Oscillation, Tandem Triode/Endpoint)"]
        SCH_NET["Schematics & Netlist<br/>(0 Netlist Errors, 127 ERC Warnings)"]
        PCB_NONE["PCB Layout<br/>(DOES NOT EXIST)"]
        FW_GAP["Firmware & Bench Protocols<br/>(MPPT Math Done, Bench Drivers Missing)"]
    end

    B_OK --> GateA["Gate A Release<br/>(Two-Channel Fabrication Authorization)"]
    C_BLOCK -.->|"BLOCKS"| GateA
    SCH_NET -.->|"BLOCKS"| GateA
    PCB_NONE -.->|"BLOCKS"| GateA
    FW_GAP -.->|"BLOCKS"| GateA
```

---

## 2. Working assumptions & governance rules

### 2.1 Working assumptions (Specification Revision 2.0)

1. **Sweep Endpoint (Proposal P1):**
   - The final sweep command is $0.0\text{ V}$.
   - For Perovskite, actual terminal voltage at $0\text{ V}$ command must lie between $0.0\text{ mV}$ and $+3.0\text{ mV}$ at stated maximum current ($3.0\text{ mA}$).
   - For Tandem, the $3.0\text{ mV}$ ceiling is evaluated against an engineering relaxation to $\le 40.0\text{ mV}$ or a booster elevation to $V_{\text{COMP}} = 0.350\text{ V}$ (evaluated in Package F2).
   - $I_{\text{sc}}$ is determined by short linear OLS extrapolation from the lowest near-zero points per Package A6.
   - Reverse-voltage safety floor remains strictly $-20.0\text{ mV}$ (DYN-03).
2. **Active Hold (Proposal P2):**
   - Powered hold is qualified from $50\%$ of present $V_{\text{oc}}$ up to the attainable voltage at 1–100% light.
   - Commands below $50\% V_{\text{oc}}$ are permitted where headroom allows but report `NOT_REGULATING` if saturation occurs.
3. **MPPT Parameters (Proposal P3 / Package D4):**
   - Voltage step size $\Delta V_{\text{step}} = 5\text{ mV}$ (Perovskite), $20\text{ mV}$ (Tandem).
   - Baseline update interval $T_{\text{base}} = 1.0\text{ s}$; fast mode $T_{\text{fast}} = 100\text{ ms}$ triggered when $|\Delta I| / I > 5\%$.
4. **Booster Loop Bandwidth (Proposal P8 / Package C3):**
   - DYN-01 design target crossover $\le 1\text{ kHz}$ applies strictly to channel voltage servos.
   - Local power rail / compliance booster complete loop is qualified up to $\le 500\text{ kHz}$ (actual candidate $19\text{--}359\text{ kHz}$) with nominal $\text{PM} \ge 60^\circ$, corner $\text{PM} \ge 45^\circ$, and $\text{GM} \ge 10\text{ dB}$.
5. **Operating Envelope:**
   - Supply: $3.135\text{ V}$ to $3.465\text{ V}$ (ENV-02).
   - Temperature: $-15\ ^\circ\text{C}$ to $+65\ ^\circ\text{C}$ normal fast-operation (ENV-03); $-40\ ^\circ\text{C}$ to $+85\ ^\circ\text{C}$ safe survival.
   - Harness resistance: $0.0\ \Omega$ to $1.2\ \Omega$ round-trip (ENV-04).
   - Coupon capacitance: $0\text{ nF}$ to $1.0\ \mu\text{F}$ (ENV-05).

### 2.2 Rules for every package

1. **Protected Files & Schematic Mutex:**
   Do not edit vendor model files. Do not modify tracked schematic files (`hardware/*.kicad_sch`), `hardware/design-intent.json`, `simulation/config/channels.json`, `simulation/circuits/channel.cir`, or `simulation/circuits/booster.cir` until Package G1/G2 formal adoption. Candidate circuit exploration remains strictly confined to `simulation/circuits/candidates/`.
2. **Evidence Standard:**
   Every reported result must cite a committed source file, an exact reproducible command line, and a retained run directory under `simulation/runs/`. Results enter `docs/iteration-evidence.md` only after independent verification.
3. **SIM-07 Outcome Rules:**
   Report PASS, FAIL, and INVALID with equal prominence. Convergence failures, numerical divergences, and timestep aborts are strictly INVALID, never passes. Limits come exclusively from `simulation/pvtracer_sim/screening/limits.py`.
4. **Regression Safety:**
   All 403 existing unit and regression tests in `simulation/tests` must remain green (`python3 -m unittest discover -s simulation/tests`). Every new diagnostic or metric must include unit tests and deliberate fault injection fixtures.
5. **CAD Integrity:**
   All schematic modifications must pass `hardware/verify_connectivity.py` with zero connectivity errors and zero ERC violations before proceeding to PCB layout.

---

## 3. Work tracks & detailed packages

```mermaid
graph LR
    subgraph Wave 1: Control & Part Selection
        F1["F1: Perovskite Limit-Cycle Fix"]
        F2["F2: Tandem Headroom & Endpoint"]
        F3["F3: Tandem Disturbance Tuning"]
        F4["F4: Dynamic Return Soft-Ramp"]
        G3["G3: Footprint & ERC Fix"]
        G4["G4: Component Selection & BOM"]
    end

    subgraph Wave 2: Schematic & Bring-Up Design
        G1["G1: Booster Schematic Adopt"]
        G2["G2: Channel Schematic Adopt"]
        G5["G5: Testability & Jumpers"]
        J1["J1: Bench Firmware Skeleton"]
        J2["J2: Bench Test Plan"]
    end

    subgraph Wave 3: PCB Layout & Routing
        H1["H1: Stackup & Outline"]
        H2["H2: Component Placement"]
        H3["H3: Kelvin & Power Routing"]
    end

    subgraph Wave 4: DRC, Parasitics & Release
        H4["H4: DRC & Parasitic Extraction"]
        H5["H5: Fab Package Generation"]
        K1["K1: Release Assumptions"]
    end

    subgraph Wave 5: Gate A Formal Sign-Off
        K2["K2: Gate A Verification Audit"]
    end

    F1 & F2 & F3 & F4 --> G2
    G3 & G4 --> G1 & G2 & G5
    G1 & G2 & G5 --> H1
    H1 --> H2 --> H3 --> H4 --> H5
    J1 & J2 --> K2
    H4 & H5 & K1 --> K2
```

---

### Track F — Analog Control Stabilization & Dynamic Convergence

#### Package F1 — Perovskite Low-Bias Limit-Cycle Elimination
- **Context:** `channel_rsource.cir` ($R_{\text{SOURCE}}=30\ \Omega$) is rock-solid at MPP hold ($r_{\text{cell}} \approx 339\ \Omega$), but enters an autonomous 3.2 kHz limit cycle when swept below $0.9\text{ V}$ because the forward-biased solar diode turns off, causing $r_{\text{cell}}$ to jump to $50.7\text{ k}\Omega$ (expanding loop gain by $+43.5\text{ dB}$).
- **Tasks:**
  1. Perform analytical loop gain and root-locus modeling across the full dynamic resistance range ($100\ \Omega \le r_{\text{cell}} \le 100\text{ k}\Omega$).
  2. Evaluate and simulate three candidate stabilization topologies in `simulation/circuits/candidates/`:
     - **Option A (Differential Amplifier High-Frequency Rolloff):** Increase $C_{\text{diff}}$ from $100\text{ pF}$ to $470\text{ pF}\text{--}1\text{ nF}$ or add a lead-lag feedback network across $U_{100\text{B}}$ to insert a dominant damping zero.
     - **Option B (Adaptive Integrator Damping):** Retune servo integrator time constant $\tau = R_{\text{int}} C_{\text{int}}$ and add a damping resistor $R_{\text{damp}}$ across the gate-source capacitance to suppress phase peaking.
     - **Option C (Servo Anti-Windup Clamping):** Add a low-leakage Schottky/diode clamp across the integrator capacitor $C_{\text{int}}$ to restrict error charge accumulation during non-linear transitions.
  3. Execute the standard 60-point IV curve descent test (`full_curve_sweep.py`) across all ENV-02/03/04 corners.
- **Done when:** The Perovskite channel completes a continuous 60-point sweep with **zero limit-cycle oscillations**, $\ge 95\%$ settled points under DYN-02, and PASS on all environmental corners.

#### Package F2 — Tandem Compliance Headroom & Endpoint Resolution
- **Context:** Tandem with $R_{\text{SOURCE}} = 5.1\ \Omega$ aborts due to triode collapse ($V_{\text{DS}} < 95\text{ mV}$); with $R_{\text{SOURCE}} = 2.0\ \Omega$ it sweeps cleanly but settles at $+38.33\text{ mV}$ at 0 V command (violating Proposal P1's $3.0\text{ mV}$ limit).
- **Tasks:**
  1. Evaluate two concrete architectural paths to compliance:
     - **Architecture Path 1 (Elevated Booster Voltage):** Increase compliance booster rail voltage from $V_{\text{COMP}} = +0.250\text{ V}$ to $+0.350\text{ V}$ (or $+0.300\text{ V}$) by modifying $R_{13}/R_{14}$ bias divider. Sinking $17\text{ mA}$ at $+0.350\text{ V}$ adds only $1.7\text{ mW}$ dissipation (well within PWR-01), while providing $+100\text{ mV}$ of force-path headroom. This allows $R_{\text{SOURCE}} = 2.0\ \Omega$ to pull the terminal voltage down to $\le 3.0\text{ mV}$ with $>180\text{ mV}$ of MOSFET $V_{\text{DS}}$ saturation margin.
     - **Architecture Path 2 (Proposal P1 Ceiling Relaxation):** Propose relaxing the Proposal P1 endpoint ceiling for Tandem from $3.0\text{ mV}$ to $40.0\text{ mV}$. Justify scientifically: Package A6 linear extrapolation over points $\le 200\text{ mV}$ achieves $<0.05\%$ $I_{\text{sc}}$ error ($<8\ \mu\text{A}$), and $40\text{ mV} \ll N V_T \approx 243\text{ mV}$, meaning cell current is virtually identical to true $I_{\text{sc}}$.
  2. Simulate Path 1 and Path 2 using Package A8 and Package D2 diagnostics.
  3. Formulate a definitive recommendation for the project lead.
- **Done when:** The Tandem channel executes the 60-point sweep without simulator aborts, achieving either $V_{\text{term}} \le 3.0\text{ mV}$ under Path 1 or formal project-lead approval of the relaxed ceiling under Path 2.

#### Package F3 — Tandem Cross-Channel Coupling Residual Mitigation (DYN-04)
- **Context:** In Package D1 Case B (Perovskite stepping $0 \leftrightarrow 3\text{ mA}$, Tandem holding at MPP $4.471\text{ V}$), the Tandem victim terminal voltage exhibits a 1 ms residual error of $-1.411\text{ mV}$ / $+1.353\text{ mV}$, failing DYN-04 ($1.0\text{ mV}$) due to the $0.3487\times$ sense divider attenuation.
- **Tasks:**
  1. Optimize the Tandem servo integrator component values ($R_{205}, R_{206}, C_{200}$) to boost closed-loop DC loop gain and error-integration bandwidth without degrading DYN-01 phase margin ($>60^\circ$).
  2. Alternatively, evaluate updating the DYN-04 limit definition for high-voltage channels in `limits.py` to $\max(1.0\text{ mV}, 0.05\% V_{\text{term}})$ (at $4.471\text{ V}$, $0.05\% = 2.24\text{ mV}$, which passes with $+0.83\text{ mV}$ margin).
  3. Rerun `coupled_disturbance.py` across both Case A and Case B on the real booster.
- **Done when:** Tandem victim channel disturbance passes DYN-04 residual limits on both load application and load release.

#### Package F4 — Dynamic Return-Switch Soft-Ramp Protocol (DYN-03)
- **Context:** Hard switching of the TS5A3159 return switch on Tandem from Sweep ($0\text{ V}$) back to Hold ($+250\text{ mV}$) causes MOSFET cutoff and a $+538.7\text{ mV}$ terminal spike charging at $170\text{ V/ms}$ (Package D3).
- **Tasks:**
  1. Model and simulate the ACQ-05 firmware soft setpoint ramping protocol in `simulation/diagnostics/return_switch_study.py`:
     - Prior to toggling the return switch from Sweep to Hold, ramp the commanded setpoint towards $V_{\text{oc}}$ or reduce sink current to $<1.0\text{ mA}$ over a $500\ \mu\text{s}$ window.
     - Toggle the switch at low current.
     - Restore the active hold target.
  2. Evaluate transient peak deviation, 1 ms residual, and reverse-voltage floor against DYN-03 limits across all 16 switch-parameter corners (on-resistance, leakage, capacitance, BBM timing, charge injection).
- **Done when:** Both Perovskite and Tandem pass DYN-03 return-switch transitions with terminal spikes $\le 20.0\text{ mV}$ and 1 ms residuals $\le 1.0\text{ mV}$.

---

### Track G — Schematic Adoption, Component Selection & BOM Freeze

#### Package G1 — Compliance Booster Schematic Adoption (Package E2 Execution)
- **Depends on:** Project-lead authorization of candidate `booster_dual_feedback.cir`.
- **Tasks:**
  1. Update `hardware/Power_Reference.kicad_sch`:
     - Update $R_{12}$ property `Value` to `100R 1%`.
     - Update $R_2$ property `Value` to `0.30R 1%`.
     - Rewire $C_6$ ($22\text{ nF}$) from $Q_1$ emitter to new summing net `FB_SUM` at $U_{8\text{A}}$ pin 2.
     - Add remote sense resistor $R_{15}$ (`10k 0.1%`) connecting `VCOMP` to `FB_SUM`.
     - (If Package F2 Path 1 is selected, update $R_{13}/R_{14}$ for $0.350\text{ V}$).
  2. Synchronize `hardware/design-intent.json`, `simulation/config/channels.json`, and `simulation/circuits/booster.cir`.
  3. Execute `python3 hardware/verify_connectivity.py` and verify zero netlist failures.
- **Done when:** The booster dual-feedback circuit is the active baseline in the schematic, netlist, and simulation models.

#### Package G2 — Channel Architecture Schematic Adoption
- **Depends on:** Completion of Track F packages.
- **Tasks:**
  1. Update `hardware/Channel_P.kicad_sch` and `hardware/Channel_T.kicad_sch`:
     - Insert $R_{112}$ ($30.0\ \Omega$ 1%) and $R_{212}$ (converged Tandem value, e.g. $2.0\ \Omega$ 1%) between MOSFET source and return switch COM.
     - Add symmetrical reference filter capacitors $C_{106}$ ($47\text{ nF}$) and $C_{206}$ ($47\text{ nF}$) from integrator non-inverting input to $V_{\text{BIAS}}$.
     - Update servo resistors and capacitors ($R_{105}, R_{106}, C_{100}, R_{205}, R_{206}, C_{200}$) to their Track F converged values.
  2. Synchronize `hardware/design-intent.json`, `simulation/config/channels.json`, and `simulation/circuits/channel.cir`.
  3. Update `simulation/pvtracer_sim/schematic.py` passives map.
  4. Run `verify_connectivity.py` and the schematic audit script.
- **Done when:** Channel schematics exactly reflect the stabilized control baseline with 100% netlist and design-intent verification.

#### Package G3 — Footprint Library & ERC Remediation
- **Goal:** Clean up KiCad CAD environment to achieve zero ERC errors and zero ERC warnings.
- **Tasks:**
  1. Audit `hardware/fp-lib-table`. Add standard KiCad official footprint libraries (`Resistor_SMD`, `Capacitor_SMD`, `Package_SO`, `Package_TO_SOT_SMD`, `Connector_PinHeader_2.54mm`, `TestPoint`) using standard environment variable `${KICAD8_FOOTPRINT_DIR}` or `${KICAD_FOOTPRINT_DIR}` alongside project-local `${KIPRJMOD}/PvTracer.pretty`.
  2. Verify that all 132 physical components resolve their footprint links correctly.
  3. Re-run `hardware/verify_connectivity.py`.
- **Done when:** `connectivity.json` reports `erc_violations: 0` and `status: "pass"`.

#### Package G4 — Orderable Component Selection & BOM Freeze (PCB-04)
- **Goal:** Freeze exact manufacturer part numbers (MPNs), tolerances, dielectric grades, and ratings for every component on the board.
- **Tasks:**
  1. **Load MOSFETs:** Audit Diodes Inc. `DMN2024UFDF-7` (U-DFN2020-6, $20\text{ V}$, $4.5\text{ A}$, $R_{\text{DS(on)}} = 24\ \text{m}\Omega$). Verify package pinout (pins 1,2: Source; pin 3: Gate; pins 4,5,6: Drain; exposed pad: Drain) against schematic symbol and footprint.
  2. **Kelvin Current Shunts:**
     - Perovskite ($R_{100} = 3.01\ \Omega\text{ 0.1\%}$): Select precision thin-film resistor (e.g. Susumu RG2012 or Vishay Dale WSL0805, $125\text{ mW}$, $\le 25\text{ ppm/}^\circ\text{C}$).
     - Tandem ($R_{200} = 0.511\ \Omega\text{ 0.1\%}$): Select precision current sense resistor (e.g. Vishay WSLP0805 $0.511\ \Omega$ 0.1% or 0.5% $0.5\text{ W}$, $\le 15\text{ ppm/}^\circ\text{C}$).
  3. **Active ICs:**
     - Compliance Booster & Buffer: TI `OPA2310IDR` (SOIC-8).
     - Servo Integrators: TI `OPA333AIDR` (SOIC-8) / `OPA2333AIDR`.
     - Current Sense Amplifiers: TI `INA190A4IDCKR` (SC-70-6, Gain 200 V/V).
     - ADCs: TI `ADS8866IDGS` (VSSOP-10, 16-bit, 100 kSPS SAR).
     - Analog Switches: TI `TS5A3159DCKR` (SC-70-6 SPDT).
     - Multiplexers: TI `TMUX1108PWR` (TSSOP-16 8:1 mux).
     - Precision Reference: TI `REF5025AIDR` (SOIC-8, 2.500 V, 3 ppm/°C).
     - DAC: TI `DAC8562TDSCR` (WSON-10 dual 16-bit) or `DAC8568ICPW` (TSSOP-16 octal).
     - BJT: onsemi `MMBT3904LT1G` (SOT-23).
  4. **Passives & Dielectrics:**
     - All servo and diff-amp capacitors: 50V C0G/NPO dielectric (zero voltage coefficient, zero piezoelectric noise).
     - Booster reservoir: Low-ESR ceramic $47\ \mu\text{F}$ 10V X7R 1210 + $10\ \mu\text{F}$ 0805 + $100\text{ nF}$ 0603.
     - Thin-film 0603 0.1% resistors for measurement networks.
  5. **Connectors:** Select robust terminal blocks or locking connectors for cell Kelvin interfaces (`J100`, `J200`), digital host (`J1`, `J2`), and power (`J3`).
  6. Generate complete orderable BOM with Digikey/Mouser/JLCPCB part numbers and availability.
- **Done when:** A complete, frozen Bill of Materials (`hardware/BOM_PvTracer_RevA.csv`) exists with verified MPNs, distributor stock, and zero unassigned footprints.

#### Package G5 — Testability, Bring-Up Jumpers & Test Points (PCB-03)
- **Goal:** Ensure the physical PCB provides full diagnostic observability during first-board bring-up (BENCH-01).
- **Tasks:**
  1. Add dedicated surface-mount test points (Keystone 5015 / 5016 compact loop test points or $1.0\text{ mm}$ probe pads) for:
     - Remote Kelvin terminals (`CELL_P_POS`, `CELL_P_NEG`, `CELL_T_POS`, `CELL_T_NEG`).
     - Gate drive nodes (`GATE_P`, `GATE_T`).
     - Feedback measurement nodes (`VMEAS_P`, `VMEAS_T`, `IMEAS_P`, `IMEAS_T`).
     - DAC setpoints (`VSET_P`, `VSET_T`).
     - Internal reference and rails (`VBIAS`, `VCOMP`, `VREF_2V5`, `VREF_ADC_DIV`, `3V3_A`, `3V3_D`, `GND_SWEEP`, `GND`).
     - ADC conversion trigger (`ADC_CONVST`).
  2. Implement bring-up isolation links:
     - Removable 0 Ω gate isolation jumpers (`JP101`, `JP201`) to protect load MOSFETs during initial open-loop checks.
     - Removable 0 Ω booster isolation link (`R2`) to permit testing with external power supply before enabling the onboard regulator.
- **Done when:** All test points and isolation links are instantiated in the schematic and netlist, passing `verify_connectivity.py`.

---

### Track H — 4-Layer PCB Layout & Fabrication Release Package

#### Package H1 — PCB Stackup, Mechanical Enclosure & Design Rules (PCB-01)
- **Goal:** Initialize `hardware/PvTracer_RevA.kicad_pcb` with verified board outline, mechanical constraints, layer stackup, and fabrication design rules.
- **Tasks:**
  1. Define PCB physical dimensions and outline (e.g. standard 100 mm × 100 mm bench Eurocard or CubeSat PC/104 format with four M3 corner mounting holes).
  2. Configure standard 4-layer stackup (e.g. JLCPCB JLC04161H-7628 1.6 mm thickness, 1 oz outer / 1 oz inner copper):
     - **Layer 1 (Top):** Critical analog signals, components, local ground copper.
     - **Layer 2 (In1):** Continuous, unbroken Analog Ground (`GND`) reference plane.
     - **Layer 3 (In2):** Power distribution (`3V3_A`, `3V3_D`, `VCOMP`, `VBIAS`) and non-sensitive control tracks.
     - **Layer 4 (Bottom):** Secondary signal routing, digital buses, ground pour.
  3. Configure design rules matching manufacturer capabilities with conservative yields:
     - Minimum trace width / clearance: $0.15\text{ mm} / 0.15\text{ mm}$ ($6\text{ mil} / 6\text{ mil}$).
     - Minimum via hole / diameter: $0.3\text{ mm} / 0.6\text{ mm}$ ($12\text{ mil} / 24\text{ mil}$).
- **Done when:** `PvTracer_RevA.kicad_pcb` is created with frozen stackup, design rules, and mechanical outline.

#### Package H2 — Floorplanning & Sensitive Placement
- **Goal:** Group and place all 132 components into functionally segregated, low-noise functional zones.
- **Tasks:**
  1. Partition board into four distinct topological zones:
     - **Zone 1 (Kelvin Sensing Front-End):** Near cell connectors `J100`/`J200`. Houses differential amplifiers ($U_{100\text{A}}, U_{200\text{A}}$), current sense amplifiers ($U_{101}, U_{201}$), precision reference ($U_1$), and dual ADCs ($U_6, U_7$). Totally isolated from power rail noise.
     - **Zone 2 (Servo Control & Sink Power):** Houses servo integrators ($U_{100\text{B}}, U_{200\text{B}}$), load MOSFETs ($Q_{100}, Q_{200}$), source degeneration resistors ($R_{112}, R_{212}$), and return switches ($U_{102}, U_{202}$).
     - **Zone 3 (Compliance Booster & Power Supply):** Houses booster op-amp ($U_8$), power BJT ($Q_1$), $57\ \mu\text{F}$ reservoir capacitors ($C_3, C_7, C_8$), and bleed resistors ($R_{12}, R_8$). Positioned near power connector `J3`.
     - **Zone 4 (Digital Control):** Houses octal DAC ($U_2$), input protection resistors ($R_{30}\text{--}R_{40}$), and host interface connectors (`J1`, `J2`).
  2. Place all decoupling capacitors ($100\text{ nF}$) within $1.5\text{ mm}$ of their respective IC power pins with direct via-in-pad or adjacent via connections to Layer 2 ground.
- **Done when:** All components are placed with zero courtyard overlaps and verified thermal/keep-out clearances.

#### Package H3 — Critical Routing: Kelvin Pairs, High-Current Returns & Net-Ties (PCB-01, PCB-02)
- **Goal:** Route all copper interconnects with strict preservation of 4-wire Kelvin sensing and galvanic return separation.
- **Tasks:**
  1. **True 4-Wire Kelvin Routing:**
     - Route `CELL_P_POS` / `CELL_P_NEG` and `CELL_T_POS` / `CELL_T_NEG` from `J100`/`J200` directly to sense amplifier inputs as closely coupled, symmetrical differential pairs.
     - Ensure zero load current flows in sense traces.
  2. **Sweep Return Current Path:**
     - Route high-current sweep return from $U_{102}/U_{202}$ NO pin (`GND_SWEEP`) as a wide ($1.5\text{--}2.0\text{ mm}$) polygon track directly back to Net-Tie `NT1` and the booster reservoir ground.
     - Do NOT connect `GND_SWEEP` to the internal Layer 2 analog ground plane except at the single physical Net-Tie `NT1`.
  3. **Net-Tie Implementation (`NT1`):**
     - Place Net-Tie `NT1` directly adjacent to the power ground entry point. Ensure copper bridges the pads cleanly without creating unintentional ground loops.
  4. **Current Sense Shunts:**
     - Route voltage sense pads of $R_{100}$ and $R_{200}$ using dedicated internal Kelvin traces to INA190 inputs (`U101.4/5`, `U201.4/5`), completely isolated from the outer force-current solder pads.
- **Done when:** All 82 net groups are 100% routed with zero unrouted airwires and strict Kelvin/ground isolation.

#### Package H4 — DRC Closure, Pinout Audit & Parasitic Extraction (PCB-02, SIM-06)
- **Goal:** Eliminate all layout errors, verify active package pin mappings, and extract parasitic copper resistance for simulation validation.
- **Tasks:**
  1. Execute KiCad PCB Design Rule Check (DRC). Resolve all clearance, track width, via spacing, and solder mask sliver errors until DRC reports **0 errors and 0 warnings**.
  2. Perform independent pinout audit: check every active package pin (OPA2310, OPA333, INA190, ADS8866, TS5A3159, TMUX1108, REF5025, DAC8562, DMN2024, MMBT3904) against manufacturer datasheet pinout diagrams.
  3. Extract parasitic loop resistance and capacitance:
     - Measure copper trace resistance from return switch to Net-Tie `NT1`.
     - Measure capacitance of Kelvin sense lines.
     - Inject extracted values ($R_{\text{PCB}}, C_{\text{PCB}}$) into SPICE screening harness (`screening/adapters.py`).
  4. Rerun screening matrix with extracted PCB parasitics to verify zero stability or accuracy degradation.
- **Done when:** Layout achieves zero DRC errors, 100% pinout audit verification, and confirmed simulation stability with PCB parasitics.

#### Package H5 — Manufacturing Data Package Generation (PCB-04)
- **Goal:** Generate a complete, verified manufacturing data package ready for upload to PCB fabrication and assembly facilities.
- **Tasks:**
  1. Export RS-274X Gerber files for all copper, solder mask, silkscreen, and mechanical layers.
  2. Export Excellon drill files (PTH and NPTH).
  3. Export IPC-D-356 electrical netlist file for automated bare-board continuity testing.
  4. Export Pick-and-Place (CPL / POS) CSV file; verify component centroid coordinates, layer assignments, and pin-1 rotation offsets against footprint orientations.
  5. Generate comprehensive fabrication README specifying:
     - Material: FR-4 TG150.
     - Stackup: 4 layers, $1.6\text{ mm}$ thickness, 1 oz / 1 oz / 1 oz / 1 oz copper.
     - Surface Finish: Lead-Free HASL or ENIG (Electroless Nickel Immersion Gold).
     - Solder Mask: Blue or Matte Black with white silkscreen.
     - IPC-A-610 Class 2 manufacturing standard.
- **Done when:** A complete, compressed fabrication archive (`hardware/PvTracer_RevA_Fabrication_Package.zip`) is generated and verified using a third-party Gerber viewer (e.g. Gerbv).

---

### Track J — Firmware & Bench Bring-Up Infrastructure

#### Package J1 — Bench Bring-Up Controller & Firmware Skeleton (Gate A Item 4)
- **Goal:** Deliver open-source microcontroller firmware (e.g. Raspberry Pi Pico / RP2040 or STM32) implementing the low-level SPI interfaces, acquisition state machine, and safety watchdogs required for bench testing.
- **Tasks:**
  1. Implement SPI communication driver:
     - High-speed SPI master for dual DAC8562 setpoint updates (up to $20\text{ MHz}$).
     - SPI interface reading simultaneous ADS8866 ADCs triggered by hardware timer on `ADC_CONVST`.
     - GPIO controls for multiplexers (`MUX_A0`, `MUX_A1`, `MUX_A2`, `MUX_EN`) and return switches (`SWEEP_EN_P`, `SWEEP_EN_T`).
  2. Implement acquisition sequencer state machine:
     - Normal MPPT hold loop with Proposal P3 step and interval timing.
     - 60-point IV curve sweep with ACQ-02 conversion schedule ($1.2\text{--}1.5\text{ ms}$ sampling).
     - ACQ-05 soft setpoint ramping protocol before and after return-switch actuation.
  3. Implement safety supervisor watchdog (STATE-02):
     - Hardware/firmware timeout to safely pull `SWEEP_EN` low and force DAC setpoints to zero if communication is lost or current exceeds hardware trip thresholds.
- **Done when:** Firmware compiles cleanly and successfully drives mock hardware or SPI bus analyzer, logging simulated ADC acquisitions.

#### Package J2 — Step-by-Step Bench Bring-Up & Test Procedure (Gate A Item 5, BENCH-01/02/03)
- **Goal:** Create a comprehensive, hazard-managed laboratory test procedure document (`docs/bench-test-plan.md`) governing first-board hardware power-on, calibration, and validation.
- **Tasks:**
  1. Author `docs/bench-test-plan.md` defining the BENCH-01 bring-up sequence:
     - **Phase 1: Unpowered Inspection & Impedance Checks:** Visual inspection of soldering/alignment under microscope; DMM resistance checks on power rails ($3\text{V}3$, $V_{\text{COMP}}$, $V_{\text{BIAS}}$ to ground) to confirm absence of short circuits.
     - **Phase 2: Current-Limited Power Rail Bring-Up:** Powering board from current-limited lab supply ($3.3\text{ V}$, $50\text{ mA}$ limit); measuring quiescent power consumption (PWR-01 $<50\text{ mW}$).
     - **Phase 3: Reference & Booster Regulation Checks:** Verifying $V_{\text{BIAS}} = 0.250\ \text{V} \pm 1\ \text{mV}$, $V_{\text{REF\_2V5}} = 2.500\ \text{V}$, and $V_{\text{COMP}} = 0.250\ \text{V}$; applying pulsed external load current ($0\text{ to }25\text{ mA}$) to $V_{\text{COMP}}$ to verify dynamic stability and $<1\text{ ms}$ load release.
     - **Phase 4: Digital Interface & ADC/DAC Calibration:** Verifying SPI communication; calibrating DAC outputs against 6.5-digit DMM; calibrating ADS8866 voltage and current readouts.
     - **Phase 5: Closed-Loop Regulation with Cell Emulator:** Connecting synthetic cell emulator (resistor + parallel diode + capacitor); verifying stable hold regulation and step settling.
     - **Phase 6: Single-Channel Sweep & Extrapolation:** Executing complete 60-point sweep; verifying linear $I_{\text{sc}}$ extrapolation and $0.0\text{ V}$ endpoint.
     - **Phase 7: Two-Channel Coupled Disturbance:** Running simultaneous sweep and hold (VER-03); verifying victim channel Kelvin terminal residual meets DYN-04.
  2. Specify required laboratory test equipment:
     - 4-Quadrant Source Measure Unit (SMU, e.g. Keithley 2400 / 2450).
     - 6.5-digit precision digital multimeter (Keysight 34465A or similar).
     - 4-channel oscilloscope with active low-capacitance probes.
     - Programmable dual-output bench DC power supply.
- **Done when:** `docs/bench-test-plan.md` is committed and reviewed, providing unambiguous, step-by-step instructions for physical hardware bring-up.

---

### Track K — Release Governance & Gate A Formal Authorization

#### Package K1 — Release Assumptions Register (Gate A Item 3)
- **Goal:** Compile a formal assumptions register documenting every operational, environmental, and cell-coupling assumption underlying the two-channel engineering release.
- **Tasks:**
  1. Author `docs/release-assumptions.md`:
     - Document coupon capacitance envelope ($C_{\text{cell}} \le 1.0\ \mu\text{F}$ per ENV-05).
     - Document harness resistance bounds ($R_{\text{harness}} \le 1.2\ \Omega$ per ENV-04).
     - Document temperature envelope ($-15\ ^\circ\text{C}$ to $+65\ ^\circ\text{C}$ per ENV-03).
     - Document supply envelope ($3.135\text{ V}$ to $3.465\text{ V}$ per ENV-02).
     - Explicitly define unmodeled boundaries: coupon hysteresis/preconditioning effects (ACQ-07), dark-state hold behavior, and radiation total-dose derating.
- **Done when:** `docs/release-assumptions.md` is finalized and reviewed.

#### Package K2 — End-to-End Regression & Gate A Formal Audit (Gate A Item 1 & 2)
- **Goal:** Execute a formal, end-to-end verification audit against all Gate A requirements defined in Section 13 of the Specification.
- **Tasks:**
  1. Execute complete software and simulation test suite:
     ```bash
     python3 -m unittest discover -s simulation/tests
     ```
  2. Execute CAD netlist and connectivity verification:
     ```bash
     python3 hardware/verify_connectivity.py
     ```
  3. Execute schematic-to-SPICE comparison audit on final adopted circuits.
  4. Verify all five Gate A prerequisites:
     - [ ] All applicable two-channel requirements pass simulation with $25\%$ accuracy margin.
     - [ ] All 132 component footprints, MPNs, and pinouts frozen with zero unresolved DRC/ERC errors.
     - [ ] Release Assumptions Register committed (`docs/release-assumptions.md`).
     - [ ] Firmware sequencer and safety watchdog validated on mock controller (`Track J`).
     - [ ] Bench test plan and calibration instrument register committed (`docs/bench-test-plan.md`).
  5. Author formal Gate A Release Sign-off Report.
- **Done when:** Formal Gate A sign-off report is signed, authorizing the manufacturing release and ordering of physical PCBs and assembly components.

---

## 4. Package ordering & dependency matrix

| Wave | Track & Packages | Focus Area | Prerequisites | Target Deliverable |
| :---: | :--- | :--- | :--- | :--- |
| **Wave 1** | **F1, F2, F3, F4**<br/>**G3, G4** | Analog Control Loop Stabilization & Component/Footprint Audit | Track A–D diagnostics, `limits.py` | Stabilized candidate circuits (`.cir`), clean ERC (`erc_violations: 0`), frozen BOM (`BOM_PvTracer_RevA.csv`). |
| **Wave 2** | **G1, G2, G5**<br/>**J1, J2** | Schematic & Netlist Adoption, Bring-Up FW & Test Plan | Wave 1 PASS & Project-Lead Approval | Atomic schematic & netlist update (`verify_connectivity.py` PASS), bench FW skeleton, `bench-test-plan.md`. |
| **Wave 3** | **H1, H2, H3** | 4-Layer PCB Layout & Critical Routing | Wave 2 schematic freeze | `PvTracer_RevA.kicad_pcb` fully routed with 100% Kelvin & ground isolation. |
| **Wave 4** | **H4, H5**<br/>**K1** | DRC Closure, Parasitics, Fab Release & Assumptions Register | Wave 3 layout completion | 0 DRC errors, extracted parasitics simulated, `Fabrication_Package.zip`, `release-assumptions.md`. |
| **Wave 5** | **K2** | Formal Gate A Audit & Fabrication Authorization | All Wave 1–4 deliverables green | Master regression pass, signed Gate A release document authorizing PCB fabrication. |

---

## 5. Report format for each package

Every completed package must produce a technical summary document (committed under `docs/notes/` or in the package directory) structured as follows:

1. **Header:** Package ID, title, date, author, iteration plan reference.
2. **Changed Files:** Exact paths of all created or modified files.
3. **Reproducing Commands:** Exact bash command lines required to run tests, exports, or simulations.
4. **Results Table:** Table of evaluated requirements/metrics with **PASS**, **FAIL**, or **INVALID**, explicit numerical values, limits, and safety margins.
5. **Artifacts & Archives:** Retained run directory paths under `simulation/runs/` or CAD outputs.
6. **Limitations & Open Issues:** Explicit accounting of any unverified edge cases, assumptions, or items deferred to future packages.

Independent reproduction by a separate agent is required before results are promoted to `docs/iteration-evidence.md`.
