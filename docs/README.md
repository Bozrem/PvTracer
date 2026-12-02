# PvTracer documentation index

Start with [current-iteration.md](current-iteration.md) and [project-handoff-report.md](project-handoff-report.md) for active baselines, blockers, and open design decisions, and [specification.md](specification.md) for engineering requirements.

## Core specification & baseline
* [hardware-overview.md](hardware-overview.md) — Team-facing hardware overview with active channel/booster schematics, range-scaling formulas, error waveforms, and measured limitations.
* [specification.md](specification.md) — Engineering requirements, operating envelopes, accuracy/stability/safety limits, and verification gates.
* [current-iteration.md](current-iteration.md) — Active channel/booster baselines, November 18 design decisions, and November 13 comparison reproduction.
* [project-handoff-report.md](project-handoff-report.md) — Snapshot of system architecture, part maturity, power/thermal/accuracy gaps, and prioritized blockers.

## Active design studies & diagnoses
* [coupling-diagnosis.md](coupling-diagnosis.md) — Two-channel shared-rail coupling measurements and `uic` initialization diagnostics.
* [coupling-path.md](coupling-path.md) — Source-referenced compensation (`CPLUS_TO_SOURCE=1`) analysis and selected-channel return-transition limits.
* [sense-impedance-study.md](sense-impedance-study.md) — Voltage-sense impedance trade (499 / 249.5 / 99.8 kΩ) across hot leakage and low-light hold.
* [forced-calibration-diagnosis.md](forced-calibration-diagnosis.md) — Forced-range zero-current reference failures and solver sensitivity diagnostics.
* [booster-bleed-study.md](booster-bleed-study.md) — VCOMP bleed resistance trade (100–470 Ω) for idle power and release recovery.
* [silicon-shunt-study.md](silicon-shunt-study.md) — Silicon 1.07 Ω vs. 1.05 Ω shunt trade for ADC headroom.
* [thermal-measurement-accuracy.md](thermal-measurement-accuracy.md) — Calibration-to-corner drift, sense leakage, and VBIAS divider error analysis.
* [acquisition-review.md](acquisition-review.md) — Converter operating points, ADC reference layout audit, and silicon headroom review.
* [power-budget.md](power-budget.md) — Eight-channel hold and sweep power subtotals plus FET/booster thermal dissipation bounds.
* [radiation-parts.md](radiation-parts.md) — Published TID/SEE evidence and gaps for baseline IC families.
* [thermal-radiation-plan.md](thermal-radiation-plan.md) — Pre-fabrication thermal, accuracy, and radiation investigation plan.

## Historical archive
Superseded November 8–11 framework/baseline logs (whose local run bundles were replaced by the November 13 baseline):
* [characterization-review-2026-11-08.md](archive/characterization-review-2026-11-08.md)
* [baseline-interpretation-2026-11-09.md](archive/baseline-interpretation-2026-11-09.md)
* [simulation-recovery-2026-11-09.md](archive/simulation-recovery-2026-11-09.md)
* [settling-comparison-2026-11-11.md](archive/settling-comparison-2026-11-11.md)
