> **Superseded on 19 October 2026.** The cell currents in this Rev 3 plan (75–350 mA) are not the cells being flown. Perovskite cells here are 3 mA, silicon 8.5 mA, and the tandem is 5.2 V at 17 mA. Use [PvTracerPlanRev4.md](PvTracerPlanRev4.md) and [cell-ranges.json](cell-ranges.json). This text stays so the October review still points at the document it reviewed.

# **CubeSat 8-Channel Photovoltaic IV Tracer & Active $P_{MAX}$ Hold Payload**

**Hardware Architecture, Design Rationale, & Pre-Fabrication Verification Specification (Rev 3)**

## **1. System Overview & Core Objectives**

This payload board characterizes **8 heterogeneous photovoltaic (PV) cells** in Low Earth Orbit (LEO)—specifically **4x $0.5\text{ in}^2$ ($3.23\text{ cm}^2$) Perovskite pixels**, **2x unmasked Silicon cells**, and **2x unmasked $2 \times 1\text{ in}$ ($12.9\text{ cm}^2$) Tandem cells**—by performing rapid current-voltage (IV) sweeps from **$\le -0.050\text{V}$ (reverse bias through true $0.000\text{V}$ $I_{SC}$) to $\ge +2.250\text{V}$** (expandable to $+4.50\text{V}$ on Tandem channels) while maintaining all non-sweeping cells at their respective Maximum Power Point voltage ($V_{MPP}$) continuously in hardware.

### **Core Architectural Decisions (Context for Future Iteration)**

> 1. **No Dedicated Payload Microcontroller:** The board is driven directly by the CubeSat’s main On-Board Computer (**Raspberry Pi Pico 2 / RP2350**) over a **10-pin SPI + GPIO interface**.
>    * *Why:* Eliminates a second firmware codebase, removes an entire MCU/flash/crystal radiation failure domain, and saves $2–5\text{ mW}$ of idle power. The RP2350's dual cores and Programmable I/O (PIO) state machines execute microsecond-accurate sweep timing directly.
> 2. **Per-Channel Active Analog Loads (8x) vs. Shared Multiplexed Load (1x):** Each cell has its own dedicated op-amp control loop, thermally enhanced N-channel MOSFET sink, and high-side shunt resistor. Only the buffered, low-current measurement outputs are multiplexed into the shared dual-channel SAR ADC.
>    * *Why:* Multiplexing raw solar cells into a single shared load forces the 7 unselected cells to open-circuit ($V_{OC}$), which degrades perovskite cells and triggers ionic hysteresis. Furthermore, running solar cell current through analog multiplexer switches on the measurement path introduces switch resistance ($R_{ON}$) distortion and inter-channel leakage.
> 3. **Autonomous Hardware $P_{MAX}$ Hold with Zero-Bus-Current Circulation:** An 8-channel DAC holds the target voltage for each cell’s op-amp control loop in internal registers, while non-sweeping channels return their photocurrent directly to their own negative terminal (`FORCE-`).
>    * *Why:* Once the OBC writes $V_{MPP} + V_{pedestal}$ to a DAC channel at the end of a sweep, the analog loop pins that cell at $V_{MPP}$ indefinitely with zero SPI bus activity, zero OBC CPU overhead, and **zero solar cell current flowing through the board's $+3.3\text{V}$ power supply** ($I_{idle} \approx 4.2\text{ mA} / 14\text{ mW}$).
> 4. **Unified $+0.250\text{V}$ Kelvin Virtual-Ground Pedestal with Decoder-Gated Sub-Zero Return:** Both `Solar Cell (-)` (`FORCE-`) and the current-sense amplifier zero-current reference (`INA190 REF`) share a single Kelvin-regulated **$+0.250\text{V}$ pedestal (`V_PEDESTAL`)**. During an active sweep on Channel $N$, a 3-to-8 decoder switches **only Channel $N$'s MOSFET Source** to $0.000\text{V}$ (`GND`) via a $0.35\text{ }\Omega$ high-current SPDT switch (`TS5A23159`).
>    * *Why:* This gives the sweeping channel $250\text{ mV}$ of negative compliance below `FORCE-`, allowing a single-supply ($0\text{V}$ to $+3.3\text{V}$) board with a unipolar $0–2.500\text{V}$ DAC and ADC to sweep every cell—including a $350\text{ mA}$ Tandem cell—cleanly through **$0.000\text{V}$ ($I_{SC}$) down to $-0.050\text{V}$** without negative charge pumps.
> 5. **Identical PCB Channel Layout with Per-Group Passive Scaling:** All 8 channels use the exact same PCB layout and IC footprints, tuned for the 3 cell types solely via populated passive values ($R_{shunt}$ and optional divider resistor $R_{div}$).

---

## **2. Detailed Circuit Architecture & Component Rationale**

```mermaid
flowchart TB
    subgraph CELL["Solar Cell N (4-Wire Kelvin Interface — Floating Coupon)"]
        C_POS["FORCE+ (Current Out)"]
        C_SPOS["SENSE+ (Kelvin V+)"]
        C_NEG["FORCE- (Current Return)"]
        C_SNEG["SENSE- (Kelvin V-)"]
    end

    subgraph CH["Per-Channel Isolated Analog Block (Replicated 8x: CH1 .. CH8)"]
        R_SHUNT["R_shunt (0805, 0.1%, 25 ppm/°C)\nCh1-4: 0.10 Ω | Ch5-6: 0.05 Ω | Ch7-8: 0.03 Ω"]
        INA["INA190A4 Current Sense Amp (G = 200 V/V)\nREF tied to shared +0.250V V_PEDESTAL"]
        R_PROT["R_prot (10 kΩ, 0.1%) + Optional R_div (DNP / 10 kΩ)"]
        V_BUF["Unity-Gain V_Buffer (1/4 OPA4310)\nTrue Fail-Safe Input (No Upper ESD Diode)"]
        
        R_IN["R_in (1 kΩ)"]
        R_FB["R_fb (10 kΩ)"]
        C_P["C_p (DNP / 22 pF HF Filter)"]
        C_COMP["C_comp (2.2 nF C0G)"]
        OP_CTRL["Control Op-Amp (1/4 OPA4310)\n(+) from V_BUF/SENSE+ | (-) from DAC"]
        R_GATE["R_gate (47 Ω)"]
        MOS["N-MOSFET Sink (DMN2024UFDF)\nDFN3333-8 (R_DS(on) = 12 mΩ, Thermal Pad)"]
        SW_RET["High-Current SPDT Return Switch (1/2 TS5A23159, 0.35 Ω)\nHold (NC): FORCE- (+0.250V) | Sweep (NO): GND (0.000V)"]
    end

    subgraph PED["Unified Reference & +0.250V Kelvin Pedestal Block (1x Dual OPA2310)"]
        VREF_BUF["2.500V VREF Buffer (1/2 OPA2310 + 1 Ω + 10 µF)"]
        PED_BUF["+0.250V Pedestal Amp (1/2 OPA2310 + ZXTN25012EZ NPN Booster)\nKelvin Feedback from SENSE- | 4.7 Ω Collector Limit"]
        DEC["SN74LVC138A 3-to-8 Sweep Return Decoder\nEnabled only when MUX_A3 = 0"]
    end

    subgraph SHARED["Shared Readout, Control & Radiation Protection Block (1x)"]
        EFUSE["TPS25947 Latchup eFuse\n(150 mA CMOS Rail / 450 mA Sweep Pulse)"]
        IOFF["SN74LVC244A 20-Pin Octal I_off Isolation Buffer\n(8 Outbound Lines) + 330 Ω on MISO + 33 Ω Damping"]
        DAC["8-Ch 16-Bit DAC (AD5686R)\nInternal 2.500V, 2 ppm/°C Reference"]
        MUX_V["Voltage 16:1 Mux (TMUX1116 #1)\nCh1-8: V_cell | Ch9: GND | Ch10: 1.25V | Ch11: SENSE-"]
        MUX_I["Current 16:1 Mux (TMUX1116 #2)\nCh1-8: I_cell | Ch9: GND | Ch10: 1.25V | Ch11: SENSE-"]
        ADC["Dual-Ch 16-Bit Simultaneous SAR ADC (ADS8353)\nSingle-SDO Mode via CFR 0x8400"]
    end

    OBC["CubeSat OBC (RP2350 / Pico 2)\n10-Pin SPI + MUX_A0..A3 + PWR_EN"]

    %% Power & Digital Connections
    OBC ===|"9 Digital Lines"| IOFF
    OBC -->|"3.3V_BUS + PAYLOAD_PWR_EN"| EFUSE
    EFUSE -->|"3.3V_PAYLOAD"| SHARED
    EFUSE -->|"3.3V_PAYLOAD"| PED
    EFUSE -->|"3.3V_PAYLOAD"| CH
    IOFF -->|"SPI (SCK, MOSI, CS_DAC)"| DAC
    IOFF -->|"SPI (SCK, MOSI, MISO, CS_ADC)"| ADC
    IOFF -->|"MUX_A0..A3"| MUX_V
    IOFF -->|"MUX_A0..A3"| MUX_I
    IOFF -->|"MUX_A0..A3"| DEC

    %% Reference & Unified Pedestal Connections
    DAC -->|"2.500V REFOUT"| VREF_BUF
    VREF_BUF -->|"Buffered 2.500V"| ADC
    VREF_BUF -->|"10:1 Divider (+0.250V)"| PED_BUF
    PED_BUF -->|"FORCE- (+0.250V)"| C_NEG
    PED_BUF -->|"V_PEDESTAL (+0.250V)"| INA
    C_SNEG -->|"100 Ω Kelvin Merge"| PED_BUF
    C_SNEG -->|"Cal Ch 11"| MUX_V
    C_SNEG -->|"Cal Ch 11"| MUX_I

    %% Per-Channel Signal Flow
    C_POS --> R_SHUNT
    R_SHUNT -->|"4-Wire Kelvin Tap"| INA
    R_SHUNT -->|"Drain"| MOS
    INA -->|"I_cell_ChN"| MUX_I
    C_SPOS --> R_PROT --> V_BUF -->|"V_cell_ChN"| MUX_V
    
    %% Control Loop Connections
    DAC -->|"V_target_ChN"| R_IN -->|"(-) Input"| OP_CTRL
    V_BUF --> R_FB -->|" (+) Input"| OP_CTRL
    R_FB --- C_P
    OP_CTRL --- C_COMP --- R_IN
    OP_CTRL --> R_GATE -->|"Gate"| MOS
    MOS -->|"Source"| SW_RET
    DEC -->|"Active Ch Select"| SW_RET
    SW_RET -->|"Hold (7x Ch): FORCE- (+0.250V)"| C_NEG
    SW_RET -->|"Sweep (1x Ch): System GND (0.000V)"| EFUSE

    %% Readout to ADC
    MUX_V -->|"AIN_A (RC Filter: 100 Ω + 1 nF C0G)"| ADC
    MUX_I -->|"AIN_B (RC Filter: 100 Ω + 1 nF C0G)"| ADC
```

---

### **Block A: Per-Channel Constant-Voltage Sink (Replicated 8x)**

Each channel forms a closed-loop analog voltage regulator that forces the solar cell's positive Kelvin sense voltage to match the target set by that channel's DAC (`V_target = V_cell_desired + V_PEDESTAL`).

* **Control Op-Amp (`OPA4310` — Quad Micropower CMOS Op-Amp with True Fail-Safe Inputs):**
  * **Wiring (Configured for Inverting Common-Source N-MOSFET Stage):**
    * **Inverting input (`-`):** Connects to the DAC output channel (`V_target`) via input resistor $R_{in}$ ($1\text{ k}\Omega$).
    * **Non-inverting input (`+`):** Connects to the output of `V_BUF` (or directly to `SENSE+` via $R_{fb} = 10\text{ k}\Omega$), with an optional high-frequency noise filter footprint $C_p$ (`DNP` or $\le 22\text{ pF}$) from `+` to `GND`.
    * **Output:** Drives the N-MOSFET Gate through $R_{gate}$ ($47\text{ }\Omega$), with feedback capacitor $C_{comp}$ ($2.2\text{ nF}$ C0G) connected directly from the op-amp output pin back to its inverting (`-`) input pin.
  * **Why the Polarity is Wired This Way:** Because the N-MOSFET operates as an inverting common-source stage (raising Gate voltage pulls the Drain/`SENSE+` voltage **down**), connecting the cell sense signal to `+` and `V_target` to `-` provides true negative DC feedback. If `SENSE+` rises above `V_target`, the op-amp output slews **high**, turning the N-MOSFET on harder to sink more current until $V(\text{SENSE+}) = V_{target}$.
  * **Why `OPA4310` (Instead of `OPA4322`):**
    1. **True Fail-Safe Inputs (`REQ-SPACE-02`):** Per Texas Instruments Application Note *SLVAEX7*, `OPA4310` has **no upper ESD diode from its inputs to $V_{DD}$** (inputs are rated to $6.0\text{V}$ when $V_{DD} = 0\text{V}$). If an op-amp with upper ESD diodes (`OPA4322` / `TLV9064`) were used, the 8 illuminated solar cells ($V_{OC} \approx 1.0–2.8\text{V}$) would back-power the unpowered $3.3\text{V}$ payload rail during a radiation latchup reset.
    2. **9x Lower Power (`REQ-ELEC-05`):** `OPA4310` draws only $165\text{ }\mu\text{A}$/channel ($2.64\text{ mA}$ total across all 16 per-channel op-amps), compared to $1.5\text{ mA}$/channel ($24\text{ mA}$ total) for `OPA4322`.
* **Thermally Enhanced Pass MOSFET (`DMN2024UFDF` or `AON7400A` — DFN3333-8 Logic-Level N-MOSFET):**
  * **Wiring:** Drain connects to the low side of $R_{shunt}$; Source connects to the channel's `TS5A23159` SPDT return switch; Gate connects to $R_{gate}$. Exposed bottom thermal pad is soldered to a copper pad with 6 thermal vias to the internal `GND` plane (`REQ-SPACE-01`).
  * **Why DFN3333-8 Instead of SOT-23:** The unmasked $2 \times 1\text{ in}$ ($12.9\text{ cm}^2$) Tandem cells produce up to $P_{MAX} \approx 450\text{ mW}$ continuously in AM0 sunlight. A tiny SOT-23 MOSFET would overheat in a vacuum; a $3.3 \times 3.3\text{ mm}$ DFN3333 package with thermal vias conducts $450\text{ mW}$ into the PCB ground plane with $<6^\circ\text{C}$ junction temperature rise, while providing an ultra-low $R_{DS(on)} = 12\text{ m}\Omega$ ($V_{GS(th)} \approx 0.8\text{V}$).
* **Type-I / Dominant-Pole Compensation Network ($R_{gate} = 47\text{ }\Omega$, $R_{in} = 1\text{ k}\Omega$, $C_{comp} = 2.2\text{ nF}$, $R_{fb} = 10\text{ k}\Omega$, $C_p = \text{DNP}$):**
  * **Why $C_p$ Must Remain `DNP` (or $\le 22\text{ pF}$):** The local feedback path ($R_{in}, C_{comp}$) gives the op-amp a transfer function of $H(s) = 1 + \frac{1}{s R_{in} C_{comp}}$, which acts as a high-gain integrator at DC (zero steady-state error) and flattens to $0^\circ$-phase-lag unity gain above $f_z = \frac{1}{2\pi R_{in} C_{comp}} \approx 72\text{ kHz}$ to stabilize the capacitive solar cell load ($1\text{ nF}$ to $10\text{ }\mu\text{F}$). Populating $C_p$ equal to $C_{comp}$ on the `+` input cancels that stabilizing zero and turns the op-amp into a pure $-90^\circ$ integrator driving a $-90^\circ$ capacitive cell ($180^\circ$ phase lag = oscillation). Keep the 0603 pad for $C_p$ on the PCB (`DNP` by default, or $22\text{ pF}$ for $>700\text{ kHz}$ EMI filtering).

---

### **Block B: Unified $+0.250\text{V}$ Kelvin Pedestal & High-Current Sub-Zero Return Switch (1x Shared)**

* **Unified $+0.250\text{V}$ Pedestal Buffer with NPN Booster (`1/2 OPA2310` + `ZXTN25012EZ` NPN Pass Transistor):**
  * **Wiring:** A precision thin-film divider ($22.5\text{ k}\Omega$ / $2.5\text{ k}\Omega$, $\pm 0.1\%$, $\le 10\text{ ppm/}^\circ\text{C}$) taps $+0.250\text{V}$ from the buffered $2.500\text{V}$ reference into the `+` input of `1/2 OPA2310`. To handle up to $350\text{ mA}$ during an active sweep of the large $2 \times 1\text{ in}$ Tandem cell without stressing the op-amp, the `OPA2310` output drives the base of a low-$V_{CE(sat)}$ NPN transistor (`ZXTN25012EZ` or `2SCR542P`). The NPN collector connects to `3.3V_PAYLOAD` through a **$4.7\text{ }\Omega$ current-limiting power resistor ($0805$)** (with a local $47\text{ }\mu\text{F}$ X7R ceramic decoupler), and the NPN emitter drives the shared `FORCE-` return bus (`Solar Cell (-)`), damped by a $10\text{ }\mu\text{F}$ X7R capacitor to `GND` and a $1\text{ k}\Omega$ minimum-load bleed resistor to `GND`. The op-amp's `-` feedback pin takes Kelvin feedback from the merged `SENSE-` bus (with a local $100\text{ pF}$ Miller compensation capacitor from op-amp output to `-`).
  * **Why Unified $+0.250\text{V}$ for Both `FORCE-` and `INA190 REF`:**
    1. **True Sub-Zero Cell Sweeps ($\le -0.050\text{V}$):** Holding `SENSE-` at $+0.250\text{V}$ means that when the DAC commands $+0.200\text{V}$ on `SENSE+`, the true differential voltage across the solar cell is $0.200\text{V} - 0.250\text{V} = \mathbf{-0.050\text{V}}$, and $0.000\text{V}$ ($I_{SC}$) occurs at $V_{DAC} = +0.250\text{V}$.
    2. **Deletes the Separate $+0.050\text{V}$ Buffer:** Connecting all eight `INA190` `REF` pins to this same $+0.250\text{V}$ pedestal places $I_{cell} = 0.000\text{ A}$ cleanly at $+0.250\text{V}$ (avoiding rail saturation near $V_{OC}$ and even allowing up to $-5\text{ mA}$ of reverse/dark current measurement), while fitting both `VREF_BUF` and `PED_BUF` inside a single 8-pin `OPA2310`.
    3. **Floating Cell Requirement & Kelvin Merge:** All 8 solar cells must be wired as electrically isolated floating coupons (never grounded to the CubeSat chassis externally). Each cell's `SENSE-` pin connects through a $100\text{ }\Omega$ resistor into the shared `SENSE-` Kelvin node so cable drops on the actively sweeping channel cannot induce circulating currents in the sense leads of the 7 holding channels.
* **Decoder-Gated High-Current SPDT Return Switch (`SN74LVC138A` 3-to-8 Decoder + 4x Dual `TS5A23159` $0.35\text{ }\Omega$ SPDT Switches):**
  * **Wiring:** Each channel's N-MOSFET Source routes through one SPDT switch of a `TS5A23159` ($R_{ON} = 0.35\text{ }\Omega$, continuous current rating $= 400\text{ mA}$). The Normally-Closed (`NC`) throw ties directly to `FORCE-` ($+0.250\text{V}$), and the Normally-Open (`NO`) throw ties to `System Analog GND` ($0.000\text{V}$). The 8 switch control pins are driven by an `SN74LVC138A` 3-to-8 decoder connected to `MUX_A0..A2`, with `MUX_A3` wired to the active-low enable (`G2A`).
  * **Why `TS5A23159` ($0.35\text{ }\Omega$) Replaces `TMUX1134` ($2.0\text{ }\Omega$):**
    * At the Tandem cell's maximum $350\text{ mA}$ sweep current ($1.25 \times I_{SC(AM0)}$), a $2.0\ \Omega$ switch would drop $700\text{ mV}$—exceeding the $250\text{ mV}$ pedestal and preventing the circuit from reaching $0.000\text{V}$.
    * With `TS5A23159` ($0.35\text{ }\Omega$), `DMN2024UFDF` ($0.012\text{ }\Omega$), and $R_{shunt}$ ($0.03\text{ }\Omega$), total series resistance at $350\text{ mA}$ is $0.392\text{ }\Omega$, dropping only **$137\text{ mV}$** at $350\text{ mA}$ (and only **$46\text{ mV}$** on the $100\text{ mA}$ Perovskite channels). Because the pedestal provides $250\text{ mV}$ of negative headroom, every channel pulls its cell cleanly below **$-0.100\text{V}$** at full AM0 short-circuit current (`REQ-ELEC-01`).
  * **Mandatory Zero-Current Switching Sequence (Firmware Rule):** Because switching the MOSFET Source between $+0.250\text{V}$ and $0.000\text{V}$ under load causes a $250\text{ mV}$ $V_{GS}$ step, the OBC **must** command Channel $N$'s DAC to $V_{OC}$ ($I_{cell} = 0\text{ mA}$) *before* toggling `MUX_A3` to engage or disengage the `GND` sweep return.

---

### **Block C: Heterogeneous Cell Scaling & Simultaneous Multiplexed Readout Bus**

* **Per-Channel Current Scaling (`INA190A4`, $G = 200\text{ V/V}$ + Tailored `0805` $R_{shunt}$ per Cell Type):**
  * **Wiring:** All 8 channels use the exact same **`INA190A4` ($G = 200\text{ V/V}$)** current-sense amplifier with its `REF` pin tied to the $+0.250\text{V}$ pedestal (`V_PEDESTAL`). $R_{shunt}$ ($\pm 0.1\%$, $\le 25\text{ ppm/}^\circ\text{C}$, `0805` package) is populated per channel group so that $1.25 \times I_{SC(AM0)}$ produces a $\sim 10\text{ mV}$ drop across $R_{shunt}$ ($V_{OUT} = 0.250\text{V} + 200 \times I_{cell} R_{shunt} \approx 2.250\text{V}$ into the $2.500\text{V}$ ADC):

| Channel Group | Cell Chemistry & Unmasked/Pixel Area | Nominal AM0 $I_{SC}$ | Full-Scale Design Range ($1.25 \times I_{SC}$) | Populated $R_{shunt}$ (`0805`, $0.1\%$, $25\text{ ppm}$) | Populated $R_{div}$ (Voltage Scale) | 16-Bit Current Resolution ($1\text{ LSB}$) | Max Shunt Drop at Full Scale |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Ch 1–4** | 4x Perovskite ($0.5\text{ in}^2 / 3.23\text{ cm}^2$ active pixel) | $\sim 75\text{ mA}$ | **$100\text{ mA}$** | **$0.100\text{ }\Omega$** | `DNP` ($1:1$, up to $2.25\text{V}$) | **$1.9\text{ }\mu\text{A}$** | $10.0\text{ mV}$ |
| **Ch 5–6** | 2x Silicon ($0.5–1.0\text{ in}^2$ unmasked) | $\sim 140\text{ mA}$ | **$200\text{ mA}$** | **$0.050\text{ }\Omega$** | `DNP` ($1:1$, up to $2.25\text{V}$) | **$3.8\text{ }\mu\text{A}$** | $10.0\text{ mV}$ |
| **Ch 7–8** | 2x Tandem ($2 \times 1\text{ in} / 12.9\text{ cm}^2$ unmasked) | $\sim 260\text{ mA}$ | **$350\text{ mA}$** | **$0.030\text{ }\Omega$** | `DNP` ($1:1$ for 2J $\le 2.2\text{V}$) or **$10.0\text{ k}\Omega$** ($2:1$ for 3J $\le 3.1\text{V}$) | **$6.3\text{ }\mu\text{A}$** | $10.5\text{ mV}$ |

* **Unity-Gain Cell Voltage Buffer (`1/4 OPA4310` — 8x) with Optional Tandem Divider Footprint ($R_{div}$):**
  * **Wiring:** Cell `SENSE+` connects through $R_{prot}$ ($10.0\text{ k}\Omega, \pm 0.1\%, 10\text{ ppm/}^\circ\text{C}$) to the `+` input of `V_BUF` (`OPA4310`). An `0603` footprint $R_{div}$ is placed between the `V_BUF` `+` input and `SENSE-` ($+0.250\text{V}$). Both `MUX_V` and the control op-amp (`OP_CTRL` `+` via $R_{fb}$) read the buffered output of `V_BUF`.
  * **Why $R_{div}$ Provides a Zero-Spin Escape Hatch for Tandems:** For all single-junction and 2-junction Tandem cells ($V_{OC} \le 2.20\text{V}$), leave $R_{div}$ **unpopulated (`DNP`)** for direct $1:1$ measurement ($38.1\text{ }\mu\text{V}/\text{bit}$). If a 3-junction Tandem cell ($V_{OC} \approx 2.6–3.0\text{V}$) is selected later, populating $R_{div} = 10.0\text{ k}\Omega$ ($\pm 0.1\%$) divides the differential cell voltage $V(\text{SENSE+}) - V(\text{SENSE-})$ by $2.000\times$ before `V_BUF`, allowing the $2.500\text{V}$ DAC and ADC to sweep and measure up to $+3.05\text{V}$ (limited only by the $3.3\text{V}$ rail) without changing a single trace.
* **Dual Low-Leakage 16:1 Analog Multiplexers (`TMUX1116` — 2x):**
  * **Wiring:** Mux #1 switches the 8 `V_BUF` outputs into `ADS8353` `AIN_A`; Mux #2 switches the 8 `INA190A4` outputs into `ADS8353` `AIN_B`. Both muxes share the 4-bit address bus (`MUX_A0..A3`).
  * **Built-In Radiation (TID) & Thermal Calibration Channels (`Ch 9..11`):**
    * **Channel 9 (`MUX = 1000` — Idle Park & Zero Reference):** Wired to `System Analog GND` ($0.000\text{V}$) on both muxes. Keeping `MUX = 1000` (`MUX_A3 = 1`) during idle disables the `SN74LVC138A` sweep return decoder so all 8 channels circulate their $P_{MAX}$ current locally into `FORCE-`.
    * **Channel 10 (`MUX = 1001` — Mid-Scale Gain Reference):** Wired to a precision $2:1$ divider ($+1.2500\text{V}$) from the buffered $2.500\text{V}$ reference on both muxes.
    * **Channel 11 (`MUX = 1010` — Live Unified Pedestal Calibration):** Wired directly to the Kelvin **`SENSE-` ($+0.250\text{V}$ pedestal)** bus on both muxes. Sampling Channel 11 before every sweep measures the exact live pedestal voltage and cancels any resistor tolerance or radiation-induced (TID) offset drift in real time:
      $$V_{cell} = K_{div} \cdot \left(V_{\text{Mux1,ChN}} - V_{\text{Mux1,Ch11}}\right), \qquad I_{cell} = \frac{V_{\text{Mux2,ChN}} - V_{\text{Mux2,Ch11}}}{200 \cdot R_{shunt,N}}$$
* **Simultaneous Dual-Channel 16-Bit SAR ADC (`ADS8353`) & Buffered `2.500V` Reference (`AD5686R` + `1/2 OPA2310`):**
  * **Wiring:** `ADS8353` samples `AINP_A` (`V_cell`) and `AINP_B` (`I_cell`) simultaneously on the rising edge of `CS_ADC`. At boot, the OBC writes `0x8400` to the `ADS8353` Configuration Register (`CFR`) over `SPI_MOSI` to enable **32-Clock Single-SDO Mode**, shifting both 16-bit results out over `SPI_MISO`. The `AD5686R` internal $2.500\text{V}$ ($2\text{ ppm/}^\circ\text{C}$) reference is buffered by `1/2 OPA2310` (with a $1\text{ }\Omega$ series isolation resistor + $10\text{ }\mu\text{F}$ X7R reservoir capacitor) to prevent SAR reference bit-trial droop from disturbing the 8 DAC outputs.

---

### **Block D: Space Radiation Protection & Simplified OBC Interface Boundary**

* **Single-Event Latchup (SEL) Current-Limiting eFuse (`TPS25947`):**
  * **Wiring:** Placed on the $3.3\text{V}$ supply input from the CubeSat bus, controlled by `PAYLOAD_PWR_EN` from the Pico 2.
  * **Current Limit Sizing:** All CMOS ICs on the board draw only $\sim 4.2\text{ mA}$ quiescent current, while the $+0.250\text{V}$ pedestal NPN booster collector is inherently current-limited by its $4.7\text{ }\Omega$ power resistor. Setting the `TPS25947` `ILIM` resistor for a **$450\text{ mA}$** ceiling (or splitting CMOS `3.3V_LOGIC` through a $100\text{ mA}$ `TPS2553` and `3.3V_PEDESTAL` through the $4.7\text{ }\Omega$ limiter) ensures a $350\text{ mA}$ Tandem sweep never false-trips the eFuse while a CMOS latchup immediately trips or gets cleared via `PAYLOAD_PWR_EN = LOW` ($50\text{ ms}$).
* **Simplified 20-Pin Octal $I_{off}$ Digital Isolation Buffer (`SN74LVC244A`) + Series Damping:**
  * **Wiring:** Routes the **8 outbound digital signals** from the Pico 2 (`SPI_SCK`, `SPI_MOSI`, `CS_DAC`, `CS_ADC`, `MUX_A0..A3`) through a single 20-pin `SN74LVC244A` powered from `3.3V_PAYLOAD`, with $33\text{ }\Omega$ series damping resistors on the clock/data outputs. The single inbound line (`SPI_MISO` from `ADS8353` `SDO_A` to the Pico 2 input pin, with RP2350 internal pull-up disabled) passes through a **$330\text{ }\Omega$ series current-limiting resistor**, eliminating the need for a 48-pin buffer IC while guaranteeing zero back-powering when `3.3V_PAYLOAD = 0V` (`REQ-SPACE-02`).

### **10-Pin Board-to-Board Connector Pinout (Pico 2 OBC $\leftrightarrow$ Payload)**

| Pin # | Signal Name | Direction | Connected Payload IC (via `SN74LVC244A`) | Idle State | Function |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | `SPI_SCK` | OBC $\rightarrow$ Payload | `AD5686R` SCLK, `ADS8353` SCLK | LOW ($0\text{V}$) | $2–4\text{ MHz}$ SPI Clock (silent during ADC settling wait) |
| **2** | `SPI_MOSI` | OBC $\rightarrow$ Payload | `AD5686R` SDI, `ADS8353` SDI | LOW ($0\text{V}$) | Sends 24-bit word to DAC; configures `ADS8353` CFR at boot |
| **3** | `SPI_MISO` | Payload $\rightarrow$ OBC | `ADS8353` SDO_A (via $330\text{ }\Omega$) | Hi-Z / LOW | Returns 32-bit frame (`16-bit V_cell` + `16-bit I_cell`) |
| **4** | `CS_DAC` | OBC $\rightarrow$ Payload | `AD5686R` SYNC / CS | HIGH ($3.3\text{V}$) | Latches DAC setpoint on rising edge |
| **5** | `CS_ADC` | OBC $\rightarrow$ Payload | `ADS8353` CONVST / CS | HIGH ($3.3\text{V}$) | Rising edge samples V & I simultaneously; LOW frames 32-clk read |
| **6** | `MUX_A0` | OBC $\rightarrow$ Payload | `TMUX1116` A0, `SN74LVC138A` A | `0` (Ch 9 Idle) | Channel select bit 0 (LSB) |
| **7** | `MUX_A1` | OBC $\rightarrow$ Payload | `TMUX1116` A1, `SN74LVC138A` B | `0` (Ch 9 Idle) | Channel select bit 1 |
| **8** | `MUX_A2` | OBC $\rightarrow$ Payload | `TMUX1116` A2, `SN74LVC138A` C | `0` (Ch 9 Idle) | Channel select bit 2 |
| **9** | `MUX_A3` | OBC $\rightarrow$ Payload | `TMUX1116` A3, `SN74LVC138A` G2A | `1` (Ch 9 Idle) | MSB (`0000..0111` = Sweep Ch1..8; `1000..1010` = Idle/Cal Ch9..11) |
| **10** | `PAYLOAD_PWR_EN` | OBC $\rightarrow$ Payload | `TPS25947` eFuse EN | HIGH ($3.3\text{V}$) | Pull LOW for $50\text{ ms}$ to clear radiation latchup |
| *Pwr* | `3.3V_BUS`, `GND` | Bus $\rightarrow$ Payload | eFuse IN, Ground Plane | $3.3\text{V}$, $0\text{V}$ | Main board power and return reference |

---

## **3. Formal Requirements & Pre-Fabrication Verification Specification**

Every requirement below defines a quantitative pass/fail target and the exact virtual simulation method used to verify it **prior to PCB fabrication**.

### **3.1 Electrical & Functional Requirements (REQ-ELEC)**

| ID | Requirement Name | Quantitative Target | Pre-Fab Verification Method |
| :--- | :--- | :--- | :--- |
| **REQ-ELEC-01** | **Full Quadrant-I & Sub-Zero $I_{SC}$ Sweep Range Across All 3 Cell Types** | Control loop shall sweep differential cell terminal voltage $V(\text{SENSE+}) - V(\text{SENSE-})$ from **$\le -0.050\text{V}$ (through true $0.000\text{V}$ $I_{SC}$) to $\ge +2.250\text{V}$** ($+3.050\text{V}$ with $R_{div}$ populated) while sinking up to **$100\text{ mA}$ (Ch 1–4)**, **$200\text{ mA}$ (Ch 5–6)**, and **$350\text{ mA}$ (Ch 7–8)** without saturating the MOSFET, op-amp, `INA190A4`, or ADC. | **SPICE DC Sweep (`.dc`):** Set `MUX_A3=0` (sweep return switched to `0.000V` via $0.35\text{ }\Omega$ `TS5A23159`), sweep `V_DAC` from $0.18\text{V}$ to $2.50\text{V}$ across all 3 cell models ($100\text{ mA}, 200\text{ mA}, 350\text{ mA}$); assert $\min(V_{\text{SENSE+}} - V_{\text{SENSE-}}) \le -0.050\text{V}$ and $0.250\text{V} \le V_{\text{INA190\_OUT}} \le 2.400\text{V}$ across $-40^\circ\text{C}$ to $+85^\circ\text{C}$. |
| **REQ-ELEC-02** | **Setpoint Resolution & TID-Calibrated Holding Accuracy** | Continuous $P_{MAX}$ hold differential voltage accuracy ($V(\text{SENSE+}) - V(\text{SENSE-})$) shall be within **$\pm 1.5\text{ mV}$** of the commanded target across $-40^\circ\text{C}$ to $+85^\circ\text{C}$ and up to $\pm 5\text{ mV}$ of simulated TID op-amp $V_{OS}$ shift on the $+0.250\text{V}$ pedestal buffer. | **SPICE Monte Carlo + Temp Sweep:** 500-run `.step temp -40 85` simulation varying `OPA4310` $V_{OS}$, resistor tolerances ($\pm 0.1\%$), and injecting $\pm 5\text{ mV}$ offset into the pedestal buffer while applying Cal Ch 11 software subtraction; assert $3\sigma$ error $< 1.5\text{ mV}$. |
| **REQ-ELEC-03** | **Current Measurement Accuracy Across All 3 Shunt Ranges** | Current sense chain error (after Cal Ch 11 $+0.250\text{V}$ zero-offset subtraction) shall not exceed **$\pm 0.5\%$ of full scale** across $-40^\circ\text{C}$ to $+85^\circ\text{C}$ for $R_{shunt} \in \{0.10\text{ }\Omega, 0.05\text{ }\Omega, 0.03\text{ }\Omega\}$, with zero clipping at $I_{cell} = 0.000\text{ A}$ ($V_{OC}$). | **SPICE Monte Carlo:** Simulate $R_{shunt}$ ($\pm 0.1\%, 25\text{ ppm/}^\circ\text{C}$) and `INA190A4` ($G=200$) gain/offset tolerances across full temperature range from $I_{cell} = 0\text{ mA}$ to $350\text{ mA}$; assert $3\sigma$ output error $< 0.5\%$ and $V_{\text{OUT}}(0\text{ A}) \approx +0.250\text{V}$. |
| **REQ-ELEC-04** | **Inter-Channel Isolation (Zero Crosstalk)** | A full-scale transient step ($V_{OC} \rightarrow I_{SC} = 350\text{ mA}$ in $10\text{ }\mu\text{s}$) on Channel 7 (Tandem) shall induce **$< 10\text{ }\mu\text{A}$ current perturbation** and **$< 0.5\text{ mV}$ voltage perturbation** on Channel 1 (Perovskite) holding at $V_{MPP}$. | **SPICE Multi-Channel Transient (`.tran`):** Simulate Ch 7 ($350\text{ mA}$) and Ch 1 ($75\text{ mA}$) sharing the $+0.250\text{V}$ `FORCE-` pedestal (with NPN booster) and $3.3\text{V}$ supply with $100\text{ m}\Omega$ rail impedance; step Ch 7 and measure disturbance on Ch 1. |
| **REQ-ELEC-05** | **Idle Power Consumption** | Total board power from `3.3V_BUS` while holding all 8 cells at $V_{MPP}$ (`MUX_A3 = 1`) shall be **$< 20\text{ mW}$** ($I_{3.3V} < 6.0\text{ mA}$, well below the $100\text{ mW}$ budget). | **SPICE Quiescent Power Audit:** Sum $V_{DD} \times I_{DD}$ across all `OPA4310`, `OPA2310`, `INA190A4`, `AD5686R`, `ADS8353`, `TMUX1116`, and `TS5A23159` ICs during `MUX_A3 = 1` (8-ch hold). |

### **3.2 Dynamic Stability & Sweep Timing Requirements (REQ-DYN)**

| ID | Requirement Name | Quantitative Target | Pre-Fab Verification Method |
| :--- | :--- | :--- | :--- |
| **REQ-DYN-01** | **Capacitive Load Phase Margin** | The constant-voltage op-amp + MOSFET feedback loop ($R_{in} = 1\text{ k}\Omega, C_{comp} = 2.2\text{ nF}, R_{fb} = 10\text{ k}\Omega, C_p = \text{DNP}, R_{gate} = 47\text{ }\Omega$) shall maintain a **phase margin $\ge 45^\circ$** and **gain margin $\ge 10\text{ dB}$** across solar cell junction capacitances from **$1\text{ nF}$ to $10\text{ }\mu\text{F}$** (covering large-area $12.9\text{ cm}^2$ cells). | **SPICE Small-Signal AC Stability (`.ac`):** Break the feedback loop using the Middlebrook/Tian injection method and sweep frequency from $1\text{ Hz}$ to $10\text{ MHz}$ across `.step param C_cell list 1n 10n 100n 1u 10u`. |
| **REQ-DYN-02** | **Step Settling Time, Overshoot, & Zero-Current Switch Transition** | For a $15\text{ mV}$ DAC step, $V_{cell}$ and `INA190A4` output shall settle to within **$0.1\%$ of steady-state in $\le 150\text{ }\mu\text{s}$** with **$< 2\%$ overshoot**, and toggling `MUX_A3` while $V_{DAC} = V_{OC}$ shall induce **$< 5\text{ mV}$** transient glitch on the cell terminal. | **SPICE Transient Step Response (`.tran`):** Simulate full zero-current switch engagement (`V_DAC = Voc` $\rightarrow$ `MUX_A3 = 0` $\rightarrow$ staircase ramp to $-0.050\text{V}$) and compare simulated `ADS8353` sample points at $t = 195\text{ }\mu\text{s}$ against the static `.dc` IV curve. |
| **REQ-DYN-03** | **Total 8-Channel Sweep Duration** | Full 8-channel forward + reverse sweep ($200\text{ points/ch}$) plus pre-sweep Calibration Channels 9–11 readout shall complete in **$< 400\text{ ms}$**. | **Renode / RP2350 Firmware Emulator:** Run compiled RP2350 C/Rust sweep driver with $4\text{ MHz}$ SPI clock (24-bit DAC write + $150\text{ }\mu\text{s}$ wait + 32-bit simultaneous `ADS8353` read); verify total execution wall time for 8 channels. |

### **3.3 Space Environment, Thermal, & Fault Requirements (REQ-SPACE)**

| ID | Requirement Name | Quantitative Target | Pre-Fab Verification Method |
| :--- | :--- | :--- | :--- |
| **REQ-SPACE-01** | **Vacuum Thermal Dissipation (Including $450\text{ mW}$ Tandem Channels)** | With all 8 channels continuously sinking peak AM0 cell power ($4 \times 90\text{ mW}$ Perovskite + $2 \times 120\text{ mW}$ Si + $2 \times 450\text{ mW}$ Tandem $= 1.50\text{ W}$ total solar heat) in a vacuum ($0\text{ W/m}^2\text{K}$ convection) at a $+60^\circ\text{C}$ CubeSat rail boundary, no component junction temperature shall exceed **$+85^\circ\text{C}$** (and $\Delta T$ across $R_{shunt} < 3^\circ\text{C}$). | **FreeCAD + Elmer FEM Thermal Simulation:** Export 4-layer KiCad `.STEP` model with `DFN3333-8` thermal vias to internal $1\text{ oz}$/$2\text{ oz}$ `GND` plane; apply $450\text{ mW}$ heat sources to Ch 7–8 MOSFETs and $90–120\text{ mW}$ to Ch 1–6 MOSFETs; verify peak $T_J < +85^\circ\text{C}$. |
| **REQ-SPACE-02** | **Zero Back-Powering During Latchup Reset (OBC & Illuminated Cells)** | When `PAYLOAD_PWR_EN = 0V` ($3.3\text{V}$ payload rail cut off), all 8 outbound OBC digital pins are driven to $+3.3\text{V}$, **and all 8 solar cells are illuminated at $V_{OC}$ (up to $2.80\text{V}$)**, residual voltage on `3.3V_PAYLOAD` shall be **$< 0.10\text{V}$** and leakage current from any OBC pin or solar cell shall be **$< 5\text{ }\mu\text{A}$**. | **SPICE Fault Test + Netlist Audit:** Simulate `3.3V_PAYLOAD` disconnected with $1\text{ k}\Omega$ bleed resistor to `GND`, all OBC pins at $3.3\text{V}$ into `SN74LVC244A`, and all 8 cells illuminated into `OPA4310` fail-safe inputs; verify $V(\text{3.3V\_PAYLOAD}) < 0.10\text{V}$. |
| **REQ-SPACE-03** | **Outgassing Compliance** | Zero wet electrolytic capacitors, non-space adhesives, or PVC insulation; all passives shall be ceramic (C0G/NP0 for signal path filters/compensation, X7R for bulk decoupling) or thin-film metal film resistors. | **KiBot BOM Automated Audit:** Python script inspects exported BOM attributes to reject disallowed dielectric or package types. |

---

## **4. Mandatory "Rev 3 Escape Hatches" (PCB Layout Rules for Future Agents)**

When transitioning this design from SPICE into KiCad PCB layout, enforce these six physical layout rules so that any discrepancies between virtual SPICE models and physical silicon can be fixed with a soldering iron in 2 minutes rather than requiring a second PCB fabrication run:

> 1. **4-Layer PCB Stackup (Signal / Solid GND / Power & Pedestal / Signal):** Never route this board on 2 layers. Layer 2 must be an unbroken solid copper ground plane stitched directly to the exposed thermal pads of all eight `DMN2024UFDF` MOSFETs (6x $0.3\text{ mm}$ thermal vias per MOSFET) and the four CubeSat mounting standoffs to conduct up to $1.5\text{ W}$ of dissipated solar heat in a vacuum.
> 2. **True 4-Wire Kelvin Routing up to the Cell Connector & `0805` Shunts:** Each solar cell must have 2 pins for current (`FORCE+`, `FORCE-`) and 2 separate pins for voltage sensing (`SENSE+`, `SENSE-`). Use 4-terminal Kelvin PCB footprints for the `0805` low-ohm shunt resistors ($0.03\text{ }\Omega – 0.10\text{ }\Omega$) so solder-joint resistance never corrupts `INA190A4` readings, and merge each cell's `SENSE-` pin through a $100\text{ }\Omega$ resistor into the central Kelvin feedback point for the $+0.250\text{V}$ pedestal buffer.
> 3. **Populate Footprints for All Loop Tuning Passives & Tandem Scaling Divider ($R_{div}$):** Place standard `0603` surface-mount pads for $R_{gate}$, $R_{in}$, $C_{comp}$, $R_{fb}$, $C_p$ (`DNP`), and the voltage divider bottom resistor $R_{div}$ (`DNP` by default) on every channel, plus the $100\text{ }\Omega + 1\text{ nF}$ C0G RC kickback filter footprints between both `TMUX1116` outputs and the `ADS8353` inputs (`AINP_A`, `AINP_B`).
> 4. **$0\text{ }\Omega$ Isolation Jumpers on Power & Reference Rails:** Place an `0805` $0\text{ }\Omega$ jumper resistor on the output of the $+0.250\text{V}$ pedestal booster (`FORCE-`), the buffered $+2.500\text{V}$ `VREF` rail, and the $3.3\text{V}$ eFuse output. During initial bench bring-up, this lets you isolate and verify every reference rail before connecting the 8 active channel sinks.
> 5. **Accessible Test Points (TP):** Place bare copper test loops or probe pads on `3.3V_PAYLOAD`, `VREF_2V5_BUF`, `PEDESTAL_0V25_FORCE-`, `PEDESTAL_0V25_SENSE-`, `GND`, `MUX_V_OUT`, `MUX_I_OUT`, and Channel 1's `V_DAC`, `SENSE+`, `MOSFET_GATE`, and `MOSFET_SOURCE` so an oscilloscope probe can be attached immediately during first-article bring-up.
