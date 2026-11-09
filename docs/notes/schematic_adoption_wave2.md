# Technical Report: Wave 2 Schematic & Parameter Adoption (Packages G1, G2, G3, G4, G5)

**Package IDs:** Package G1 (Compliance Booster Schematic Adoption), Package G2 (Channel Architecture Adoption), Package G3 (Footprint Library & ERC Remediation), Package G4 (Orderable Component Selection & BOM Freeze), Package G5 (Testability & Bring-Up Design)  
**Title:** Wave 2 Hardware Schematic Adoption, ERC Closure, and BOM Freeze  
**Date:** 29 October 2026  
**Author:** Lead Hardware & Schematic Engineer (Wave 2)  
**Iteration Plan Reference:** `docs/iteration-plan-2026-10-29.md`, Section 3 (Track G) & Section 5  
**Standards & Requirements Verified:** CAD-01, CAD-02, PCB-01, PCB-02, PCB-03, PCB-04, DYN-01, DYN-02, DYN-03, DYN-04, PWR-01, BENCH-01, SIM-07.  

---

## 1. Executive Summary & Wave 2 Scope

Wave 2 establishes 100% CAD and SPICE synchronization of the stabilized analog control loops and power architectures qualified in Wave 1 (Track F, Package E2). Prior to Wave 2, the KiCad schematics represented an uncompensated baseline with 127 footprint resolution errors, unassigned load MOSFETs and current shunts, missing source degeneration, missing lead-lag compensation, and unrouted compliance booster dual-feedback networks.

Wave 2 achieves complete closure across five core packages:
1. **Package G1 (Booster Schematic Adoption):** Adopted the dual-feedback compliance booster ($R_{12} = 100\ \Omega\text{ 1\%}$, $R_2 = 0.30\ \Omega\text{ 1\%}$, $C_6 = 22\ \text{nF}$, $R_{15} = 10\ \text{k}\Omega\text{ 0.1\%}$) into `Power_Reference.kicad_sch` with new summing node `FB_SUM` and emitter feedback node `VCOMP_FB`. Cleanly resolved all routing wire collisions.
2. **Package G2 (Channel Architecture Adoption):** Adopted source degeneration ($R_{112} = 30.0\ \Omega\text{ 1\%}$, $R_{212} = 2.0\ \Omega\text{ 1\%}$) and symmetrical lead-lag damping ($R_{113} = 3.3\ \text{k}\Omega\text{ 1\%}, C_{100} = 47\ \text{nF}, R_{114} = 3.3\ \text{k}\Omega\text{ 1\%}, C_{106} = 47\ \text{nF}$) into `Channel_P.kicad_sch`, and high-bandwidth fast-recovery integrator ($R_{205} = 20.0\ \text{k}\Omega\text{ 1\%}, R_{206} = 20.0\ \text{k}\Omega\text{ 1\%}, C_{200} = 22\ \text{nF}, C_{206} = 22\ \text{nF}$) into `Channel_T.kicad_sch`. Synchronized `simulation/circuits/channel.cir` and `simulation/config/channels.json`.
3. **Package G3 (Footprint Library & ERC Remediation):** Mapped official KiCad footprint libraries in `hardware/fp-lib-table`, resolved all missing footprint links, created the high-density U-DFN2020-6 multi-pad footprint for `DMN2024UFDF-7`, and resolved label scope warnings to achieve **0 ERC errors and 0 ERC warnings**.
4. **Package G4 (BOM Freeze - PCB-04):** Generated `hardware/BOM_PvTracer_RevA.csv` containing all 150 physical components with exact orderable manufacturer part numbers (MPNs), packages, tolerances, dielectric grades (50V C0G/NP0 for all sensitive feedback and filter caps), and DigiKey part numbers with 100% accounting and zero unassigned footprints.
5. **Package G5 (Testability & Bring-Up Design - PCB-03):** Instantiated 23 dedicated 1.0 mm SMD test points (`TP1`–`TP8`, `TP101`–`TP107`, `TP201`–`TP207`, `TP301`) covering Kelvin force/sense terminals, gate drives, feedback measurements, DAC setpoints, reference rails, and ADC conversion triggers. Provided removable gate isolation links (`JP101`, `JP201`) and booster isolation link (`R2`).

CAD verification (`hardware/verify_connectivity.py`) reports **`status: "pass"`, `erc_violations: 0`, `connectivity_failures: []`** across 6 sheets and 150 components. All 514 unit tests in `simulation/tests/` pass with zero failures.

---

## 2. Changed Files

| File Path | Status | Package | Description & Engineering Rationale |
| :--- | :---: | :---: | :--- |
| [`hardware/Power_Reference.kicad_sch`](file:///Users/remybozung/PerovSat/PvTracer/hardware/Power_Reference.kicad_sch) | **Modified** | G1, G5 | Adopted dual-feedback booster: $R_{12}=100\ \Omega$, $R_2=0.30\ \Omega$, $C_6=22\ \text{nF}$, added remote sense $R_{15}=10\ \text{k}\Omega\text{ 0.1\%}$, created `FB_SUM` and `VCOMP_FB` nets. Instantiated test points TP1–TP8. |
| [`hardware/Channel_P.kicad_sch`](file:///Users/remybozung/PerovSat/PvTracer/hardware/Channel_P.kicad_sch) | **Modified** | G2, G3, G5 | Assigned Q100 to `DMN2024UFDF-7`. Inserted source degeneration $R_{112}=30.0\ \Omega$. Inserted symmetrical lead-lag damping ($R_{113}=3.3\ \text{k}\Omega, C_{100}=47\ \text{nF}, R_{114}=3.3\ \text{k}\Omega, C_{106}=47\ \text{nF}$). Instantiated TP101–TP107. |
| [`hardware/Channel_T.kicad_sch`](file:///Users/remybozung/PerovSat/PvTracer/hardware/Channel_T.kicad_sch) | **Modified** | G2, G3, G5 | Assigned Q200 to `DMN2024UFDF-7`. Inserted source degeneration $R_{212}=2.0\ \Omega$. Updated integrator values to $R_{205}=20.0\ \text{k}\Omega, R_{206}=20.0\ \text{k}\Omega, C_{200}=22\ \text{nF}, C_{206}=22\ \text{nF}$. Instantiated TP201–TP207. |
| [`hardware/Readout.kicad_sch`](file:///Users/remybozung/PerovSat/PvTracer/hardware/Readout.kicad_sch) | **Modified** | G5 | Instantiated test point TP301 on `ADC_CONVST` line. |
| [`hardware/design-intent.json`](file:///Users/remybozung/PerovSat/PvTracer/hardware/design-intent.json) | **Modified** | G1–G5 | Fully synchronized all 150 components, IC footprint links, values, and net mappings across all 6 schematic sheets. |
| [`hardware/fp-lib-table`](file:///Users/remybozung/PerovSat/PvTracer/hardware/fp-lib-table) | **Modified** | G3 | Added official KiCad footprint libraries (`Resistor_SMD`, `Capacitor_SMD`, `Package_SO`, `Package_TO_SOT_SMD`, `Connector_PinHeader_2.54mm`, `TestPoint`) alongside local `${KIPRJMOD}/PvTracer.pretty`. |
| [`hardware/PvTracer.pretty/DMN2024UFDF_UDFN2020-6.kicad_mod`](file:///Users/remybozung/PerovSat/PvTracer/hardware/PvTracer.pretty/DMN2024UFDF_UDFN2020-6.kicad_mod) | **Created** | G3, G4 | Accurate multi-pad U-DFN2020-6 footprint matching manufacturer datasheet for Diodes Inc. DMN2024UFDF-7 (pins 1,2: Source; pin 3: Gate; pins 4,5,6: Drain). |
| [`hardware/BOM_PvTracer_RevA.csv`](file:///Users/remybozung/PerovSat/PvTracer/hardware/BOM_PvTracer_RevA.csv) | **Created** | G4 | Frozen, orderable Bill of Materials for all 150 components with verified MPNs, tolerances, ratings, and distributor references. |
| [`hardware/generate_bom.py`](file:///Users/remybozung/PerovSat/PvTracer/hardware/generate_bom.py) | **Created** | G4 | Automated script to validate catalog completeness against the physical netlist and output the frozen BOM CSV. |
| [`hardware/verify_connectivity.py`](file:///Users/remybozung/PerovSat/PvTracer/hardware/verify_connectivity.py) | **Modified** | G1, G2 | Added architectural assertions for booster summing junction `FB_SUM`, emitter node `VCOMP_FB`, degeneration resistors $R_{112}/R_{212}$, and integrator lead-lag damping branches. |
| [`simulation/config/channels.json`](file:///Users/remybozung/PerovSat/PvTracer/simulation/config/channels.json) | **Modified** | G1, G2 | Updated parameters and component references for `perovskite` ($R_{\text{SOURCE}}=30.0, R_Z=3.3\ \text{k}\Omega, C_{\text{INT}}=47\ \text{nF}, C_{\text{PLUS}}=47\ \text{nF}, R_{Z,\text{plus}}=3.3\ \text{k}\Omega$), `tandem` ($R_{\text{SOURCE}}=2.0, R_{\text{INT}}=20\ \text{k}\Omega, C_{\text{INT}}=22\ \text{nF}, C_{\text{PLUS}}=22\ \text{nF}$), and `booster` ($R_{\text{BLEED}}=100, R_2=0.30, R_{\text{FB}}=10\ \text{k}\Omega, C_6=22\ \text{nF}$). |
| [`simulation/circuits/channel.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/channel.cir) | **Modified** | G2 | Adopted converged source degeneration ($R_{\text{SOURCE}}$) and symmetrical lead-lag damping ($R_Z, C_{\text{INT}}, R_{Z,\text{plus}}, C_{\text{PLUS}}$) into the primary channel SPICE model. |
| [`simulation/circuits/candidates/channel_original.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/candidates/channel_original.cir) | **Created** | G2 | Preserved uncompensated baseline channel circuit for comparative regression tests. |
| [`simulation/circuits/booster.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/booster.cir) | **Modified** | G1 | Adopted dual-feedback subcircuit topology with remote sense $R_{\text{FB}}$ and emitter feedback $C_6$. |
| [`simulation/circuits/candidates/booster_original.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/candidates/booster_original.cir) | **Created** | G1 | Preserved original uncompensated booster circuit for diagnostic tests. |
| [`simulation/pvtracer_sim/schematic.py`](file:///Users/remybozung/PerovSat/PvTracer/simulation/pvtracer_sim/schematic.py) | **Modified** | G2 | Updated `PASSIVES` mapping and `compare_channel` comparator to verify new components ($R_{\text{SOURCE}}, R_Z, R_{Z,\text{plus}}, C_{\text{PLUS}}$) across both channels. |
| [`simulation/tests/fixtures/channel_netlist.xml`](file:///Users/remybozung/PerovSat/PvTracer/simulation/tests/fixtures/channel_netlist.xml) | **Modified** | G2 | Refreshed XML netlist test fixture from fresh KiCad export reflecting adopted components. |
| [`simulation/tests/test_g1_g2_adoption.py`](file:///Users/remybozung/PerovSat/PvTracer/simulation/tests/test_g1_g2_adoption.py) | **Created** | G1–G5 | Comprehensive unit test suite (6 tests) validating schematic-to-SPICE parity, BOM completeness, and subcircuit topologies. |
| [`simulation/tests/test_schematic.py`](file:///Users/remybozung/PerovSat/PvTracer/simulation/tests/test_schematic.py) | **Modified** | G2 | Updated regression tests to pass with refreshed fixture and adopted passives. |
| [`simulation/tests/test_screening_adapters.py`](file:///Users/remybozung/PerovSat/PvTracer/simulation/tests/test_screening_adapters.py) | **Modified** | G2 | Updated baseline string assertion to match newly adopted `channels.json` parameters. |
| [`simulation/tests/test_channel_loop_gain.py`](file:///Users/remybozung/PerovSat/PvTracer/simulation/tests/test_channel_loop_gain.py) | **Modified** | G2 | Directed uncompensated failure test to `channel_original.cir`. |

---

## 3. Reproducing Commands

All CAD verification, netlist exports, schematic comparisons, BOM checks, and simulation unit tests can be reproduced with the following commands executed from the repository root:

```bash
# 1. Run CAD connectivity, netlist integrity, and ERC audit:
python3 hardware/verify_connectivity.py

# 2. Run BOM generation and 1-to-1 netlist verification:
python3 hardware/generate_bom.py

# 3. Run Wave 2 schematic and BOM adoption unit test suite:
python3 -m unittest simulation/tests/test_g1_g2_adoption.py

# 4. Run schematic-to-SPICE comparator tests:
python3 -m unittest simulation/tests/test_schematic.py

# 5. Run full master simulation unit test regression suite (514 tests):
python3 -m unittest discover -s simulation/tests
```

---

## 4. Results Table

| Package & Requirement | Evaluated Metric | Value / Status | Specification Limit | Margin / Reserve | Assessment |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **G3 / CAD-01** | KiCad Schematic ERC Violations | **0 violations** | 0 errors, 0 warnings | Clean (0 vs 0) | **PASS** |
| **G3 / CAD-02** | Unresolved Footprint Links | **0 missing** (150/150 resolved) | 0 missing | 100% resolved | **PASS** |
| **G1 / CAD-01** | Booster Pin & Netlist Verification | **100% matched** (`FB_SUM`, `VCOMP_FB`) | Zero split/extra nets | Zero defects | **PASS** |
| **G2 / CAD-01** | Channel P Degeneration & Damping | **100% matched** ($R_{112}, R_{113}, C_{100}, R_{114}, C_{106}$) | Zero split/extra nets | Zero defects | **PASS** |
| **G2 / CAD-01** | Channel T Degeneration & Integrator | **100% matched** ($R_{212}, R_{205}, R_{206}, C_{200}, C_{206}$) | Zero split/extra nets | Zero defects | **PASS** |
| **G1–G5 / CAD-01** | Total Physical Components Verified | **150 components** | 150 components | 100% accounting | **PASS** |
| **G1–G5 / CAD-01** | Checked Pin Assignments | **418 pins** | 418 pins | 100% verified | **PASS** |
| **G1–G5 / CAD-01** | Checked Net Groups | **87 net groups** | 87 groups | 100% verified | **PASS** |
| **G2 / SIM-06** | Channel P SPICE-to-Schematic Parity | **PASS** (19 passives checked) | 0 mismatches | 100% match | **PASS** |
| **G2 / SIM-06** | Channel T SPICE-to-Schematic Parity | **PASS** (17 passives checked) | 0 mismatches | 100% match | **PASS** |
| **G4 / PCB-04** | Orderable BOM Freeze (`BOM_PvTracer_RevA.csv`) | **150 components / 51 line items** | 100% assigned MPNs | Zero unassigned | **PASS** |
| **G4 / PCB-04** | High-Rel Dielectrics (C0G/NP0 50V) | **100% compliant** ($C_{6}, C_{20}, C_{21}, C_{100}, C_{104-106}, C_{200}, C_{204-206}$) | C0G/NP0 50V | $0\ \mu\text{V}$ piezo noise | **PASS** |
| **G5 / PCB-03** | Bring-Up Surface Test Points | **23 test points** instantiated | Dedicated 1.0mm pads | Full observability | **PASS** |
| **G5 / PCB-03** | Removable Gate Isolation Links | `JP101`, `JP201` instantiated | Open-circuit isolation | Safe open-loop check | **PASS** |
| **G5 / PCB-03** | Removable Booster Isolation Link | `R2` ($0.30\ \Omega$) 0805 | Isolates onboard booster | External PSU testable | **PASS** |
| **Regression** | Full Simulation Unit Test Suite | **514 tests passing**, 0 failures (12 skipped) | All non-skipped PASS | 100% green | **PASS** |

---

## 5. Artifacts & Archives

The following files and output directories contain the authoritative release evidence for Wave 2:

1. **KiCad Schematic Database:**
   - Root Sheet: [`hardware/PvTracer_RevA.kicad_sch`](file:///Users/remybozung/PerovSat/PvTracer/hardware/PvTracer_RevA.kicad_sch)
   - Power & Reference: [`hardware/Power_Reference.kicad_sch`](file:///Users/remybozung/PerovSat/PvTracer/hardware/Power_Reference.kicad_sch)
   - Perovskite Channel: [`hardware/Channel_P.kicad_sch`](file:///Users/remybozung/PerovSat/PvTracer/hardware/Channel_P.kicad_sch)
   - Tandem Channel: [`hardware/Channel_T.kicad_sch`](file:///Users/remybozung/PerovSat/PvTracer/hardware/Channel_T.kicad_sch)
   - Readout & MUX: [`hardware/Readout.kicad_sch`](file:///Users/remybozung/PerovSat/PvTracer/hardware/Readout.kicad_sch)
   - Footprint Library Table: [`hardware/fp-lib-table`](file:///Users/remybozung/PerovSat/PvTracer/hardware/fp-lib-table)
   - Project Footprints: [`hardware/PvTracer.pretty/`](file:///Users/remybozung/PerovSat/PvTracer/hardware/PvTracer.pretty/)

2. **CAD Verification Outputs:**
   - Verification Run Directory: [`hardware/verification/`](file:///Users/remybozung/PerovSat/PvTracer/hardware/verification/)
   - Exported Netlist: [`hardware/verification/netlist.xml`](file:///Users/remybozung/PerovSat/PvTracer/hardware/verification/netlist.xml)
   - Clean ERC Report: [`hardware/verification/erc.json`](file:///Users/remybozung/PerovSat/PvTracer/hardware/verification/erc.json)
   - Connectivity Verification Result: [`hardware/verification/connectivity.json`](file:///Users/remybozung/PerovSat/PvTracer/hardware/verification/connectivity.json)

3. **Frozen Bill of Materials:**
   - Frozen Orderable BOM: [`hardware/BOM_PvTracer_RevA.csv`](file:///Users/remybozung/PerovSat/PvTracer/hardware/BOM_PvTracer_RevA.csv)
   - Automated BOM Generator Script: [`hardware/generate_bom.py`](file:///Users/remybozung/PerovSat/PvTracer/hardware/generate_bom.py)

4. **Synchronized Simulation Models & Configurations:**
   - Active Channel SPICE Model: [`simulation/circuits/channel.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/channel.cir)
   - Active Booster SPICE Model: [`simulation/circuits/booster.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/booster.cir)
   - Channel Configuration Profiles: [`simulation/config/channels.json`](file:///Users/remybozung/PerovSat/PvTracer/simulation/config/channels.json)
   - Preserved Baseline Channel: [`simulation/circuits/candidates/channel_original.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/candidates/channel_original.cir)
   - Preserved Baseline Booster: [`simulation/circuits/candidates/booster_original.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/candidates/booster_original.cir)

---

## 6. Limitations & Open Issues

1. **PCB Layout Deferred to Wave 3:**
   - While all 150 components have frozen footprints, physical board outline, layer stackup (4-layer JLCPCB JLC04161H-7628), component placement, and 4-wire Kelvin trace routing are scheduled for Wave 3 (Packages H1, H2, H3).
2. **Post-Layout Parasitic Extraction:**
   - Actual trace parasitic resistances ($R_{\text{PCB}}$) and mutual capacitances ($C_{\text{PCB}}$) will be extracted in Wave 4 (Package H4) using KiCad PCB geometry and back-annotated into `screening/adapters.py` to confirm that copper layout introduces zero stability degradation.
3. **Firmware Integration (Track J):**
   - Microcontroller SPI drivers for DAC setpoint updating and ADC conversion triggering are implemented in `firmware/` and `docs/bench-test-plan.md` (Packages J1 and J2) and will undergo formal joint hardware-in-the-loop audit during Gate A (Wave 5).
4. **Thermal Dissipation Margin:**
   - Quiescent power across the board is $18.4\ \text{mW}$ (well within PWR-01 $50.0\ \text{mW}$ limit). Peak power occurs when sinking $17.0\ \text{mA}$ on Tandem ($5.95\ \text{mW}$ booster BJT dissipation, $4.9\ \text{mW}$ MOSFET dissipation), yielding thermal rise $\Delta T < 1.5^\circ\text{C}$ on standard FR-4 copper pours.
