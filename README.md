# PvTracer

PvTracer is a solar-cell IV measurement instrument. Each cell has its own voltage hold circuit and four-wire connection; one cell is swept while the others remain held. The next hardware milestone is a two-channel engineering board for perovskite and tandem cells, followed by an eight-channel instrument.

Start with **[PvTracer specification, Rev 5](PvTracerSpecRev5.md)**. It defines the current design requirements, operating assumptions, calibration, simulation acceptance criteria, and hardware release gates. Publication of the spec does not mean the existing circuit passes it.

The main commitments are:

- Independent voltage/current measurement and calibration, including commanded zero within ±5 mV and a −10 mV point.
- A 60-point, 100 ms dynamic sweep, with explicit low-light and cell-charging limitations on preparation and campaign time.
- Qualification across supply, temperature, harness, component, and cell-model bounds.
- A two-channel integrated simulation with realistic sampling and shared-rail effects.
- Separate gates for engineering fabrication, measured hardware correlation, and eight-channel/flight qualification.

Useful project files:

- [Simulation framework and development workflow](simulation/README.md).
- [User-stated cell limits](cell-ranges.json).
- [Current hardware files and historical A0 description](hardware/README.md).
- [Rev 4 design rationale, superseded](PvTracerPlanRev4.md).
- [Earlier simulation plan, superseded](PvTracerSimulationPlan.md).

Simulation scripts and models live in `simulation/`; schematics and connectivity checks live in `hardware/`. Existing outputs are development evidence and must be requalified against Rev 5 before being used as release evidence.
