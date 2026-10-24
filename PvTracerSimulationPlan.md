# PvTracer Simulation & Virtual Verification Plan

> Historical implementation plan. [PvTracer specification, Rev 5](PvTracerSpecRev5.md) now defines the operating envelope, verification criteria, model validity requirements, and fabrication gates. Examples and deferred work below are not current acceptance criteria.

**Date:** 2026-10-22  
**Scope:** Strategy and workflow for verifying the PvTracer analog electronics virtually using SPICE (`ngspice`) and Python before fabrication.

---

## 1. Objectives & Verification Goals

The goal of this verification campaign is to catch design, timing, and compliance flaws in the two-channel (and eventual eight-channel) architecture before committing to PCB fabrication.

### Core Verification Gates
1. **Basic Functional Operation:**
   * Verify that selecting a channel and setting a DAC voltage ($V_{SET}$) commands the op-amp servo loop to sink photocurrent until the cell terminal voltage ($V_{SENSE+} - V_{SENSE-}$) accurately tracks the setpoint.
   * Verify that the per-channel return switch transitions correctly between **Hold** (MOSFET source to $V_{COMP} = 0.250\text{ V}$, local circulation) and **Sweep** (MOSFET source to $\text{GND}$, powered sweep).

2. **Timing & Settling Performance:**
   * Determine the time required for cell voltage and current to settle within an acceptable error band ($\pm 1\text{ mV}$ or $0.1\%$) after a DAC step.
   * Verify stability across cell capacitance extremes ($1\text{ nF}$ to $10\text{ \mu F}$), ensuring Phase Margin $\ge 45^\circ$ and Gain Margin $\ge 10\text{ dB}$ across all IV points ($I_{SC}$, MPP, $V_{OC}$).

3. **Sweep Correctness & $I_{SC}$ Tolerance:**
   * Confirm the cell reaches true $0.000\text{ V} \pm 5\text{ mV}$ (and slight reverse bias $-10\text{ mV}$) at the Kelvin terminals without the op-amp or MOSFET saturating, enabled by the $V_{COMP} = 0.250\text{ V}$ compliance pedestal.
   * Validate current-sense accuracy from the INA190 ($V_{IMEAS} = V_{BIAS} + 200 \times R_{shunt} \times I_{cell}$) and quantify the small error current diverted through the sense divider ($R_1 + R_2$).
   * Validate divider attenuation for the $5.2\text{ V}$ tandem cell, ensuring amplifier inputs remain within safe rails.

4. **Future Phases (Deferred):**
   * Environmental/temperature sweeps ($-40^\circ\text{C}$ to $+85^\circ\text{C}$).
   * Monte Carlo tolerance analysis ($0.1\%$ passives, op-amp $V_{OS}$ offsets).
   * Fault injection (broken sense wire, open cell, sudden eclipse step).

---

## 2. Tooling & Environment Setup

### Required Tools
* **Simulator:** Standalone `ngspice` CLI (open-source SPICE engine).
  * *Installation:* Run `brew install ngspice` (or `/opt/homebrew/bin/brew install ngspice`).
  * *Verification:* `ngspice -v`.
* **Schematic Netlist Exporter:** `kicad-cli` (v10.0.7 is installed at `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli`).
  * Used to export `.kicad_sch` to standard SPICE netlists.
* **Automation & Analysis:** Python 3 + `numpy` / `matplotlib` for running batch simulations, parsing logs, and asserting pass/fail criteria.

### Directory Structure
To keep simulation artifacts clean and separated from PCB layout files, create a dedicated `simulation/` directory:

```text
PvTracer/
├── simulation/
│   ├── models/                # Vendor SPICE macro-models (.lib, .subckt)
│   │   ├── opa2310.lib
│   │   ├── ina190a4.lib
│   │   └── dmn2024ufdf.lib
│   ├── subcircuits/           # Custom reusable blocks
│   │   ├── pv_cell.cir        # 1-diode PV cell equivalent circuit
│   │   └── harness.cir        # 4-wire Kelvin harness model
│   ├── testbenches/           # Top-level simulation decks
│   │   ├── tb_functional.cir  # DAC step & return switch test
│   │   ├── tb_settling.cir    # High-resolution timing & settling test
│   │   ├── tb_isc_zero.cir    # True 0V compliance and current accuracy test
│   │   └── tb_two_channel.cir # Crosstalk and shared rail stability test
│   ├── scripts/               # Python batch runners & parsers
│   │   ├── run_settling_test.py
│   │   └── run_iv_sweep.py
│   └── output/                # Generated waveforms (.raw) and logs (.log)
```

---

## 3. Modeling Requirements

### A. The "Virtual Solar Cell" Subcircuit (`pv_cell.cir`)
An ideal voltage or current source cannot represent solar cell dynamics. The testbench must use a standard single-diode equivalent:

```spice
* Reusable Single-Diode Photovoltaic Cell Model
.subckt PV_CELL PLUS MINUS PARAMS: IPH=3m CJ=100n RS=0.5 RSH=100k
I_PH   MINUS PLUS DC {IPH}
D_CELL PLUS  MINUS D_PV
C_CELL PLUS  MINUS {CJ}
R_SH   PLUS  MINUS {RSH}
R_S    PLUS  PLUS_INT {RS}
.model D_PV D (IS=1e-12 N=1.5)
.ends PV_CELL
```

#### Cell Parameter Targets (from `cell-ranges.json`):
* **Perovskite:** $I_{PH} = 3.0\text{ mA}$, $V_{max} = 1.2\text{ V}$, $C_J = 100\text{ nF} - 10\text{ \mu F}$.
* **Silicon:** $I_{PH} = 8.5\text{ mA}$, $V_{max} = 1.9\text{ V}$, $C_J = 10\text{ nF} - 1\text{ \mu F}$.
* **Tandem:** $I_{PH} = 17.0\text{ mA}$, $V_{max} = 5.2\text{ V}$, $C_J = 10\text{ nF} - 1\text{ \mu F}$.

### B. The 4-Wire Kelvin Harness (`harness.cir`)
* Round-trip force-lead resistance: $0.50\ \Omega$ ($0.25\ \Omega$ per lead) + $0.10\ \Omega$ connector contact resistance.
* Separate differential sense paths connecting to $SENSE+$ and $SENSE-$.

### C. Active Component Models
* **Op-Amp (OPA2310 / OPA2333):** Download unencrypted PSpice model from TI (`OPA2310.lib`). Verify pin mapping (`IN+ IN- VCC VEE OUT`).
* **Current-Sense Amp (INA190A4):** Download TI unencrypted model (`ina190a4.lib`), configured with $200\text{ V/V}$ gain and `REF` tied to $V_{BIAS} = 0.250\text{ V}$.
* **Load MOSFET (DMN2024UFDF):** SPICE subcircuit from Diodes Inc.

---

## 4. Planned Testbenches & How They Work

### Testbench 1: Functional Channel Selection & DC Hold (`tb_functional.cir`)
* **Goal:** Verify that commanding $V_{SET}$ changes $V_{cell}$ proportionally, and that toggling the return switch shifts the load current between $V_{COMP}$ and ground without dropping the cell out of regulation.
* **Stimulus:**
  * Return switch GPIO: Low ($0\text{ V}$, Hold) for $5\text{ ms}$, then High ($3.3\text{ V}$, Sweep).
  * DAC voltage: Steps through $1.2\text{ V} \to 0.8\text{ V} \to 0.4\text{ V}$.
* **Simulation Type:** `.tran 10u 20m`
* **Checks:**
  * Terminal voltage matches $\frac{R_1}{R_2}(V_{SET} - V_{BIAS})$.
  * Battery draw is near zero during Hold and equals cell current during Sweep.

### Testbench 2: Step Response & Settling Time (`tb_settling.cir`)
* **Goal:** Extract exact settling times for ADC sampling and check loop stability against cell capacitance.
* **Stimulus:** Small step ($10\text{ mV}$) and full-scale step ($100\text{ mV}$) applied to $V_{SET}$.
* **Parametric Sweep:** Step $C_{cell}$ across $\{1\text{ nF}, 10\text{ nF}, 100\text{ nF}, 1\text{ \mu F}, 10\text{ \mu F}\}$.
* **Simulation Type:** `.tran 100n 5m` + `.meas` directives:
  ```spice
  .meas tran t_settle TRIG V(VSET) VAL=0.8 RISE=1 TARG V(SENSE_P, SENSE_M) VAL=0.8 TD=1.01m
  ```
* **Checks:**
  * Ringing is damped; phase margin $> 45^\circ$.
  * Time to settle within $\pm 1\text{ mV}$ is quantified (establishes required ADC dwell time).

### Testbench 3: $I_{SC}$ & True-Zero Compliance (`tb_isc_zero.cir`)
* **Goal:** Verify performance at the short-circuit limit.
* **Stimulus:** Command $V_{cell} = 0.050\text{ V} \to 0.005\text{ V} \to 0.000\text{ V} \to -0.010\text{ V}$.
* **Simulation Type:** `.dc` or `.tran`
* **Checks:**
  * Cell Kelvin voltage reaches $\le 5\text{ mV}$ at the $0\text{ V}$ setpoint.
  * MOSFET remains active (does not collapse into saturation cutoff).
  * Current measurement ($V_{IMEAS}$) matches $I_{SC}$ within tolerance.

### Testbench 4: Two-Channel Interaction & Crosstalk (`tb_two_channel.cir`)
* **Goal:** Verify that a sweeping channel does not disturb a holding channel.
* **Setup:** Channel 1 (Tandem, $17\text{ mA}$) sweeps while Channel 2 (Perovskite, $3\text{ mA}$) stays in steady Hold.
* **Checks:**
  * Excursion on the shared $V_{COMP}$ and $V_{BIAS}$ lines is $< 0.5\text{ mV}$.
  * Channel 2 held voltage disturbance is $< 0.5\text{ mV}$.

---

## 5. Automated Execution Workflow for Agents

Agents can run tests completely headlessly using Python and `ngspice -b`:

```python
import subprocess
import re

def run_settling_test(deck_path="simulation/testbenches/tb_settling.cir"):
    # 1. Run ngspice in batch mode
    cmd = ["ngspice", "-b", deck_path]
    result = subprocess.run(cmd, capture_output=True, text=True)
    
    if result.returncode != 0:
        raise RuntimeError(f"ngspice failed: {result.stderr}")

    # 2. Extract .meas results
    match = re.search(r"t_settle\s*=\s*([0-9\.e\+\-]+)", result.stdout)
    if not match:
        raise ValueError("Could not find t_settle in simulation log.")
    
    settle_time_us = float(match.group(1)) * 1e6
    print(f"Measured settling time: {settle_time_us:.2f} µs")
    
    # 3. Assert design requirement
    assert settle_time_us < 150.0, f"Settling time {settle_time_us} µs exceeds 150 µs budget!"
    return settle_time_us

if __name__ == "__main__":
    run_settling_test()
```

---

## 6. Immediate Next Steps

1. **Host Setup:** Install `ngspice` via `brew install ngspice`.
2. **Model Download:** Place unencrypted vendor SPICE libraries (`OPA2310.lib`, `INA190A4.lib`, `DMN2024UFDF.lib`) into `simulation/models/`.
3. **Assemble 1-Channel Testbench:** Once the schematic updates are saved by the other agent, export the channel netlist via `kicad-cli` and wire up `tb_settling.cir` and `tb_isc_zero.cir`.
4. **Run Baseline Verification:** Extract settling times and 0 V residual, feeding the results back into firmware dwell-time specifications.
