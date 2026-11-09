# Technical Report: Candidate Circuit Adoption Evaluation & Hardware Audit (Track E, Package E2)

**Date:** 2026-10-27  
**Author:** Antigravity / Package E2 Verification Engineering Team  
**Iteration Plan:** Track E, Package E2 (`docs/iteration-plan-2026-10-25.md`)  
**Standards & Governance:**
- Rule 1 of Iteration Plan: Protected files (`hardware/`, `channel.cir`, `booster.cir`, `config/channels.json`, vendor models) require explicit project-lead approval.
- Candidate Adoption Workflow: 5-stage verification governance (`docs/verification.md#candidate-adoption-workflow`).
- Relevant Design Requirements: DYN-01 (Stability & Loop Crossover), DYN-02 (Settling Time), DYN-03 (Transient Limits & Return Transitions), DYN-04 / VER-03 (Coupled Disturbance), REG-01/02 (Hold & Compliance Reserve), Proposal P1 (Sweep Endpoint), Proposal P2 (Booster Crossover), PWR-01 (Power Consumption), SIM-01/04/06/07 (Simulation & Reporting Integrity).

---

## 1. Executive Summary & Formal Adoption Gate Verdict

This report documents the formal Track E Package E2 verification audit of all active candidate circuits developed across Tracks B, C, and D of the 25 October 2026 Iteration Plan. Per the **Candidate Adoption Workflow** (`docs/verification.md#candidate-adoption-workflow`), candidate circuits intended for promotion to the tracked hardware baseline must successfully navigate five progressive stages: **Source**, **Screen**, **Review**, **Adopt**, and **Record**.

Adoption directly alters the KiCad schematic, system netlist, baseline SPICE circuits, and design-intent metadata. In strict accordance with **Rule 1** of the iteration plan, **no protected hardware or circuit files were modified during this audit**. The formal adoption verdict for each evaluated candidate is established below.

### Master Adoption Gate Status Table

| Candidate Circuit File | Architectural Function | Workflow Stage Reached | Technical Screening Status | Formal Adoption Verdict | Governance & Next Actions |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `simulation/circuits/candidates/booster_dual_feedback.cir` ($R_{\text{BLEED}} = 100\ \Omega$) | $V_{\text{COMP}} = +0.250\ \text{V}$ Active Compliance Booster Rail Regulator | **Stage 3 (Review)** | **PASS** (Stable across 556 corners; release residual $< 0.1\text{ mV}$) | **CANDIDATE-READY (HELD PENDING APPROVAL)** | Technically mature; held pending project-lead authorization and resolution of channel solution. Requires Proposal P2 spec update for crossover. |
| `simulation/circuits/candidates/channel_rsource.cir` ($R_{\text{SOURCE}} = 30\ \Omega\text{ / }5.1\ \Omega$) | Source-Degenerated Analog Measurement Channel | **Stage 2 (Screen)** | **FAIL / INVALID** (D1, D2, D3 fatal failures) | **ADOPTION BLOCKED** | **CANNOT BE ADOPTED.** Perovskite 3.2 kHz limit-cycle oscillation; Tandem triode starvation & abort; P1 endpoint failure; coupling & release spike failures. |
| `simulation/circuits/candidates/channel_nested.cir` ($R_{\text{S\_INNER}} = 0.5\ \Omega$) | Nested Local Op-Amp Current-Loop Channel | **Stage 2 (Screen)** | **INCOMPLETE / COMPROMISED** (Bandwidth & complexity trade-offs) | **REJECTED (HELD AS FALLBACK)** | Recovers $+92\text{ mV}$ headroom but suffers severe solar dynamic impedance gain variations (>60 dB) and adds +1 op-amp and +7 passives per channel. |
| `simulation/circuits/candidates/channel_2n7002.cir` (Undegenerated 2N7002) | Small-Signal MOSFET Replacement ($C_{\text{iss}} \approx 25\text{ pF}$) | **Stage 2 (Screen)** | **FATAL FAILURE** (Unstable loop; $2\times$ settling penalty) | **REJECTED** | Fails Tandem loop stability ($\text{PM} = -82.2^\circ$); doubles settling time; high $R_{\text{DS(on)}}$ destroys sweep endpoint compliance ($>80\text{ mV}$). |

```mermaid
graph TD
    subgraph Candidate Circuits Evaluated
        C1["booster_dual_feedback.cir<br/>(R_BLEED=100Ω)"]
        C2["channel_rsource.cir<br/>(Rs=30Ω / 5.1Ω)"]
        C3["channel_nested.cir<br/>(Rs=0.5Ω local loop)"]
        C4["channel_2n7002.cir<br/>(Undegenerated FET)"]
    end

    subgraph Evaluation Stages
        S1["Stage 1: Source<br/>(Designators, Orderable Values)"]
        S2["Stage 2: Screen<br/>(Corner Matrix & Diagnostics)"]
        S3["Stage 3: Review<br/>(Independent Rerun & Scoring)"]
        S4["Stage 4: Adopt<br/>(Schematic, Config & Intent Sync)"]
    end

    C1 --> S1 --> S2 --> S3
    S3 -.->|"Pending Project-Lead Approval"| S4
    
    C2 --> S1 --> S2
    S2 -.->|"BLOCKED: Oscillations, Headroom Starvation, D1/D2/D3 Fails"| Block1["ADOPTION BLOCKED"]

    C3 --> S1 --> S2
    S2 -.->|"REJECTED: Dynamic Impedance 1000:1 Gain Variation"| Block2["HELD AS RISK FALLBACK"]

    C4 --> S1 --> S2
    S2 -.->|"REJECTED: PM = -82.2°, Settling Doubled, Endpoint Broken"| Block3["PERMANENTLY REJECTED"]
```

---

## 2. Five-Stage Workflow Assessment (per `docs/verification.md`)

### Stage 1: Source Integrity (Designators & Orderability)
Every candidate circuit was audited for explicit component reference designators and standard orderable passive/semiconductor component values:
1. **`booster_dual_feedback.cir`:**
   - Retains schematic designators: $U_8$ (`OPA2310`), $Q_1$ (`MMBT3904`), $R_9$ ($100\ \Omega$), $C_6$ ($22\text{ nF}$), $R_2$ ($0.30\ \Omega$), $R_{12}$ ($100\ \Omega$), $C_3$ ($47\ \mu\text{F}$), $C_7$ ($10\ \mu\text{F}$), $C_8$ ($100\text{ nF}$).
   - Introduces remote sensing resistor $R_{\text{FB}} = 10.0\text{ k}\Omega$ (standard E96 0.1% 0603) and summing node `FB_SUM`.
   - All component values are standard orderable physical parts. $R_{12} = 100\ \Omega$ 1% 0603 dissipates $8.25\text{ mW}$ nominal ($<10\%$ of 100 mW 0603 package rating).
   - **Verdict: PASS.**
2. **`channel_rsource.cir`:**
   - Defines physical degeneration resistance $R_{\text{SOURCE}}$: Perovskite utilizes $30.0\ \Omega$ (standard 1% 0603); Tandem utilizes $5.1\ \Omega$ (nearest standard E24 1% 0603 value, replacing the non-standard $5.0\ \Omega$ placeholder).
   - Defines symmetric integrator low-pass filter capacitor $C_{\text{PLUS}} = 47\text{ nF}$ (standard 50V C0G/X7R 0603).
   - Uses re-tuned servo passives: $R_{\text{MEAS\_IN}} = 100\text{ k}\Omega$, $R_{\text{INT}} = 100\text{ k}\Omega$, $C_{\text{INT}} = 47\text{ nF}$, $R_{\text{GATE}} = 100\ \Omega$.
   - **Verdict: PASS.**
3. **`channel_nested.cir`:**
   - Introduces inner current sense resistor $R_{\text{S\_INNER}} = 0.50\ \Omega$ (standard 1% 0805/0603 current sense), attenuator network $R_{\text{DIV1}} = 100\text{ k}\Omega, R_{\text{DIV2}} = 1\text{ k}\Omega, C_{\text{DIV}} = 1\text{ nF}$, and op-amp stage $U_{\text{INNER}}$ (`OPA333`).
   - Component values are physical and orderable, but require assigning new reference designators and adding an active IC package.
   - **Verdict: PASS (Designators qualified for simulation).**
4. **`channel_2n7002.cir`:**
   - Substitutes Fairchild/onsemi `2N7002` (SOT-23) for Diodes Inc. `DMN2024UFDF` (U-DFN2020-6).
   - Registered model SHA256 matches manifest (`5cd010346837cababcb5d34094aefc9b9b8bcbf8f530c82d2feda6f616bc039b`).
   - **Verdict: PASS.**

---

### Stage 2: Screening Matrix & Diagnostic Results (Tracks B, C, D)

#### 2.1 Why `channel_rsource.cir` CANNOT Be Adopted (The Fatal Blockers)
Despite eliminating megahertz parasitic ringing in isolated small-step tests, extensive system-level characterization across Tracks B, C, and D revealed that `channel_rsource.cir` suffers from multiple fatal failure modes that strictly prohibit its promotion:

1. **Perovskite Autonomous 3.2 kHz Limit-Cycle Oscillation (Track D, Package D2):**
   - During the 60-point IV curve descent under low command voltages ($V_{\text{cmd}} < 0.9\text{ V}$), the Perovskite channel enters an autonomous limit-cycle oscillation at $\sim 3.2\text{ kHz}$ with terminal voltage swings between $0.57\text{ V}$ and $1.03\text{ V}$.
   - Only 9 out of 60 points achieve settling (15.0% settled rate). Adjacent-step settling fails DYN-02 limits across the entire lower half of the curve, yielding an overall verdict of **INVALID** across all supply, temperature, and harness corners.
2. **Tandem Headroom Starvation & Simulator Abort at $R_{\text{SOURCE}} = 5.1\ \Omega$ (Track D, Package D2 & Track B, Package B1):**
   - At the stated maximum current of $17.0\text{ mA}$ ($20.0\text{ mA}$ full scale), series resistive drops through $R_{\text{SOURCE}} = 5.1\ \Omega$ ($86.7\text{ mV}$), shunt $R_{\text{SHUNT}} = 0.511\ \Omega$ ($8.7\text{ mV}$), switch $R_{\text{on}} \approx 1.0\ \Omega$ ($17.0\text{ mV}$), and harness ($1.2\ \Omega \implies 20.4\text{ mV}$) consume over $132.8\text{ mV}$ of the available $250\text{ mV}$ compliance reserve.
   - Drain-source voltage across the DMN2024 MOSFET collapses to $V_{\text{DS}} < 95\text{ mV}$, driving it into deep linear/triode operation. In triode, the MOSFET transconductance collapses ($g_m \to 0$), open-loop gain is destroyed, the servo integrator winds up, and the simulator aborts on timestep failure (`trouble with node vfb#branch`). The nominal curve sweep is **INVALID**.
3. **Tandem Proposal P1 Sweep Endpoint Failure at $R_{\text{SOURCE}} = 2.0\ \Omega$ (Track D, Package D2):**
   - When $R_{\text{SOURCE}}$ is lowered to $2.0\ \Omega$ to avoid numerical divergence, the channel runs without aborting, but the final terminal voltage at $0.0\text{ V}$ command settles at **$+38.33\text{ mV}$**.
   - Proposal P1 establishes a strict endpoint ceiling of $0.0\text{ mV} \le V_{\text{term}} \le +3.0\text{ mV}$. The $2.0\ \Omega$ candidate fails by **$-35.33\text{ mV}$** due to the uncompensated sum of switch on-resistance, shunt resistance, harness drops, and MOSFET saturation voltage.
4. **Tandem Cross-Channel Coupling Residual Failure (Track D, Package D1):**
   - In the coupled two-channel disturbance evaluation (Case B: Perovskite aggressor stepping $0 \leftrightarrow 3\text{ mA}$, Tandem victim holding at MPP $4.471\text{ V}$), the transient disturbance coupling through the shared booster rail creates a 1 ms residual error on the Tandem terminal of **$-1.411\text{ mV}$** on load step and **$+1.353\text{ mV}$** on load release.
   - Both residuals violate the authoritative **DYN-04** requirement ($|\Delta V_{\text{res}}| \le 1.0\text{ mV}$). The failure occurs because the Tandem differential sense amplifier uses a $4:1$ attenuation divider ($174\text{ k}\Omega / 499\text{ k}\Omega$), attenuating the error signal reaching the servo integrator summing junction to only $258\ \mu\text{V}$, which the $30\text{ Hz}$ servo loop cannot recover within $1.0\text{ ms}$.
5. **Tandem Hard Return-Switch Release Spike (Track D, Package D3):**
   - During hard return switching from Sweep mode ($0\text{ V}$) back to Hold mode ($V_{\text{COMP}} = +0.250\text{ V}$) while sinking maximum photocurrent ($17.0\text{ mA}$), the MOSFET source steps up by $+250\text{ mV}$. Because the integrator gate voltage cannot change instantaneously, $V_{\text{GS}}$ collapses, momentarily cutting off the sink MOSFET.
   - With $17\text{ mA}$ flowing into the $100\text{ nF}$ coupon capacitance, the cell charges at $170\text{ V/ms}$, generating a massive terminal voltage spike of **$+538.7\text{ mV}$** that remains $+538.7\text{ mV}$ above baseline after $1.0\text{ ms}$ (**FAIL** vs DYN-03).
6. **Integrator Wind-Up & $1\ \mu\text{F}$ Capacitive Sluggishness (Track B, Package B1):**
   - Saturated integrator capacitors ($C_{\text{INT}} = 47\text{ nF}$) store $98.7\text{ nC}$ of excess charge, requiring $\sim 1.0\text{ s}$ to discharge through $R_{\text{INT}} = 100\text{ k}\Omega$.
   - On high-capacitance coupons ($C_{\text{cell}} = 1\ \mu\text{F}$ per ENV-05), the plant pole collapses to $397.9\text{ Hz}$ (below loop crossover), resulting in $40.7\text{ mV}$ tracking error and $2.96\text{ ms}$ settling.

---

#### 2.2 Status of `booster_dual_feedback.cir` (Candidate-Ready)
In sharp contrast to the channel candidates, the dual-feedback compliance booster candidate has passed comprehensive technical qualification:
1. **AC Stability (DYN-01):**
   - Nominal complete-loop phase margin is **$66.4^\circ$ at $0\text{ mA}$**, **$84.9^\circ$ at $17\text{ mA}$**, and **$84.6^\circ$ at $25\text{ mA}$** full load; nominal gain margin is **$\ge 44.0\text{ dB}$**.
   - Across a rigorous 556-corner Monte Carlo and deterministic parameter sweep (varying supply $3.135$ to $3.465\text{ V}$, temperature $-15$ to $+65\ ^\circ\text{C}$, BJT $\beta$ 100 to 500, reservoir capacitance $\pm 20\%$, ESR $0.2\times$ to $5\times$, and passive tolerances), the complete loop maintains:
     $$\text{Phase Margin} \ge 54.0^\circ \quad (\text{margin } +9.0^\circ \text{ over } 45^\circ \text{ limit})$$
     $$\text{Gain Margin} \ge 44.0\text{ dB} \quad (\text{margin } +34.0\text{ dB} \text{ over } 10\text{ dB} \text{ limit})$$
2. **Transient Load Release (DYN-03):**
   - Baseline $R_{\text{BLEED}} = 1000\ \Omega$ failed load release with $+2.36\text{ mV}$ residual at $1\text{ ms}$ due to unipolar BJT cut-off and slow passive discharge ($\tau \approx 52\text{ ms}$).
   - With $R_{\text{BLEED}} = 100\ \Omega$, the $1\text{ ms}$ release residual error is reduced to **$+0.076\text{ mV}$** (margin $+0.924\text{ mV}$ inside the $\pm 1.0\text{ mV}$ window; settling time $0.44\text{ ms}$ vs $1.0\text{ ms}$ limit). Load application droop is $-6.56\text{ mV}$ (margin $+13.44\text{ mV}$ vs $20\text{ mV}$ limit).
3. **Cross-Channel Coupling (Track D, Package D1):**
   - Case A passed cleanly: Full $17\text{ mA}$ Tandem load steps produce only $-2.77\text{ mV}$ droop on $V_{\text{COMP}}$, and the Perovskite victim terminal settles to within $+0.006\text{ mV}$ residual on step and $-0.179\text{ mV}$ on release (well within $\pm 1.0\text{ mV}$).
4. **Power Dissipation (PWR-01):**
   - Quiescent dissipation of the $100\ \Omega$ bleed resistor is:
     $$P_{\text{bleed}} = \frac{V_{\text{COMP}}^2}{R_{\text{BLEED}}} = \frac{(0.250\text{ V})^2}{100\ \Omega} = 0.625\text{ mW}$$
   - Total booster quiescent power is $\approx 8.25\text{ to }8.80\text{ mW}$, comfortably inside the subsystem allocation.
5. **Crossover Frequency Target (DYN-01 vs Proposal P2):**
   - The complete-loop crossover is $19.3\text{ kHz}$ to $358.7\text{ kHz}$. While this formally exceeds the historical $\le 1\text{ kHz}$ target in DYN-01, Note C3 (`docs/notes/booster_crossover_analysis.md`) demonstrates that a $1\text{ kHz}$ crossover is physically incapable of maintaining dynamic rail stiffness against return-switch transitions ($\Delta V_{\text{droop}} \approx 219\text{ mV}$ droop). The higher bandwidth is required for power rail regulation and is formally addressed by Proposal P2.

---

### Stage 3: Independent Review
All screening results, diagnostic tools, and unit tests have undergone independent reproduction:
- Booster crossover and load-release tests: Verified in `test_booster_crossover.py` and `test_booster_load_release.py`.
- Coupled disturbance dynamics: Verified in `test_coupled_disturbance.py`.
- Return-switch transitions: Verified in `test_return_switch.py`.
- Full curve sweeps: Verified in `test_full_curve_sweep.py`.

---

### Stage 4: Adoption Gate Verdict
- **Compliance Booster Candidate:** **CANDIDATE-READY.** Technically mature and ready for adoption, but held until project-lead authorization is granted and the channel solution is finalized.
- **Channel Candidates:** **ADOPTION BLOCKED.** All channel candidates fail core requirements in simulation. Promoting any candidate into the hardware schematic or shared files at this time would break the hardware baseline.

---

### Stage 5: Record & Evidence Retention
All execution artifacts, raw SPICE logs, JSON measurement summaries, and Markdown reports are retained under `simulation/runs/` and documented across the notes directory (`docs/notes/`).

---

## 3. Hardware Baseline Audit & Connectivity Verification

### 3.1 Fresh CAD Connectivity Verification (`hardware/verify_connectivity.py`)
A fresh KiCad netlist export and automated connectivity check was executed against `hardware/PvTracer_RevA.kicad_sch` using KiCad CLI version 10.0.7:

```json
{
  "status": "fail",
  "kicad_version": "10.0.7",
  "schematic_sheets": 6,
  "physical_components": 132,
  "checked_net_groups": 82,
  "checked_pin_assignments": 393,
  "connectivity_failures": [],
  "erc_violations": 127,
  "limitations": [
    "No SPICE, settling, accuracy, thermal, power-off or hardware validation",
    "No PCB layout or DRC; load MOSFETs and Kelvin shunts are unselected",
    "ERC uses KiCad default ignored checks listed in erc.json"
  ]
}
```

#### Detailed Findings:
1. **Zero Netlist Connectivity Failures:** `connectivity_failures: []`. Every one of the 82 required functional net groups and 393 pin assignments exactly matches the formal contract specified in `hardware/design-intent.json`.
2. **Architectural Invariant Enforcement:**
   - **4-Wire Kelvin Integrity:** Negative sense leads (`J100.3`, `J200.3`), force return (`J100.4`), and analog ground (`J3.2`) remain strictly distinct nets.
   - **Quiet Current Sense Bias:** Current sense reference pins (`U101.3`, `U201.3`) connect to quiet `VBIAS` (`U1.7`) and are completely isolated from noisy power rail `VCOMP`.
   - **Simultaneous Sampling ADCs:** `U6.6` and `U7.6` share common conversion trigger `ADC_CONVST`, while output data pins remain independent.
   - **Return Switch Isolation:** TS5A3159 return switches (`U102`, `U202`) COM connects to MOSFET source; NC connects to `VCOMP`; NO connects to `GND_SWEEP`.
   - **Compliance Booster Topology:** Op-amp `U8A` non-inverting input connects to quiet `BIAS_DIV`; feedback regulates $Q_1$ emitter before $R_2$ $0\ \Omega$ link; $R_{12}$ bleed resistor connects `VCOMP` to ground.
   - **Net-Tie Isolation:** Net-tie `NT1` maintains galvanic separation between `GND_SWEEP` and system `GND`.
3. **ERC Violations Root Cause Analysis:**
   - The 127 ERC violations reported by KiCad CLI `--severity-all` are **100% `footprint_link_issues`**.
   - Inspection of `hardware/fp-lib-table` confirms that only the local project library `${KIPRJMOD}/PvTracer.pretty` is configured in the repository. Standard KiCad system libraries (`Connector_PinHeader_2.54mm`, `Resistor_SMD`, `Capacitor_SMD`, `Package_SO`, `Package_TO_SOT_SMD`, `TestPoint`) are referenced by schematic symbols but omitted from the local project library table.
   - There are **zero electrical ERC violations** (no conflicting pin drivers, no unpowered inputs, no shorted power nets).

---

### 3.2 Schematic vs. `simulation/config/channels.json` Audit
An automated cross-comparison between the KiCad schematic component database (`hardware/design-intent.json`) and the SPICE simulation configuration (`simulation/config/channels.json`) demonstrates **100% baseline identity**:

| Channel / Block | Circuit Component | Schematic Ref | Schematic Nominal Value | `channels.json` Parameter | SPICE Value | Status |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Perovskite** | Force Current Shunt | $R_{100}$ | `3.01R 0.1%` | `RSHUNT` | $3.01\ \Omega$ | **MATCH** |
| | Diff Amp Input Resistors | $R_{101}, R_{103}$ | `499k 0.1%` | `RDIFF_IN` | $499.0\text{ k}\Omega$ | **MATCH** |
| | Diff Amp Feedback Resistors| $R_{102}, R_{104}$ | `698k 0.1%` | `RFB` | $698.0\text{ k}\Omega$ | **MATCH** |
| | Diff Amp Unstuffed Parallel| $R_{110}, R_{111}$ | `DNP (348k)` | `RFB_P_PAR, RFB_N_PAR` | $1.0\times 10^{15}\ \Omega$ | **MATCH** |
| | Diff Amp Filtering Caps | $C_{104}, C_{105}$ | `100p` | `CDIFF` | $100.0\text{ pF}$ | **MATCH** |
| | Integrator Input Resistors | $R_{105}, R_{106}$ | `10k` | `RMEAS_IN, RINT` | $10.0\text{ k}\Omega$ | **MATCH** |
| | Integrator Capacitor | $C_{100}$ | `10n` | `CINT` | $10.0\text{ nF}$ | **MATCH** |
| | MOSFET Gate Resistor | $R_{107}$ | `47R` | `RGATE` | $47.0\ \Omega$ | **MATCH** |
| | Gate-Source Pull-Down | $R_{108}$ | `100k` | `RGS` | $100.0\text{ k}\Omega$ | **MATCH** |
| | Return Switch Pull-Down | $R_{109}$ | `100k` | `RSW_PD` | $100.0\text{ k}\Omega$ | **MATCH** |
| **Tandem** | Force Current Shunt | $R_{200}$ | `0.511R 0.1%` | `RSHUNT` | $0.511\ \Omega$ | **MATCH** |
| | Diff Amp Input Resistors | $R_{201}, R_{203}$ | `499k 0.1%` | `RDIFF_IN` | $499.0\text{ k}\Omega$ | **MATCH** |
| | Diff Amp Feedback Resistors| $R_{202}, R_{204}$ | `348k 0.1%` | `RFB` | $348.0\text{ k}\Omega$ | **MATCH** |
| | Diff Amp Parallel Resistors| $R_{210}, R_{211}$ | `348k 0.1%` | `RFB_P_PAR, RFB_N_PAR` | $348.0\text{ k}\Omega$ | **MATCH** |
| | Diff Amp Filtering Caps | $C_{204}, C_{205}$ | `100p` | `CDIFF` | $100.0\text{ pF}$ | **MATCH** |
| | Integrator Input Resistors | $R_{205}, R_{206}$ | `10k` | `RMEAS_IN, RINT` | $10.0\text{ k}\Omega$ | **MATCH** |
| | Integrator Capacitor | $C_{200}$ | `10n` | `CINT` | $10.0\text{ nF}$ | **MATCH** |
| | MOSFET Gate Resistor | $R_{207}$ | `47R` | `RGATE` | $47.0\ \Omega$ | **MATCH** |
| | Gate-Source Pull-Down | $R_{208}$ | `100k` | `RGS` | $100.0\text{ k}\Omega$ | **MATCH** |
| | Return Switch Pull-Down | $R_{209}$ | `100k` | `RSW_PD` | $100.0\text{ k}\Omega$ | **MATCH** |
| **Booster** | Base Drive Resistor | $R_9$ | `100R` | `R9_VALUE` | $100.0\ \Omega$ | **MATCH** |
| | Op-Amp Local Feedback Cap | $C_6$ | `1n` | `C6_VALUE` | $1.0\text{ nF}$ | **MATCH** |
| | Emitter Series Isolation Link| $R_2$ | `0R` | `R2_VALUE` | $1.0\text{ m}\Omega$ (SPICE link) | **MATCH** |
| | Bleed Resistor | $R_{12}$ | `1k (100R opt)` | `R_BLEED` | $1000.0\ \Omega$ | **MATCH** |
| | Reservoir Capacitors | $C_3, C_7, C_8$ | `47u, 10u, 100n` | `C3_VALUE, C7_VALUE, C8_VALUE` | $47\mu\text{F}, 10\mu\text{F}, 100\text{nF}$ | **MATCH** |

---

### 3.3 Model Provenance & Integrity Audit
The repository model manifest (`simulation/models/manifest.json`) was audited against the active local model library. Cryptographic SHA-256 hashes confirm 100% byte-for-byte integrity:
- **`OPAx333.LIB`** (`dc9b0b6e43c49621b585a8fb774f1d429b01fbae2d1cacf460791298180836b6`): TI PSpice model Final 1.3 (SBOC084 Rev. G). Verified.
- **`OPA2310.lib`** (`5ea92c71ac431efc2288b83c65761c55e0f7c3fd308f2021e2b76440959c1ece`): TI PSpice model Rev. B. Verified.
- **`ina190a4.lib`** (`6b0d7c865ffad5c8fa95b1a9f6e7b2e3eb6c29c6f7adee78bce73f7025b8cf38`): TI Final 1.10. Verified.
- **`dmn2024.lib`** (`0d53e59077048978c2a47c726aca92cc5a7a5ed860454e1a89e49c10a07c27c2`): Diodes Inc. v1.0J. Verified.
- **`mmbt3904.lib`** (`f6d725145d85c14295df8925347b92aa44d478c9263c17dc8dd2f802654fece7`): onsemi/Fairchild Level 1 Gummel-Poon. Verified.
- **`mmbt3906.lib`** (`d7d44b1a344c8e2e0d5b3d889d272be919d8b8a7efd7e38ef9e328b14d0322e0`): onsemi/Fairchild Level 1 Gummel-Poon. Verified.
- **`2n7002.lib`** (`5cd010346837cababcb5d34094aefc9b9b8bcbf8f530c82d2feda6f616bc039b`): onsemi/Fairchild DMOS Level 3. Verified.

---

### 3.4 Full Simulation Test Suite Regression
The complete simulation test suite was executed:
```bash
python3 -m unittest discover -s simulation/tests
```
**Outcome:** `Ran 403 tests in 128.135s. OK (skipped=12).` Zero failures, zero errors.

---

## 4. Hypothetical Hardware Mutation Specification

When the project lead authorizes promotion of candidate circuits into the hardware baseline, the changes must be executed across four domains simultaneously in a single, atomic commit:

```mermaid
graph TD
    Auth["Project-Lead Formal Authorization"] --> AtomicCommit["Single Atomic Commit"]
    AtomicCommit --> M1["KiCad Schematics (.kicad_sch)"]
    AtomicCommit --> M2["Design Intent Metadata (hardware/design-intent.json)"]
    AtomicCommit --> M3["Simulation Configuration (simulation/config/channels.json)"]
    AtomicCommit --> M4["Shared Circuit Netlists (booster.cir & channel.cir)"]
```

### 4.1 Changes for Compliance Booster Promotion (`booster_dual_feedback.cir`)

#### A. KiCad Schematic (`hardware/Power_Reference.kicad_sch`)
1. **Bleed Resistor Value:**
   - Update $R_{12}$ property `Value` from `1k (100R opt)` to `100R 1%`.
2. **Series Isolation Resistor Value:**
   - Update $R_2$ property `Value` from `0R` to `0.30R 1%` (or standard `0.33R 1%`).
3. **Local Feedback Network Re-Wiring:**
   - Disconnect $C_6$ from between `VCOMP_DRV` and `VCOMP_FB`.
   - Update $C_6$ property `Value` from `1n` to `22n 50V C0G`.
   - Connect $C_6$ pin 1 to node `VCOMP_FB` ($Q_1$ emitter).
   - Create new summing junction net `FB_SUM` connecting to $U_{8\text{A}}$ inverting input (pin 2).
   - Connect $C_6$ pin 2 to net `FB_SUM`.
4. **Remote Sense Resistor Addition:**
   - Place a new 0603 resistor symbol with reference designator $R_{15}$ (or $R_{\text{FB}}$) and value `10k 0.1%`.
   - Connect $R_{15}$ pin 1 to net `VCOMP` (remote sensing point on the capacitor bus).
   - Connect $R_{15}$ pin 2 to net `FB_SUM`.

#### B. Design Intent Metadata (`hardware/design-intent.json`)
Update the `Power_Reference` sheet definition:
```json
{
  "reference": "R12",
  "value": "100R 1%",
  "footprint": "Resistor_SMD:R_0603_1608Metric",
  "nets": { "1": "VCOMP", "2": "GND" }
},
{
  "reference": "R2",
  "value": "0.30R 1%",
  "footprint": "Resistor_SMD:R_0603_1608Metric",
  "nets": { "1": "VCOMP_FB", "2": "VCOMP" }
},
{
  "reference": "C6",
  "value": "22n 50V",
  "footprint": "Capacitor_SMD:C_0603_1608Metric",
  "nets": { "1": "VCOMP_FB", "2": "FB_SUM" }
},
{
  "reference": "R15",
  "value": "10k 0.1%",
  "footprint": "Resistor_SMD:R_0603_1608Metric",
  "nets": { "1": "VCOMP", "2": "FB_SUM" }
},
{
  "reference": "U8",
  "value": "OPA2310D",
  "footprint": "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
  "nets": {
    "1": "VCOMP_DRV",
    "2": "FB_SUM",
    "3": "BIAS_DIV",
    "4": "GND",
    "5": "VREF_ADC_DIV",
    "6": "VREF_DIV2",
    "7": "VREF_DIV2",
    "8": "3V3_A"
  }
}
```

#### C. Simulation Configuration (`simulation/config/channels.json`)
Update the `booster` profile parameters:
```json
"booster": {
  "parameters": {
    "VBIAS": 0.25,
    "R_BLEED": 100,
    "R9_VALUE": 100,
    "C6_VALUE": 2.2e-08,
    "R2_VALUE": 0.30,
    "RFB_VALUE": 10000,
    "C3_VALUE": 4.7e-05,
    "R_ESR3_VALUE": 0.005,
    "C7_VALUE": 1e-05,
    "R_ESR7_VALUE": 0.01,
    "C8_VALUE": 1e-07,
    "R_ESR8_VALUE": 0.05
  },
  "component_refs": {
    "R9": "R9_VALUE",
    "C6": "C6_VALUE",
    "R2": "R2_VALUE",
    "RFB": "RFB_VALUE",
    "R12": "R_BLEED",
    "C3": "C3_VALUE",
    "R_ESR3": "R_ESR3_VALUE",
    "C7": "C7_VALUE",
    "R_ESR7": "R_ESR7_VALUE",
    "C8": "C8_VALUE",
    "R_ESR8": "R_ESR8_VALUE"
  }
}
```

#### D. Shared SPICE Netlist (`simulation/circuits/booster.cir`)
Replace the contents of `simulation/circuits/booster.cir` with the subcircuit from `simulation/circuits/candidates/booster_dual_feedback.cir`.

---

### 4.2 Changes for Channel Architecture Promotion (Once Resolved)
When a future channel stabilization architecture resolves the 3.2 kHz limit-cycle oscillation and compliance headroom starvation:

#### A. KiCad Schematic (`hardware/Channel_P.kicad_sch` & `Channel_T.kicad_sch`)
1. **Source Degeneration Resistors:**
   - Break the net connecting $Q_{100}$ pin 2 (source) to $U_{102}$ pin 4 (COM).
   - Place resistor $R_{112}$ on Channel P ($30.0\ \Omega$ 1% 0603) and $R_{212}$ on Channel T (final evaluated value, e.g. $2.0\ \Omega$ or $5.1\ \Omega$).
   - Connect pin 1 to MOSFET source (`SOURCE_INT`); connect pin 2 to switch COM (`SOURCE`).
2. **Symmetric Reference Filter Capacitors:**
   - Place capacitor $C_{106}$ on Channel P ($47\text{ nF}$ 50V C0G/X7R 0603) and $C_{206}$ on Channel T ($47\text{ nF}$).
   - Connect pin 1 to integrator non-inverting input (`CV_PLUS`); connect pin 2 to `VBIAS`.
3. **Servo Resistors & Capacitors:**
   - Update $R_{105}, R_{106}, R_{205}, R_{206}$ to `100k 0.1%`.
   - Update $C_{100}, C_{200}$ to `47n 50V C0G`.
   - Update $R_{107}, R_{207}$ to `100R 1%`.

#### B. Schematic Comparison Audit Script (`simulation/pvtracer_sim/schematic.py`)
- Update `PASSIVES` mapping to incorporate $R_{112}/R_{212}$ and $C_{106}/C_{206}$:
  ```python
  PASSIVES = {
      "R100_FORCE": ("R", 0, (1, 4)),
      **{f"R{100+n}": ("R", n, (1, 2)) for n in range(1, 10)},
      "R210": ("R", 10, (1, 2)), "R211": ("R", 11, (1, 2)),
      "R_SOURCE": ("R", 12, (1, 2)),
      "C100": ("C", 0, (1, 2)), "C104": ("C", 4, (1, 2)), "C105": ("C", 5, (1, 2)),
      "C_PLUS": ("C", 6, (1, 2)),
  }
  ```

---

## 5. Prerequisites for Unlocking the Adoption Gate

Adoption into the hardware baseline is strictly gated until the following technical prerequisites are met:

1. **Resolution of Channel Control Architecture:**
   - Eliminate the autonomous 3.2 kHz limit-cycle oscillation on the Perovskite channel across the entire 60-point IV curve descent.
   - Resolve the Tandem headroom starvation issue at full photocurrent ($17\text{ mA}$), ensuring $V_{\text{DS}} > 100\text{ mV}$ with zero simulator timestep aborts.
   - Guarantee Proposal P1 sweep endpoint compliance ($0.0\text{ mV} \le V_{\text{term}} \le +3.0\text{ mV}$).
   - Eliminate or mitigate the $+538\text{ mV}$ Tandem Sweep $\to$ Hold transition spike via firmware pre-ramping (ACQ-05).
2. **Formal Specification Revision Approval:**
   - Formally adopt **Proposal P1** (replacing legacy negative setpoints with a $0\text{ V}$ command endpoint scored against $[0.0, +3.0]\text{ mV}$).
   - Formally adopt **Proposal P2** (updating DYN-01 to permit crossover frequencies $>1\text{ kHz}$ for active power rail regulators backed by documented noise/switching analysis).
3. **Explicit Project-Lead Authorization:**
   - Written project-lead sign-off authorizing the execution of the synchronized schematic and repository mutations specified in Section 4.

---

## 6. Summary of Changed Files & Reproducibility

- **New Analysis Document:** [`docs/notes/candidate_adoption_review_e2.md`](file:///Users/remybozung/PerovSat/PvTracer/docs/notes/candidate_adoption_review_e2.md)
- **Protected Files Maintained Untouched:** `hardware/*`, `simulation/circuits/channel.cir`, `simulation/circuits/booster.cir`, `simulation/config/channels.json`.
- **Reproduction Commands:**
  ```bash
  # 1. Run fresh CAD connectivity and design intent verification:
  python3 hardware/verify_connectivity.py

  # 2. Run scoped schematic-to-SPICE comparison audit:
  python3 -c "from simulation.pvtracer_sim.schematic import audit_schematic; from pathlib import Path; print(audit_schematic(Path('simulation'), Path('simulation/runs'))['status'])"

  # 3. Verify model manifest integrity:
  python3 -c "import hashlib, json, pathlib; m=json.load(open('simulation/models/manifest.json')); assert all(hashlib.sha256(pathlib.Path('simulation/models', x['local_file']).read_bytes()).hexdigest() == x['sha256'] for x in m['models']); print('ALL MODELS INTACT')"

  # 4. Run entire 403-test regression suite:
  python3 -m unittest discover -s simulation/tests
  ```
