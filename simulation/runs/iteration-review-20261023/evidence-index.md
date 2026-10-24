# Iteration review evidence index

## Legacy campaign

The fresh legacy campaign contains **41 cases: 16 PASS, 19 FAIL, 6 INVALID**. Its runner override was **12 seconds per case** (triage budget); five cases timed out and one reported a simulator/convergence error. These INVALID outcomes do not establish that the cases fail under their normal/default timeout. Raw status is a simulator/checker verdict, not a hardware qualification result.

| Case | Raw status | Failed measured checks (value; requirement) | Result |
|---|---|---|---|
| `analog_readout_settling` | **FAIL** | residual_error_at_sampling 0.0003136 V (limit abs_le 9.77e-06) | [result.json](20261024T010000Z-b56ea66358/analog_readout_settling-yowpldkc/result.json) |
| `booster_r1000_nominal` | **FAIL** | step_residual_1ms 0.00145813 V (limit abs_le 0.001); release_residual_1ms -0.00425598 V (limit abs_le 0.001) | [result.json](20261024T010000Z-b56ea66358/booster_r1000_nominal-xrct9e6w/result.json) |
| `booster_r100_nominal` | **FAIL** | step_residual_1ms -0.00169162 V (limit abs_le 0.001); release_residual_1ms -0.00158588 V (limit abs_le 0.001) | [result.json](20261024T010000Z-b56ea66358/booster_r100_nominal-xgbzytdm/result.json) |
| `booster_stability_nominal` | **FAIL** | pm_0ma -2.41891 deg (limit ge 60); crossover_0ma 12720.6 Hz (limit le 1000); pm_25ma 0.471545 deg (limit ge 60); crossover_25ma 57132.3 Hz (limit le 1000) | [result.json](20261024T010000Z-b56ea66358/booster_stability_nominal-8n4cb7z3/result.json) |
| `cal_perovskite_nominal` | **INVALID** | ngspice timed out after 12 seconds | [result.json](20261024T010000Z-b56ea66358/cal_perovskite_nominal-aax4g5tz/result.json) |
| `cal_tandem_nominal` | **INVALID** | ngspice timed out after 12 seconds | [result.json](20261024T010000Z-b56ea66358/cal_tandem_nominal-p672jb0x/result.json) |
| `campaign_timing` | **INVALID** | ngspice timed out after 12 seconds | [result.json](20261024T010000Z-b56ea66358/campaign_timing-ss_fr9fi/result.json) |
| `capacitance_corners` | **PASS** | No failed metric recorded | [result.json](20261024T010000Z-b56ea66358/capacitance_corners-wj01eagy/result.json) |
| `channel_p_stability_nominal` | **PASS** | No failed metric recorded | [result.json](20261024T010000Z-b56ea66358/channel_p_stability_nominal-61zgrn87/result.json) |
| `channel_p_transient_nominal` | **FAIL** | settling 0.005 s (limit le 0.004) | [result.json](20261024T010000Z-b56ea66358/channel_p_transient_nominal-h64s2hsu/result.json) |
| `channel_p_transient_settling` | **FAIL** | voltage_settling 0.003 s (limit le 0.001); current_settling 0.003 s (limit le 0.001) | [result.json](20261024T010000Z-b56ea66358/channel_p_transient_settling-smrknl90/result.json) |
| `channel_t_stability_nominal` | **PASS** | No failed metric recorded | [result.json](20261024T010000Z-b56ea66358/channel_t_stability_nominal-z15qy2sx/result.json) |
| `channel_t_transient_nominal` | **FAIL** | settling 0.005 s (limit le 0.004) | [result.json](20261024T010000Z-b56ea66358/channel_t_transient_nominal-1m7ylbez/result.json) |
| `channel_t_transient_settling` | **FAIL** | voltage_settling 0.003 s (limit le 0.001); current_settling 0.003 s (limit le 0.001) | [result.json](20261024T010000Z-b56ea66358/channel_t_transient_settling-uedh1lm6/result.json) |
| `circuit_identity_sim01` | **FAIL** | diff_gain_meas_min 0.40783 V (limit ge 1.64) | [result.json](20261024T010000Z-b56ea66358/circuit_identity_sim01-l7h071z4/result.json) |
| `continuous_sweep_dissipation` | **PASS** | No failed metric recorded | [result.json](20261024T010000Z-b56ea66358/continuous_sweep_dissipation-mppydh1g/result.json) |
| `coupled_channels_disturbance` | **INVALID** | ngspice timed out after 12 seconds | [result.json](20261024T010000Z-b56ea66358/coupled_channels_disturbance-pbnqpay8/result.json) |
| `cutoff_recovery` | **FAIL** | reg03_recovery_settling 0.02 s (limit le 0.01) | [result.json](20261024T010000Z-b56ea66358/cutoff_recovery-m8vxwjkw/result.json) |
| `dynamic_sweep_60pt` | **INVALID** | ngspice timed out after 12 seconds | [result.json](20261024T010000Z-b56ea66358/dynamic_sweep_60pt-718wit38/result.json) |
| `fault_matrix` | **PASS** | No failed metric recorded | [result.json](20261024T010000Z-b56ea66358/fault_matrix-ascykuz1/result.json) |
| `harness_nominal` | **PASS** | No failed metric recorded | [result.json](20261024T010000Z-b56ea66358/harness_nominal-mg7fjqu4/result.json) |
| `harness_worst_case` | **FAIL** | env04_vreadout_err -0.711231 V (limit abs_le 0.001); env04_force_drop 0.199683 V (limit abs_le 0.05) | [result.json](20261024T010000Z-b56ea66358/harness_worst_case-zhejqm1h/result.json) |
| `hold_regulation_perovskite` | **FAIL** | reg01_hold_10pct 0.0131995 V (limit abs_le 0.0039); reg01_hold_100pct 0.0843476 V (limit abs_le 0.0039) | [result.json](20261024T010000Z-b56ea66358/hold_regulation_perovskite-m7l1bmo3/result.json) |
| `hold_regulation_tandem` | **PASS** | No failed metric recorded | [result.json](20261024T010000Z-b56ea66358/hold_regulation_tandem-_4a3ju7j/result.json) |
| `illumination_transitions` | **PASS** | No failed metric recorded | [result.json](20261024T010000Z-b56ea66358/illumination_transitions-83123hyg/result.json) |
| `numerical_integrity_sim06` | **PASS** | No failed metric recorded | [result.json](20261024T010000Z-b56ea66358/numerical_integrity_sim06-q5f43hqc/result.json) |
| `power_hold_and_sweep` | **FAIL** | sweep_power_max 0.468833 W (limit le 0.1); sweep_peak_current 0.142071 A (limit le 0.06) | [result.json](20261024T010000Z-b56ea66358/power_hold_and_sweep-z6vawb1l/result.json) |
| `power_removal_backfeed` | **FAIL** | rail_discharge_250ms 0.228527 V (limit le 0.1); rail_discharge_final_max 0.228527 V (limit le 0.1) | [result.json](20261024T010000Z-b56ea66358/power_removal_backfeed-hmmt4h17/result.json) |
| `pv_perovskite_nominal` | **PASS** | No failed metric recorded | [result.json](20261024T010000Z-b56ea66358/pv_perovskite_nominal-avfmjt1j/result.json) |
| `pv_silicon_nominal` | **PASS** | No failed metric recorded | [result.json](20261024T010000Z-b56ea66358/pv_silicon_nominal-4wyld850/result.json) |
| `pv_tandem_nominal` | **PASS** | No failed metric recorded | [result.json](20261024T010000Z-b56ea66358/pv_tandem_nominal-ipnbjnsu/result.json) |
| `return_switch_transient` | **FAIL** | reverse_voltage_floor -0.317954 V (limit ge -0.02); hold_to_sweep_residual_1ms 0.0195421 V (limit abs_le 0.001); sweep_to_hold_residual_1ms -0.069981 V (limit abs_le 0.001) | [result.json](20261024T010000Z-b56ea66358/return_switch_transient-vh32egio/result.json) |
| `startup_reset` | **FAIL** | gate_t_off_startup 1.2211 V (limit le 0.4); gate_p_off_startup 0.914661 V (limit le 0.4) | [result.json](20261024T010000Z-b56ea66358/startup_reset-4m4je3n9/result.json) |
| `supply_brownout` | **PASS** | No failed metric recorded | [result.json](20261024T010000Z-b56ea66358/supply_brownout-6mxhjb7v/result.json) |
| `supply_corners_dc` | **INVALID** | ngspice reported a simulator or convergence error | [result.json](20261024T010000Z-b56ea66358/supply_corners_dc-y2_e83nn/result.json) |
| `surface_leakage_dc` | **PASS** | No failed metric recorded | [result.json](20261024T010000Z-b56ea66358/surface_leakage_dc-3beet2hd/result.json) |
| `sweep_compliance_perovskite` | **FAIL** | reg02_endpoint_1pct 0.00651102 V (limit abs_le 0.00375); reg02_endpoint_10pct 0.0212275 V (limit abs_le 0.00375); reg02_endpoint_50pct 0.0450017 V (limit abs_le 0.00375); reg02_endpoint_100pct -0.219771 V (limit abs_le 0.00375); reg02_compliance_reserve 0.0046533 V (limit ge 0.05) | [result.json](20261024T010000Z-b56ea66358/sweep_compliance_perovskite-1r8ryoef/result.json) |
| `sweep_compliance_tandem` | **FAIL** | reg02_endpoint_50pct -0.210666 V (limit abs_le 0.00375); reg02_endpoint_100pct -0.0198596 V (limit abs_le 0.00375) | [result.json](20261024T010000Z-b56ea66358/sweep_compliance_tandem-xgweey3l/result.json) |
| `tandem_r2_redundancy` | **PASS** | No failed metric recorded | [result.json](20261024T010000Z-b56ea66358/tandem_r2_redundancy-ezin9dub/result.json) |
| `temperature_corners_dc` | **FAIL** | vcomp_cold_limit 0.161101 V (limit ge 0.23) | [result.json](20261024T010000Z-b56ea66358/temperature_corners_dc-hxjtkwic/result.json) |
| `trustworthy_outcomes_sim07` | **PASS** | vcomp_injected_failure_check 0.25025 V (limit le 0.001) | [result.json](20261024T010000Z-b56ea66358/trustworthy_outcomes_sim07-5k5ocwhu/result.json) |

## Evidence caveats and related records

- The legacy `channel_p_stability_nominal` and `channel_t_stability_nominal` raw PASS results are **not valid stability evidence**: the decks export constants rather than the actual operating-point voltages. Review probes only replace the exports with actual node voltages; both become INVALID because their operating points fail prerequisite checks. Measured cell voltage is about **0.029920583 V (P)** versus **0.8 V**, and **1.69470227 V (T)** versus **4.0 V**. See [P probe result](probes/channel_p_stability_nominal_actual_op_probe-1fl36ct2/result.json) and [T probe result](probes/channel_t_stability_nominal_actual_op_probe-nffef6pw/result.json).
- The synthetic standard curve screen reports six conditions PASS; this is a screening result, not circuit/hardware validation: [screening.json](screening/20261024T010008Z-standard_curve_screen-6029df8v/screening.json).
- The real perovskite channel curve screen is INVALID: ngspice reports “timestep too small” at **0.0118106 s**: [screening.json](screening/20261024T010011Z-pvtracer_perovskite-w6voi1zf/screening.json).
- The schematic audit is PASS within its stated scope: channel passive values and mapped connectivity. It does not establish full hardware correctness: [audit result](../schematic-2cderslc/result.json). The fresh full hardware/verification report records **132 components, 82 net groups, 393 pin assignments, ERC 0**: [PvTracerSimulationModelAudit.json](../../../PvTracerSimulationModelAudit.json).
- Software-suite context supplied for this review: 96 tests, 95 passed and one optional Matplotlib render skipped; 3.763 s. This is software validation and does not change circuit evidence.

Generated records are linked for traceability. Review the underlying deck, input snapshots, and metric definitions before treating a PASS as satisfying a requirement.
