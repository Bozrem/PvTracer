#ifndef ACQUISITION_SEQUENCER_H
#define ACQUISITION_SEQUENCER_H

#include "pvtracer_types.h"
#include "pvtracer_gpio.h"
#include "dac8562.h"
#include "ads8866.h"

#ifdef __cplusplus
extern "C" {
#endif

/* ACQ-05 Soft-Ramp Timing (in microseconds) */
#define ACQ05_RAMP_DURATION_US          500U   /* 500 us ramp to cell cutoff */
#define ACQ05_DWELL_DURATION_US         500U   /* 500 us zero-current dwell */
#define ACQ05_RESTORE_DURATION_US       1000U  /* 1000 us gentle target restoration */

/* ACQ-02 Sampling Schedule Timing (in microseconds from point start) */
#define ACQ02_SAMPLE_1_US               1200U  /* First simultaneous conversion */
#define ACQ02_SAMPLE_2_US               1300U  /* Second conversion */
#define ACQ02_SAMPLE_3_US               1400U  /* Third conversion */
#define ACQ02_SAMPLE_4_US               1500U  /* Fourth conversion */
#define ACQ02_POINT_PERIOD_US           1666U  /* ~1.666 ms per point (60 pts in 100 ms) */

/* Cutoff Voltages for ACQ-05 Soft Ramping */
#define PV_PEROVSKITE_CUTOFF_V_MV       1200.0f /* 1.200 V terminal cutoff */
#define PV_TANDEM_CUTOFF_V_MV           5160.0f /* 5.160 V terminal cutoff */

typedef struct {
    float v_step_mv;
    float current_target_v_mv;
    float last_current_ma;
    uint32_t interval_ms;
    uint32_t last_update_ms;
    bool fast_mode;
    uint8_t fast_mode_dwell;
    int8_t last_direction; /* +1 or -1 */
    float last_power_mw;
} mppt_state_t;

typedef struct {
    pv_channel_t channel;
    float start_v_mv;
    float end_v_mv;
    uint8_t point_index;           /* 0 to 59 */
    uint32_t point_start_time_us;
    uint8_t sample_stage;          /* 0 to 4 accepted conversions */
    float sub_samples_v[4];
    float sub_samples_i[4];
    pv_measurement_t points[PV_SWEEP_POINTS];
    bool complete;
} sweep_state_t;

typedef struct {
    pv_state_t state;
    pv_fault_t fault_code;
    pvtracer_gpio_state_t gpio;
    
    /* MPPT Trackers for both channels during Hold */
    mppt_state_t mppt_p;
    mppt_state_t mppt_t;

    /* Current active sweep configuration & state */
    sweep_state_t sweep;

    /* State Timing */
    uint32_t state_start_time_us;
    uint32_t sweep_start_time_us;

    /* DAC Command Setpoints (mV at DAC output) */
    float vset_dac_p_mv;
    float vset_dac_t_mv;

    /* Attainable hold targets (mV at cell terminal) */
    float hold_target_p_mv;
    float hold_target_t_mv;

    /* Soft-ramp state variables */
    float ramp_initial_v_mv;
    float ramp_target_v_mv;
    bool switch_toggled_in_dwell;

    /* Diagnostic log for verification */
    uint32_t switch_toggle_timestamp_us;
    float current_at_switch_toggle_ma;
} acquisition_sequencer_t;

/**
 * Initialize sequencer to safe IDLE state.
 */
void sequencer_init(acquisition_sequencer_t *seq);

/**
 * Transition from IDLE to continuous MPPT HOLD mode.
 */
void sequencer_start_hold(acquisition_sequencer_t *seq, float initial_hold_p_mv, float initial_hold_t_mv);

/**
 * Request a 60-point IV curve sweep on the specified channel.
 * Triggers transition from HOLD -> PRE_RAMP -> SWEEP.
 */
bool sequencer_request_sweep(acquisition_sequencer_t *seq, pv_channel_t ch, float start_v_mv, uint32_t current_time_us);

/**
 * Main state machine step tick (call periodically in microsecond scale or simulated time).
 * Accepts latest physical ADC measurements to drive MPPT, ramping, and sweep averaging.
 */
void sequencer_step(
    acquisition_sequencer_t *seq,
    uint32_t current_time_us,
    float measured_v_p_mv,
    float measured_i_p_ma,
    float measured_v_t_mv,
    float measured_i_t_ma
);

/**
 * Emergency trip into FAULT state.
 */
void sequencer_trip_fault(acquisition_sequencer_t *seq, pv_fault_t fault);

/**
 * Convert requested cell terminal voltage into DAC setpoint (VSET = VBIAS + Gain * Vcommand).
 */
float sequencer_vcell_to_dac_vset(pv_channel_t ch, float vcell_mv);

#ifdef __cplusplus
}
#endif

#endif /* ACQUISITION_SEQUENCER_H */
