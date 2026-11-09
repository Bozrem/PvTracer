#include "safety_supervisor.h"
#include <math.h>

void supervisor_init(safety_supervisor_t *sup) {
    if (!sup) return;
    sup->last_heartbeat_time_ms = 0;
    sup->heartbeat_timeout_ms = SUPERVISOR_HEARTBEAT_TIMEOUT_MS;
    sup->sweep_watchdog_timeout_ms = SUPERVISOR_SWEEP_WATCHDOG_MS;
    sup->max_i_perovskite_ma = PV_PEROVSKITE_MAX_I_MA; /* 3.5 mA */
    sup->max_i_tandem_ma     = PV_TANDEM_MAX_I_MA;     /* 20.0 mA */
    sup->tripped = false;
    sup->trip_reason = FAULT_NONE;
    sup->trip_timestamp_ms = 0;
}

void supervisor_feed_heartbeat(safety_supervisor_t *sup, uint32_t current_time_ms) {
    if (!sup) return;
    sup->last_heartbeat_time_ms = current_time_ms;
}

void supervisor_safe_shutdown(
    safety_supervisor_t *sup,
    acquisition_sequencer_t *seq,
    pv_fault_t reason,
    uint32_t current_time_ms
) {
    if (!sup) return;
    sup->tripped = true;
    sup->trip_reason = reason;
    sup->trip_timestamp_ms = current_time_ms;

    if (seq) {
        sequencer_trip_fault(seq, reason);
    }
}

bool supervisor_check(
    safety_supervisor_t *sup,
    acquisition_sequencer_t *seq,
    uint32_t current_time_ms,
    float current_p_ma,
    float current_t_ma
) {
    if (!sup || !seq) return false;

    if (sup->tripped) {
        /* Already in tripped state; enforce safe shutdown */
        sequencer_trip_fault(seq, sup->trip_reason);
        return false;
    }

    /* 1. Host Communication Loss Check */
    if (sup->last_heartbeat_time_ms > 0) {
        if ((current_time_ms - sup->last_heartbeat_time_ms) > sup->heartbeat_timeout_ms) {
            supervisor_safe_shutdown(sup, seq, FAULT_COMM_LOSS, current_time_ms);
            return false;
        }
    }

    /* 2. Over-current Trip Check */
    if (fabsf(current_p_ma) > sup->max_i_perovskite_ma || fabsf(current_t_ma) > sup->max_i_tandem_ma) {
        supervisor_safe_shutdown(sup, seq, FAULT_OVERCURRENT, current_time_ms);
        return false;
    }

    /* 3. Sweep Duration Watchdog (STATE-02: stuck sweep must end within 250 ms) */
    if (seq->state == STATE_SWEEP || seq->state == STATE_PRE_RAMP || seq->state == STATE_POST_RAMP) {
        uint32_t sweep_duration_ms = (current_time_ms >= (seq->sweep_start_time_us / 1000U))
            ? (current_time_ms - (seq->sweep_start_time_us / 1000U))
            : 0;

        if (sweep_duration_ms > sup->sweep_watchdog_timeout_ms) {
            supervisor_safe_shutdown(sup, seq, FAULT_SWEEP_TIMEOUT, current_time_ms);
            return false;
        }
    }

    return true;
}

bool supervisor_reset(safety_supervisor_t *sup, acquisition_sequencer_t *seq, uint32_t current_time_ms) {
    if (!sup || !seq) return false;
    sup->tripped = false;
    sup->trip_reason = FAULT_NONE;
    sup->last_heartbeat_time_ms = current_time_ms;
    sequencer_init(seq);
    return true;
}
