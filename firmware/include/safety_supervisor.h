#ifndef SAFETY_SUPERVISOR_H
#define SAFETY_SUPERVISOR_H

#include "pvtracer_types.h"
#include "acquisition_sequencer.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Watchdog Timeouts (in milliseconds) */
#define SUPERVISOR_HEARTBEAT_TIMEOUT_MS  1000U /* 1.0 s host communication loss threshold */
#define SUPERVISOR_SWEEP_WATCHDOG_MS     250U  /* 250 ms maximum sweep timeout (STATE-02) */

typedef struct {
    uint32_t last_heartbeat_time_ms;
    uint32_t heartbeat_timeout_ms;
    uint32_t sweep_watchdog_timeout_ms;
    float max_i_perovskite_ma;
    float max_i_tandem_ma;
    bool tripped;
    pv_fault_t trip_reason;
    uint32_t trip_timestamp_ms;
} safety_supervisor_t;

/**
 * Initialize safety supervisor.
 */
void supervisor_init(safety_supervisor_t *sup);

/**
 * Feed watchdog / host communication heartbeat.
 */
void supervisor_feed_heartbeat(safety_supervisor_t *sup, uint32_t current_time_ms);

/**
 * Perform supervisor checks:
 * 1. Sweep duration watchdog (ends stuck sweep within 250 ms per STATE-02).
 * 2. Host communication loss timeout.
 * 3. Over-current trip checking (> 3.5 mA Perovskite, > 20.0 mA Tandem).
 *
 * If any violation is detected, immediately performs safe shutdown:
 * de-asserts SWEEP_EN, resets DAC setpoints to safe zero-command (0.0 V), disables MUX.
 *
 * Returns true if system is healthy, false if tripped into FAULT state.
 */
bool supervisor_check(
    safety_supervisor_t *sup,
    acquisition_sequencer_t *seq,
    uint32_t current_time_ms,
    float current_p_ma,
    float current_t_ma
);

/**
 * Force manual emergency safe shutdown with specified fault code.
 */
void supervisor_safe_shutdown(safety_supervisor_t *sup, acquisition_sequencer_t *seq, pv_fault_t reason, uint32_t current_time_ms);

/**
 * Clear tripped state and restore sequencer to IDLE after host verification.
 */
bool supervisor_reset(safety_supervisor_t *sup, acquisition_sequencer_t *seq, uint32_t current_time_ms);

#ifdef __cplusplus
}
#endif

#endif /* SAFETY_SUPERVISOR_H */
