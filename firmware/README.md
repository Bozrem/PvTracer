# PvTracer Rev A Bench Bring-Up Controller Firmware

## Overview
This directory contains production-ready bench controller firmware implementing the low-level SPI interfaces, acquisition state machine, and safety watchdogs for physical hardware bring-up (Gate A Item 4, Package J1).

The package includes:
1. **Low-Level C Drivers (`firmware/include/` and `firmware/src/`):**
   - `dac8562.c/h`: TI DAC8562 16-bit dual voltage output DAC SPI master driver (24-bit frames up to 20 MHz, setpoints, reference/gain control, reset).
   - `ads8866.c/h`: TI ADS8866 16-bit simultaneous SAR ADC driver (dual 16-bit deserialization triggered on `ADC_CONVST`, calibrated engineering conversion).
   - `pvtracer_gpio.c/h`: TMUX1108 analog multiplexer and TS5A3159 SPDT return switches with break-before-make and mutual exclusion.
   - `acquisition_sequencer.c/h`: Finite state machine coordinating MPPT active hold loop, ACQ-05 soft-ramp protocol, and ACQ-01/02 60-point IV curve descent.
   - `safety_supervisor.c/h`: STATE-02 watchdog timer (250 ms max sweep duration), host communication heartbeat timeout, and over-current trips (3.5 mA Perovskite, 20.0 mA Tandem).
   - `bench_controller.c`: Standalone C bench bring-up demonstration executable.

2. **Python Controller & Automation Client (`firmware/python_controller/`):**
   - High-level Python drivers and test orchestrator (`BenchClient`).
   - Virtual SPI bus analyzer and mock hardware emulator (`MockHardware`, `MockSPIBusAnalyzer`).

## Building the C Firmware

Run make from repository root:
```bash
make -C firmware all test
```

This compiles:
- Static library: `firmware/lib/libpvtracer_fw.a`
- Dynamic library: `firmware/lib/libpvtracer_fw.dylib` (macOS) / `libpvtracer_fw.so` (Linux)
- Bench executable: `firmware/bin/pvtracer_bench`

## Running Bench Client Tests
```bash
PYTHONPATH=. python3 -m unittest simulation/tests/test_j1_bench_firmware.py
```
