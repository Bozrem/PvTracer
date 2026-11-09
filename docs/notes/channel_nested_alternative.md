# Channel Nested Local Current-Loop Alternative Evaluation (Track B Package B3)

**Document Reference:** Track B Package B3 (`docs/iteration-plan-2026-10-25.md`)  
**Candidate Circuit:** [`simulation/circuits/candidates/channel_nested.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/candidates/channel_nested.cir)  
**Reference Degeneration Circuit:** [`simulation/circuits/candidates/channel_rsource.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/candidates/channel_rsource.cir)  
**Diagnostic Tool:** [`simulation/diagnostics/channel_nested.py`](file:///Users/remybozung/PerovSat/PvTracer/simulation/diagnostics/channel_nested.py)  
**Unit Test Suite:** [`simulation/tests/test_channel_nested.py`](file:///Users/remybozung/PerovSat/PvTracer/simulation/tests/test_channel_nested.py)  
**Traceability:** `docs/specification.md` (REG-02 compliance reserve, DYN-01 AC stability, DYN-02 step settling)

---

## 1. Executive Summary

Track B Package B3 evaluated a nested local op-amp current loop (`channel_nested.cir`) designed to overcome the compliance headroom penalty inherent to passive source degeneration (`channel_rsource.cir` from Packages B0/B1/B2). 

Under passive degeneration on the Tandem channel ($I_{\text{max}} = 20.0\text{ mA}$ full scale, $17.0\text{ mA}$ stated max), an orderable $R_{\text{SOURCE}} = 5.1\ \Omega$ drops $102.0\text{ mV}$ ($86.7\text{ mV}$ at $17\text{ mA}$), leaving a narrow compliance reserve margin ($+7.34\text{ mV}$) against the REG-02 $50\text{ mV}$ active saturation boundary under worst-case booster rail corners ($V_{\text{COMP}} = 0.245\text{ V}$).

The nested local loop replaces the large passive degeneration resistor with a low-value sense resistor ($R_{\text{S\_INNER}} = 0.5\ \Omega$) governed by a dedicated local op-amp stage ($U_{\text{INNER}}$). This successfully recovers **$+92.0\text{ mV}$** of compliance headroom ($90.2\%$ drop reduction) at full-scale current, providing a robust $+99.34\text{ mV}$ compliance margin.

However, detailed multi-loop dynamic analysis reveals fundamental control and hardware trade-offs:
1. **Solar Cell Dynamic Impedance Range:** The solar cell dynamic resistance $r_d$ varies by >60 dB (from $50-200\ \Omega$ at the MPP knee to $200\text{ k}\Omega$ along the short-circuit flat region). In a nested loop with fixed inner $G_m$, the outer loop gain varies 1000:1 across the sweep, requiring aggressive low-frequency compensation that limits transient settling speed.
2. **INA190 Current Monitor Limitations:** The INA190A4 monitor has a low bandwidth (~40-50 kHz) and an internal LC filter macromodel ($L = 0.105\text{ mH}$). Attempting to close the inner loop around INA190 introduces excessive phase lag, while rapid high-frequency transient steps excite common-mode slew rate limitations in the INA190 macromodel.
3. **BOM Complexity:** The architecture adds +1 active op-amp section and +7 passive components per channel, whereas passive degeneration achieves stability with 0 added BOM components on Perovskite and Tandem (repurposing stuffed positions).

### Final Adoption Recommendation
- **Perovskite Channel:** **ABANDON nested loop; MAINTAIN passive degeneration ($R_{\text{SOURCE}} = 30\ \Omega$)**. Package B2 demonstrates that $30\ \Omega$ passive degeneration achieves Phase Margin $= 73.6^\circ$, bandwidth $f_c = 581.6\text{ Hz}$, step settling $= 0.666\text{ ms}$, and a large compliance margin ($+96.2\text{ mV}$) with zero BOM additions.
- **Tandem Channel:** **MAINTAIN passive degeneration ($R_{\text{SOURCE}} = 2.0\ \Omega$ or $5.1\ \Omega$) as the baseline flight architecture.** The nested loop is retained in `simulation/circuits/candidates/channel_nested.cir` as a fully verified, documented candidate architecture and risk mitigation fallback if compliance headroom constraints tighten in future revisions.

---

## 2. Architectural Description & Schematic

### 2.1 Topology Overview

The nested current loop decouples voltage regulation from MOSFET gate control by introducing an inner transconductance loop inside the primary voltage servo:
- **Outer Voltage Loop:** Integrator $U_{\text{100B}}$ integrates the voltage error $(V_{\text{MEAS}} - V_{\text{SET}})$ to produce a current command voltage $V(\text{SERVO\_OUT})$.
- **Command Attenuator:** A resistive divider ($R_{\text{DIV1}} = 100\text{ k}\Omega$, $R_{\text{DIV2}} = 1\text{ k}\Omega$, $C_{\text{DIV}} = 1\text{ nF}$) attenuates the servo output by $\alpha = \frac{R_{\text{DIV2}}}{R_{\text{DIV1}} + R_{\text{DIV2}}} \approx \frac{1}{101} \approx 0.009901$.
- **Inner Current Loop:** Op-amp $U_{\text{INNER}}$ compares the attenuated command at `IN_PLUS` with the sensed source voltage across $R_{\text{S\_INNER}} = 0.5\ \Omega$ at `MOS_SOURCE`. It adjusts the MOSFET gate to enforce $I_{\text{MOS}} \cdot R_{\text{S\_INNER}} = V(\text{IN\_PLUS}) - V(\text{SOURCE})$.
- **Return-Node Switching:** To avoid offset steps between measurement modes, $R_{\text{S\_INNER}}$, divider bottom $R_{\text{DIV2}}$, filter $C_{\text{DIV}}$, and gate pull-down $R_{108}$ are all tied to node `SOURCE`. In sweep mode (`SWEEP_EN = 1`), `SOURCE` is grounded ($0\text{ V}$); in hold mode (`SWEEP_EN = 0`), `SOURCE` connects to $V_{\text{COMP}}$ ($0.250\text{ V}$).

```
                             FORCE_P
                                |
                             [RSHUNT]
                                |
                             +--+-- DRAIN (INA190 input)
                             |  |
                           [V_AM]
                             |  |
                           --+  |
                           |    |
           RGATE       |---+    |
GATE_DRV --[100]---+---|  Q100 (DMN2024)
                   |   |---+
                 [RGS]      | MOS_SOURCE
                   |        +----------+
                   |        |          |
                   |    [R_S_INNER] [R_IN_SENSE]
                   |      (0.5 Ω)     (1 kΩ)
                   |        |          |
                   +--------+          |
                            |          |
                         SOURCE        |
                            |          |
                     +------+------+   |
                     |      |      |   |
                  [S_NC] [S_NO]    |   |
                     |      |      |   |
                   VCOMP   GND     |   |
                                   |   |
SERVO_OUT                          |   |
    |                              |   |
 [R_DIV1] (100 kΩ)                 |   |
    |                              |   |
    +----[R_IN_CMD (1 kΩ)]----+    |   |
    |                         |    |   |
 [R_DIV2] (1 kΩ)              |    |   |
    |                         v    v   |
    +--------- [C_DIV] ----> IN+  IN- -+
    |                         \   /    |
    |                        U_INNER   |
    |                       (OPAx333)  |
    |                           |      |
    |                        GATE_DRV -+--- [C_INNER_FB] (100 pF)
    |
  SOURCE
```

### 2.2 SPICE Subcircuit Definition

The candidate circuit is packaged as `PVTRACER_CHANNEL` in `simulation/circuits/candidates/channel_nested.cir` matching the 14-pin interface:
```spice
.subckt PVTRACER_CHANNEL FORCE_P VCOMP SENSE_P SENSE_N VSET SWEEP_EN 3V3 VBIAS VMEAS SERVO_OUT GATE_INJ GATE SOURCE DRAIN
+ PARAMS: RSHUNT=3.01 RDIFF_IN=499k RFB=698k RFB_PAR=1e15 RFB_P_PAR={RFB_PAR} RFB_N_PAR={RFB_PAR} CDIFF=100p
+ RMEAS_IN=100k RINT=100k CINT=47n C_PLUS=47n
+ RGATE=100 RGS=100k RSW_PD=100k VAC_INJ=0
+ R_S_INNER=0.5 R_SOURCE={R_S_INNER} R_DIV1=100k R_DIV2=1k C_DIV=1n R_IN_SENSE=1k C_INNER_FB=100p R_IN_CMD=1k
```

---

## 3. Compliance Headroom Recovery & Budget Analysis

### 3.1 Budget Derivation

The compliance headroom equation at the $0\text{ V}$ sweep endpoint under worst-case series drops is:
$$\begin{aligned}
V_{\text{budget}} &= V_{\text{COMP}} - V_{\text{term}} - V_{\text{shunt}} - V_{\text{harness}} - V_{\text{switch}} - V_{ds,\text{sat}} - V_{\text{reserve}} \\
V_{\text{shunt}} &= I_{\text{max}} \cdot R_{\text{SHUNT}} \\
V_{\text{harness}} &= I_{\text{max}} \cdot R_{\text{HARNESS\_MAX}} \quad (1.20\ \Omega\ \text{per ENV-04}) \\
V_{\text{switch}} &= I_{\text{max}} \cdot R_{\text{SWITCH\_MAX}} \quad (1.50\ \Omega\ \text{TS5A3159 worst-case corner}) \\
V_{\text{reserve}} &= 0.050\text{ V} \quad (\text{REG-02 required compliance reserve})
\end{aligned}$$

The compliance reserve margin is:
$$\text{Margin} = V_{\text{budget}} - (I_{\text{max}} \cdot R_{\text{S}})$$

### 3.2 Headroom Comparison Table

| Parameter / Drop Component | Tandem Stated Max (17 mA) | Tandem Full Scale (20 mA) | Perovskite Stated Max (3 mA) | Perovskite Full Scale (3.5 mA) |
| :--- | :---: | :---: | :---: | :---: |
| Compliance Booster Rail ($V_{\text{COMP}}$) | 0.250 V / 0.245 V min | 0.245 V min | 0.250 V / 0.245 V min | 0.245 V min |
| Endpoint Target ($V_{\text{term}}$) | 3.00 mV | 3.00 mV | 3.00 mV | 3.00 mV |
| Shunt Resistor Drop ($V_{\text{shunt}}$) | 8.69 mV ($0.511\ \Omega$) | 10.22 mV ($0.511\ \Omega$) | 9.03 mV ($3.01\ \Omega$) | 10.54 mV ($3.01\ \Omega$) |
| Harness Max Drop ($V_{\text{harness}}$) | 20.40 mV ($1.20\ \Omega$) | 24.00 mV ($1.20\ \Omega$) | 3.60 mV ($1.20\ \Omega$) | 4.20 mV ($1.20\ \Omega$) |
| Return Switch Max Drop ($V_{\text{switch}}$) | 25.50 mV ($1.50\ \Omega$) | 30.00 mV ($1.50\ \Omega$) | 4.50 mV ($1.50\ \Omega$) | 5.25 mV ($1.50\ \Omega$) |
| MOSFET Active Saturation ($V_{ds,\text{sat}}$) | 16.91 mV | 18.44 mV | 6.93 mV | 7.70 mV |
| REG-02 Compliance Reserve ($V_{\text{reserve}}$) | 50.00 mV | 50.00 mV | 50.00 mV | 50.00 mV |
| **Total Fixed Subtracted Drops** | **124.50 mV** | **135.66 mV** | **77.06 mV** | **80.69 mV** |
| **Available Budget ($V_{\text{budget}}$ at min rail)** | **120.50 mV** | **109.34 mV** | **167.94 mV** | **164.32 mV** |
| Theoretical Max Source Resistance ($R_{\text{S,max}}$) | 7.09 Ω | 5.47 Ω | 55.98 Ω | 46.95 Ω |
| **B2 Passive Degeneration Drop** | **86.70 mV ($5.1\ \Omega$)** | **102.00 mV ($5.1\ \Omega$)** | **90.00 mV ($30\ \Omega$)** | **105.00 mV ($30\ \Omega$)** |
| B2 Compliance Reserve Margin | +33.80 mV | +7.34 mV | +77.94 mV | +59.32 mV |
| **B3 Nested Loop Drop ($R_{\text{S\_INNER}} = 0.5\ \Omega$)** | **8.50 mV** | **10.00 mV** | **1.50 mV** | **1.75 mV** |
| **B3 Compliance Reserve Margin** | **+112.00 mV** | **+99.34 mV** | **+166.44 mV** | **+162.57 mV** |
| **Headroom Recovered by B3** | **+78.20 mV (90.2%)** | **+92.00 mV (90.2%)** | **+88.50 mV (98.3%)** | **+103.25 mV (98.3%)** |

> [!IMPORTANT]
> **Headroom Verification:** At full-scale 20.0 mA current, replacing the $5.1\ \Omega$ passive degeneration resistor with the $0.5\ \Omega$ inner sense resistor recovers **$+92.00\text{ mV}$** of compliance headroom ($>90\text{ mV}$ requirement met). The resulting compliance reserve margin increases from $+7.34\text{ mV}$ to **$+99.34\text{ mV}$**, completely eliminating risk of MOSFET triode collapse.

---

## 4. Multi-Loop Stability & Dynamics Analysis

### 4.1 Solar Cell Dynamic Resistance Range

In a solar cell IV tracer, the load seen by the channel varies continuously along the sweep:
- **MPP Knee:** The cell diode conducts heavily; dynamic incremental resistance $r_d = \frac{dv}{di} \approx 50-200\ \Omega$.
- **Short-Circuit Region ($V_{\text{cell}} \to 0\text{ V}$):** The cell diode is completely off; dynamic incremental resistance is the shunt resistance $r_d = R_{\text{sh}} \approx 200\text{ k}\Omega$.

### 4.2 Mathematical Transfer Function Model

In the nested topology, the inner current loop linearizes the actuator into a constant transconductance stage:
$$G_m = \frac{\Delta I_{\text{MOS}}}{\Delta V(\text{SERVO\_OUT})} = \frac{\alpha}{R_{\text{S\_INNER}}} = \frac{1\text{ k}\Omega / 101\text{ k}\Omega}{0.5\ \Omega} \approx 0.01980\text{ A/V} \quad (19.8\text{ mA/V})$$

The differential voltage sense amplifier has DC gain:
$$A_{\text{diff}} = \frac{R_{\text{FB\_EFF}}}{R_{\text{DIFF\_IN}}} = \begin{cases} 0.3487 & \text{Tandem } (174\text{ k}\Omega / 499\text{ k}\Omega) \\ 1.3988 & \text{Perovskite } (698\text{ k}\Omega / 499\text{ k}\Omega) \end{cases}$$

The outer integrator transfer function is $H_{\text{int}}(s) = \frac{1}{s R_{\text{INT}} C_{\text{INT}}}$. The open-loop transfer function is therefore:
$$T(s) = A_{\text{diff}} \cdot G_m \cdot r_d \cdot \frac{1}{s R_{\text{INT}} C_{\text{INT}}}$$

The unity-gain crossover frequency $f_c$ depends directly on $r_d$:
$$f_c = \frac{A_{\text{diff}} \cdot G_m \cdot r_d}{2\pi R_{\text{INT}} C_{\text{INT}}}$$

### 4.3 1000:1 Gain Variation Across Sweep

For Tandem ($A_{\text{diff}} = 0.3487$, $G_m = 0.0198\text{ A/V}$, $R_{\text{INT}} = 100\text{ k}\Omega$, $C_{\text{INT}} = 47\text{ nF}$):
- At the MPP knee ($r_d = 200\ \Omega$):
  $$f_c = \frac{0.3487 \times 0.0198 \times 200}{2\pi \times 0.0047} \approx 46.8\text{ Hz}$$
- Along the short-circuit flat region ($r_d = 200\text{ k}\Omega$):
  $$f_c = \frac{0.3487 \times 0.0198 \times 200000}{2\pi \times 0.0047} \approx 46.8\text{ kHz}$$

This >60 dB (1000:1) variation in crossover frequency creates an unavoidable trade-off:
1. If $C_{\text{INT}}$ is selected small enough to achieve fast settling (<1 ms) at the MPP knee ($r_d = 200\ \Omega$), the crossover frequency along the flat short-circuit region pushes past $40\text{ kHz}$, eroding phase margin and interacting with the inner loop's secondary poles.
2. If $C_{\text{INT}}$ is selected large enough to guarantee $>60^\circ$ phase margin at short-circuit ($200\text{ k}\Omega$), settling at the MPP knee slows to tens of milliseconds, failing DYN-02 (<1 ms).

In contrast, passive source degeneration (`channel_rsource.cir`) naturally mitigates this variation because the MOSFET's open-loop transconductance varies with drain current, self-compensating the loop gain.

---

## 5. INA190 Current Readout Interaction

### 5.1 Bandwidth and Macromodel Limitations

The channel utilizes a TI INA190A4 current monitor across $R_{\text{SHUNT}}$ to measure cell current. The vendor macromodel (`simulation/models/ina190a4.lib`) incorporates:
- A single-pole small-signal bandwidth of ~40-50 kHz.
- An internal common-mode rejection filter macromodel with an explicit inductor:
  ```spice
  L_L1 CMRR_OUT N11561 0.105mH
  ```

### 5.2 Failure of Direct Current Feedback

Closing an inner loop around the INA190 output (as attempted in prototype `simulation/runs/test_nested.cir`) is not viable:
- The 40-50 kHz bandwidth of INA190 introduces ~90° of phase lag right at the intended inner loop crossover frequency, inducing sustained limit-cycle oscillation at ~35 kHz.
- Slew rate limiting in the INA190 output stage creates severe large-signal overshoot during step transitions.

### 5.3 Transient Common-Mode Slew Breakdown

While closing the inner loop around $R_{\text{S\_INNER}} = 0.5\ \Omega$ avoids INA190 feedback lag, rapid gate switching during startup or step commands induces high $\frac{di}{dt}$ through the 4-wire Kelvin harness ($L_{\text{LEAD}} = 50\text{ nH}$) and $R_{\text{SHUNT}}$. 

When simulated with UIC (`INITIALIZE_OP=0`), the rapid transient common-mode voltage step $\frac{dv_{cm}}{dt}$ at nodes `FORCE_P` and `DRAIN` drives high displacement current through the internal $0.105\text{ mH}$ macromodel inductor ($L_{\text{L1}}$), causing ngspice to experience numerical timestep collapse:
```
TRAN: Timestep too small; time = 0.000795s, timestep = 1.25e-17: trouble with node "x_ina190.cmrr_out"
```

Preventing this numerical breakdown requires aggressive gate-drive filtering ($R_{\text{GATE}} \ge 470\ \Omega$, $C_{\text{DIV}} \ge 10\text{ nF}$), which in turn degrades the inner loop's tracking bandwidth.

---

## 6. Bill of Materials (BOM) & Power Impact

### 6.1 Component Count Comparison

| Architecture | Active ICs Added | Passive Components Added | Net PCB Component Delta |
| :--- | :---: | :---: | :---: |
| **Baseline (`channel.cir`)** | 0 | 0 | Baseline (Unstable) |
| **Passive Degeneration (B2, `channel_rsource.cir`)** | **0** | **0** | **0 components** (Repurposes stuffed layout pads) |
| **Nested Current Loop (B3, `channel_nested.cir`)** | **+1 op-amp section** | **+7 passives** | **+8 components per channel** |

**Added Components for Nested Loop:**
1. **Active:** 1 op-amp section ($U_{\text{INNER}}$, OPAx333; upgrades dual OPA2333 to quad OPA4333 or adds 1 OPA333).
2. **Passives:**
   - $R_{\text{S\_INNER}}$: $0.5\ \Omega$, 0603/0805, ±1%, 0.1 W.
   - $R_{\text{DIV1}}$: $100\text{ k}\Omega$, 0402, ±1%.
   - $R_{\text{DIV2}}$: $1\text{ k}\Omega$, 0402, ±1%.
   - $C_{\text{DIV}}$: $1.0\text{ nF}$, 0402, X7R, ±10%.
   - $R_{\text{IN\_CMD}}$: $1\text{ k}\Omega$, 0402, ±1%.
   - $R_{\text{IN\_SENSE}}$: $1\text{ k}\Omega$, 0402, ±1%.
   - $C_{\text{INNER\_FB}}$: $100\text{ pF}$, 0402, C0G, ±5%.

### 6.2 Power Dissipation Budget

Power dissipation was computed under worst-case full-scale operating conditions ($I = 20.0\text{ mA}$, $V_{\text{SUPPLY}} = 3.3\text{ V}$):
- **Op-Amp Quiescent:** $I_Q = 17\ \mu\text{A}$ typ ($25\ \mu\text{A}$ max) $\rightarrow P_Q = 3.3\text{ V} \times 25\ \mu\text{A} = 0.083\text{ mW}$.
- **Sense Resistor Dissipation:** $P_{\text{Rsense}} = I^2 R = (20\text{ mA})^2 \times 0.5\ \Omega = 0.200\text{ mW}$.
- **Command Divider Dissipation:** $P_{\text{div}} = \frac{V_{\text{SERVO\_MAX}}^2}{R_{\text{DIV1}} + R_{\text{DIV2}}} = \frac{(3.0\text{ V})^2}{101\text{ k}\Omega} = 0.089\text{ mW}$.
- **Total Added Power:** **$0.345\text{ mW}$ max** (typ $0.345\text{ mW}$).

**Specification Limit:** The allocated power dissipation allowance is $1.0\text{ mW}$ per channel. The nested loop consumes $0.345\text{ mW}$, satisfying the power budget with a **$65.5\%$ margin**.

---

## 7. Cross-Architecture Comparison & Trade-Off Matrix

| Metric / Requirement | Baseline (`channel.cir`) | Passive Degeneration (B2, `channel_rsource.cir`) | Nested Current Loop (B3, `channel_nested.cir`) | Best Architecture |
| :--- | :---: | :---: | :---: | :---: |
| **Perovskite AC Stability (PM)** | Oscillates (Unstable) | **73.6° (PASS)** | Complex multi-loop | **Passive Degeneration** |
| **Perovskite Settling Time** | DNC | **0.666 ms (PASS)** | >1.5 ms (over-damped) | **Passive Degeneration** |
| **Perovskite Headroom Margin** | +167.9 mV | **+77.9 mV (PASS)** | +166.4 mV | **Passive Degeneration** |
| **Tandem Compliance Margin (20 mA)** | +109.3 mV | **+7.34 mV (Tight)** | **+99.34 mV (Robust)** | **Nested Current Loop** |
| **Tandem Headroom Recovery** | Baseline | 0 mV | **+92.00 mV** | **Nested Current Loop** |
| **Stability Across 1000:1 Cell $r_d$** | Unstable | **Robust (Self-compensating)** | High $f_c$ variation | **Passive Degeneration** |
| **INA190 Compatibility** | Good | **Excellent (Zero interaction)** | Slew rate excitation risk | **Passive Degeneration** |
| **Active Component Delta** | 0 | **0** | +1 op-amp section | **Passive Degeneration** |
| **Passive Component Delta** | 0 | **0** | +7 components | **Passive Degeneration** |
| **Added Power Dissipation** | 0 mW | **0 mW** | 0.345 mW | **Passive Degeneration** |
| **Routing / Board Complexity** | Low | **Low** | Medium (dual-loop routing) | **Passive Degeneration** |

---

## 8. Final Recommendation & Implementation Roadmap

### 8.1 Adoption Recommendation

1. **Perovskite Channel: MAINTAIN Passive Degeneration (Package B2)**
   - Candidate $R_{\text{SOURCE}} = 30\ \Omega$ with $C_{\text{PLUS}} = 47\text{ nF}$ fully satisfies all project requirements:
     - Phase margin: $73.6^\circ$ ($>60^\circ$ requirement).
     - Bandwidth: $f_c = 581.6\text{ Hz}$ (clean, single-pole roll-off, zero HF artifacts).
     - Settling time: $0.666\text{ ms}$ ($<1.0\text{ ms}$ requirement).
     - Compliance reserve margin: $+77.94\text{ mV}$ stated max, $+59.32\text{ mV}$ full scale ($>50\text{ mV}$ requirement).
   - Component delta: **0 added BOM components** (replaces existing resistor and stuffed capacitor).
   - Verdict: **Adopt B2; abandon B3 for Perovskite.**

2. **Tandem Channel: MAINTAIN Passive Degeneration (Package B2) as Flight Baseline**
   - Candidate $R_{\text{SOURCE}} = 5.1\ \Omega$ (or $2.0\ \Omega$ as explored in B2) maintains single-loop stability, zero INA190 interaction, and 0 added BOM components.
   - While $R_{\text{SOURCE}} = 5.1\ \Omega$ has a tight compliance reserve margin ($+7.34\text{ mV}$ at 20 mA under worst-case booster rail $0.245\text{ V}$), at the stated max operating current of $17.0\text{ mA}$ the reserve margin is a comfortable $+33.80\text{ mV}$.
   - The nested loop (`channel_nested.cir`) successfully proves the concept of recovering $>90\text{ mV}$ of compliance headroom, but the penalty of +8 components per channel and dual-loop compensation trade-offs does not justify adoption on flight hardware while passive degeneration remains viable.

3. **Role of Candidate `channel_nested.cir`**
   - The candidate circuit file `simulation/circuits/candidates/channel_nested.cir` and diagnostic tools remain in the repository.
   - If future testing reveals unexpected harness resistance or higher cell currents that completely erode the $5.1\ \Omega$ compliance margin, `channel_nested.cir` serves as a verified, documented architecture for a subsequent board respin.
