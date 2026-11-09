#include "acquisition_sequencer.h"
#include <string.h>
#include <math.h>

float sequencer_vcell_to_dac_vset(pv_channel_t ch, float vcell_mv) {
    /* VSET = VBIAS + Gain * Vcell */
    if (ch == CHANNEL_PEROVSKITE) {
        return PV_VBIAS_MV + PV_GAIN_P * vcell_mv;
    } else {
        return PV_VBIAS_MV + PV_GAIN_T * vcell_mv;
    }
}

static void update_dac_outputs(acquisition_sequencer_t *seq) {
    if (!seq) return;
    seq->vset_dac_p_mv = sequencer_vcell_to_dac_vset(CHANNEL_PEROVSKITE, seq->hold_target_p_mv);
    seq->vset_dac_t_mv = sequencer_vcell_to_dac_vset(CHANNEL_TANDEM, seq->hold_target_t_mv);
}

void sequencer_init(acquisition_sequencer_t *seq) {
    if (!seq) return;
    memset(seq, 0, sizeof(*seq));

    seq->state = STATE_IDLE;
    seq->fault_code = FAULT_NONE;
    gpio_init(&seq->gpio);

    /* Default hold targets: Perovskite 800 mV, Tandem 3500 mV */
    seq->hold_target_p_mv = 800.0f;
    seq->hold_target_t_mv = 3500.0f;

    /* Initialize MPPT controllers */
    seq->mppt_p.v_step_mv = PV_PEROVSKITE_STEP_MV; /* 5 mV */
    seq->mppt_p.current_target_v_mv = seq->hold_target_p_mv;
    seq->mppt_p.interval_ms = PV_MPPT_BASE_INTERVAL_MS;
    seq->mppt_p.last_direction = 1;
    seq->mppt_p.fast_mode = false;

    seq->mppt_t.v_step_mv = PV_TANDEM_STEP_MV;     /* 20 mV */
    seq->mppt_t.current_target_v_mv = seq->hold_target_t_mv;
    seq->mppt_t.interval_ms = PV_MPPT_BASE_INTERVAL_MS;
    seq->mppt_t.last_direction = 1;
    seq->mppt_t.fast_mode = false;

    update_dac_outputs(seq);
}

void sequencer_start_hold(acquisition_sequencer_t *seq, float initial_hold_p_mv, float initial_hold_t_mv) {
    if (!seq || seq->state == STATE_FAULT) return;
    seq->hold_target_p_mv = initial_hold_p_mv;
    seq->hold_target_t_mv = initial_hold_t_mv;
    seq->mppt_p.current_target_v_mv = initial_hold_p_mv;
    seq->mppt_t.current_target_v_mv = initial_hold_t_mv;

    /* Set return switches to Hold mode */
    gpio_set_sweep_en(&seq->gpio, CHANNEL_PEROVSKITE, false);
    gpio_set_sweep_en(&seq->gpio, CHANNEL_TANDEM, false);

    /* Set MUX enabled to Perovskite initially */
    gpio_set_mux(&seq->gpio, true, MUX_CH_PEROVSKITE);

    update_dac_outputs(seq);
    seq->state = STATE_HOLD;
}

bool sequencer_request_sweep(acquisition_sequencer_t *seq, pv_channel_t ch, float start_v_mv, uint32_t current_time_us) {
    if (!seq) return false;
    if (seq->state == STATE_FAULT) return false;
    if (seq->state == STATE_SWEEP || seq->state == STATE_PRE_RAMP || seq->state == STATE_POST_RAMP) {
        /* STATE-02: Reject concurrent/duplicate sweep requests */
        return false;
    }

    seq->sweep.channel = ch;
    seq->sweep.start_v_mv = start_v_mv;
    seq->sweep.end_v_mv = 0.0f; /* Proposal P1: 0.0 V command endpoint */
    seq->sweep.point_index = 0;
    seq->sweep.sample_stage = 0;
    seq->sweep.complete = false;

    /* Prepare ACQ-05 Pre-Switch Soft Ramp */
    seq->ramp_initial_v_mv = (ch == CHANNEL_PEROVSKITE) ? seq->hold_target_p_mv : seq->hold_target_t_mv;
    seq->ramp_target_v_mv  = (ch == CHANNEL_PEROVSKITE) ? PV_PEROVSKITE_CUTOFF_V_MV : PV_TANDEM_CUTOFF_V_MV;
    seq->switch_toggled_in_dwell = false;
    seq->switch_toggle_timestamp_us = 0;

    seq->state = STATE_PRE_RAMP;
    seq->state_start_time_us = current_time_us;
    seq->sweep_start_time_us = current_time_us;

    return true;
}

static void step_mppt_channel(
    mppt_state_t *mppt,
    float *target_v_mv,
    float meas_v_mv,
    float meas_i_ma,
    uint32_t current_time_ms
) {
    if (!mppt || !target_v_mv) return;

    if (mppt->last_update_ms == 0) {
        mppt->last_update_ms = current_time_ms;
        mppt->last_current_ma = meas_i_ma;
        mppt->last_power_mw = (meas_v_mv * meas_i_ma) / 1000.0f;
        return;
    }

    uint32_t dt_ms = current_time_ms - mppt->last_update_ms;
    if (dt_ms < mppt->interval_ms) {
        return;
    }

    mppt->last_update_ms = current_time_ms;

    /* Check relative delta I threshold for fast mode (Proposal P3: 5%) */
    if (mppt->last_current_ma > 0.1f) {
        float delta_i_rel = fabsf(meas_i_ma - mppt->last_current_ma) / mppt->last_current_ma;
        if (delta_i_rel >= PV_MPPT_DELTA_I_THRESH) {
            mppt->fast_mode = true;
            mppt->interval_ms = PV_MPPT_FAST_INTERVAL_MS; /* 100 ms */
            mppt->fast_mode_dwell = 0;
        } else if (mppt->fast_mode) {
            mppt->fast_mode_dwell++;
            if (mppt->fast_mode_dwell >= PV_MPPT_DWELL_COUNT) {
                mppt->fast_mode = false;
                mppt->interval_ms = PV_MPPT_BASE_INTERVAL_MS; /* 1.0 s */
                mppt->fast_mode_dwell = 0;
            }
        }
    }

    /* Perturb & Observe Step */
    float power_mw = (meas_v_mv * meas_i_ma) / 1000.0f;
    float delta_p = power_mw - mppt->last_power_mw;

    if (delta_p > 0.001f) {
        /* Continued improvement in current direction */
        *target_v_mv += (float)mppt->last_direction * mppt->v_step_mv;
    } else if (delta_p < -0.001f) {
        /* Power dropped: reverse direction */
        mppt->last_direction = -mppt->last_direction;
        *target_v_mv += (float)mppt->last_direction * mppt->v_step_mv;
    }

    /* Clamp targets */
    if (*target_v_mv < 50.0f) *target_v_mv = 50.0f;
    if (*target_v_mv > 6000.0f) *target_v_mv = 6000.0f;

    mppt->current_target_v_mv = *target_v_mv;
    mppt->last_current_ma = meas_i_ma;
    mppt->last_power_mw = power_mw;
}

void sequencer_step(
    acquisition_sequencer_t *seq,
    uint32_t current_time_us,
    float measured_v_p_mv,
    float measured_i_p_ma,
    float measured_v_t_mv,
    float measured_i_t_ma
) {
    if (!seq) return;
    if (seq->state == STATE_FAULT) {
        gpio_safe_all_off(&seq->gpio);
        return;
    }

    uint32_t current_time_ms = current_time_us / 1000U;

    switch (seq->state) {
        case STATE_IDLE:
            break;

        case STATE_HOLD: {
            /* Run MPPT Active Hold Loop on both channels */
            step_mppt_channel(&seq->mppt_p, &seq->hold_target_p_mv, measured_v_p_mv, measured_i_p_ma, current_time_ms);
            step_mppt_channel(&seq->mppt_t, &seq->hold_target_t_mv, measured_v_t_mv, measured_i_t_ma, current_time_ms);
            update_dac_outputs(seq);
            break;
        }

        case STATE_PRE_RAMP: {
            /*
             * ACQ-05 Pre-Switch Soft Ramp:
             * Phase 1 (0 to 500 us): Ramp setpoint to Cutoff
             * Phase 2 (500 to 1000 us): Dwell at Cutoff (current falls to 0.0 mA)
             * Phase 2 Switch: Toggle SWEEP_EN = 1 during dwell
             * Phase 3 (1000 to 2000 us): Slew setpoint to sweep start voltage
             */
            uint32_t elapsed_us = current_time_us - seq->state_start_time_us;
            pv_channel_t ch = seq->sweep.channel;

            if (elapsed_us < ACQ05_RAMP_DURATION_US) {
                /* Phase 1: Linear ramp towards cutoff */
                float alpha = (float)elapsed_us / (float)ACQ05_RAMP_DURATION_US;
                float v_cell = seq->ramp_initial_v_mv + alpha * (seq->ramp_target_v_mv - seq->ramp_initial_v_mv);
                if (ch == CHANNEL_PEROVSKITE) {
                    seq->vset_dac_p_mv = sequencer_vcell_to_dac_vset(ch, v_cell);
                } else {
                    seq->vset_dac_t_mv = sequencer_vcell_to_dac_vset(ch, v_cell);
                }
            } else if (elapsed_us < (ACQ05_RAMP_DURATION_US + ACQ05_DWELL_DURATION_US)) {
                /* Phase 2: Dwell at cutoff */
                if (ch == CHANNEL_PEROVSKITE) {
                    seq->vset_dac_p_mv = sequencer_vcell_to_dac_vset(ch, seq->ramp_target_v_mv);
                } else {
                    seq->vset_dac_t_mv = sequencer_vcell_to_dac_vset(ch, seq->ramp_target_v_mv);
                }

                /* Actuate return switch strictly during dwell when current is 0.0 mA */
                if (!seq->switch_toggled_in_dwell) {
                    gpio_set_sweep_en(&seq->gpio, ch, true);
                    seq->switch_toggled_in_dwell = true;
                    seq->switch_toggle_timestamp_us = current_time_us;
                    seq->current_at_switch_toggle_ma = (ch == CHANNEL_PEROVSKITE) ? measured_i_p_ma : measured_i_t_ma;
                }
            } else if (elapsed_us < (ACQ05_RAMP_DURATION_US + ACQ05_DWELL_DURATION_US + ACQ05_RESTORE_DURATION_US)) {
                /* Phase 3: Slew towards initial sweep voltage */
                uint32_t restore_elapsed_us = elapsed_us - (ACQ05_RAMP_DURATION_US + ACQ05_DWELL_DURATION_US);
                float alpha = (float)restore_elapsed_us / (float)ACQ05_RESTORE_DURATION_US;
                float v_cell = seq->ramp_target_v_mv + alpha * (seq->sweep.start_v_mv - seq->ramp_target_v_mv);
                if (ch == CHANNEL_PEROVSKITE) {
                    seq->vset_dac_p_mv = sequencer_vcell_to_dac_vset(ch, v_cell);
                } else {
                    seq->vset_dac_t_mv = sequencer_vcell_to_dac_vset(ch, v_cell);
                }
            } else {
                /* Transition to SWEEP */
                seq->state = STATE_SWEEP;
                seq->state_start_time_us = current_time_us;
                seq->sweep.point_index = 0;
                seq->sweep.point_start_time_us = current_time_us;
                seq->sweep.sample_stage = 0;

                /* Configure MUX for sweeping channel */
                mux_channel_t mux_ch = (ch == CHANNEL_PEROVSKITE) ? MUX_CH_PEROVSKITE : MUX_CH_TANDEM;
                gpio_set_mux(&seq->gpio, true, mux_ch);

                /* Set setpoint for first point */
                float v_pt = seq->sweep.start_v_mv;
                if (ch == CHANNEL_PEROVSKITE) {
                    seq->vset_dac_p_mv = sequencer_vcell_to_dac_vset(ch, v_pt);
                } else {
                    seq->vset_dac_t_mv = sequencer_vcell_to_dac_vset(ch, v_pt);
                }
            }
            break;
        }

        case STATE_SWEEP: {
            /*
             * ACQ-01 / ACQ-02: 60-point IV Curve Sweep
             * Point schedule: 59 evenly spaced intervals from start_v_mv down to 0.0 mV.
             * Per-point schedule:
             *   t = 0: DAC updated
             *   t = 1200 us: Sample 1
             *   t = 1300 us: Sample 2
             *   t = 1400 us: Sample 3
             *   t = 1500 us: Sample 4
             *   Report point = average(4 samples)
             *   Period = 1666 us per point (100 ms total / 60 points)
             */
            pv_channel_t ch = seq->sweep.channel;
            uint32_t point_rel_us = current_time_us - seq->sweep.point_start_time_us;
            float cur_v = (ch == CHANNEL_PEROVSKITE) ? measured_v_p_mv : measured_v_t_mv;
            float cur_i = (ch == CHANNEL_PEROVSKITE) ? measured_i_p_ma : measured_i_t_ma;

            /* Check and acquire sub-samples according to ACQ-02 schedule */
            if (point_rel_us >= ACQ02_SAMPLE_1_US && seq->sweep.sample_stage == 0) {
                gpio_pulse_adc_convst(&seq->gpio, true);
                seq->sweep.sub_samples_v[0] = cur_v;
                seq->sweep.sub_samples_i[0] = cur_i;
                seq->sweep.sample_stage = 1;
            } else if (point_rel_us >= ACQ02_SAMPLE_2_US && seq->sweep.sample_stage == 1) {
                gpio_pulse_adc_convst(&seq->gpio, true);
                seq->sweep.sub_samples_v[1] = cur_v;
                seq->sweep.sub_samples_i[1] = cur_i;
                seq->sweep.sample_stage = 2;
            } else if (point_rel_us >= ACQ02_SAMPLE_3_US && seq->sweep.sample_stage == 2) {
                gpio_pulse_adc_convst(&seq->gpio, true);
                seq->sweep.sub_samples_v[2] = cur_v;
                seq->sweep.sub_samples_i[2] = cur_i;
                seq->sweep.sample_stage = 3;
            } else if (point_rel_us >= ACQ02_SAMPLE_4_US && seq->sweep.sample_stage == 3) {
                gpio_pulse_adc_convst(&seq->gpio, true);
                seq->sweep.sub_samples_v[3] = cur_v;
                seq->sweep.sub_samples_i[3] = cur_i;
                seq->sweep.sample_stage = 4;

                /* Compute 4-sample average per ACQ-02 */
                float avg_v = (seq->sweep.sub_samples_v[0] + seq->sweep.sub_samples_v[1] +
                               seq->sweep.sub_samples_v[2] + seq->sweep.sub_samples_v[3]) * 0.25f;
                float avg_i = (seq->sweep.sub_samples_i[0] + seq->sweep.sub_samples_i[1] +
                               seq->sweep.sub_samples_i[2] + seq->sweep.sub_samples_i[3]) * 0.25f;

                uint8_t idx = seq->sweep.point_index;
                seq->sweep.points[idx].voltage_mv = avg_v;
                seq->sweep.points[idx].current_ma = avg_i;
                seq->sweep.points[idx].valid = true;
            }

            /* Advance to next point or complete sweep */
            if (point_rel_us >= ACQ02_POINT_PERIOD_US) {
                seq->sweep.point_index++;
                if (seq->sweep.point_index < PV_SWEEP_POINTS) {
                    /* Advance to next point */
                    seq->sweep.point_start_time_us = current_time_us;
                    seq->sweep.sample_stage = 0;
                    gpio_pulse_adc_convst(&seq->gpio, false);

                    /* Calculate next DAC command */
                    float alpha = (float)seq->sweep.point_index / (float)(PV_SWEEP_POINTS - 1);
                    float next_v = seq->sweep.start_v_mv * (1.0f - alpha);
                    if (ch == CHANNEL_PEROVSKITE) {
                        seq->vset_dac_p_mv = sequencer_vcell_to_dac_vset(ch, next_v);
                    } else {
                        seq->vset_dac_t_mv = sequencer_vcell_to_dac_vset(ch, next_v);
                    }
                } else {
                    /* Sweep complete; enter POST_RAMP */
                    seq->sweep.complete = true;
                    seq->state = STATE_POST_RAMP;
                    seq->state_start_time_us = current_time_us;
                    seq->ramp_initial_v_mv = 0.0f; /* Sweep ended at 0.0 V command */
                    seq->ramp_target_v_mv = (ch == CHANNEL_PEROVSKITE) ? PV_PEROVSKITE_CUTOFF_V_MV : PV_TANDEM_CUTOFF_V_MV;
                    seq->switch_toggled_in_dwell = false;
                }
            }
            break;
        }

        case STATE_POST_RAMP: {
            /*
             * ACQ-05 Post-Switch Soft Ramp:
             * Phase 1 (0 to 500 us): Ramp from 0.0 V command to Cutoff
             * Phase 2 (500 to 1000 us): Dwell at Cutoff (current falls to 0.0 mA)
             * Phase 2 Switch: Toggle SWEEP_EN = 0 (returning to VCOMP = Hold mode)
             * Phase 3 (1000 to 2000 us): Smoothly restore prior hold target
             */
            uint32_t elapsed_us = current_time_us - seq->state_start_time_us;
            pv_channel_t ch = seq->sweep.channel;

            if (elapsed_us < ACQ05_RAMP_DURATION_US) {
                float alpha = (float)elapsed_us / (float)ACQ05_RAMP_DURATION_US;
                float v_cell = seq->ramp_initial_v_mv + alpha * (seq->ramp_target_v_mv - seq->ramp_initial_v_mv);
                if (ch == CHANNEL_PEROVSKITE) {
                    seq->vset_dac_p_mv = sequencer_vcell_to_dac_vset(ch, v_cell);
                } else {
                    seq->vset_dac_t_mv = sequencer_vcell_to_dac_vset(ch, v_cell);
                }
            } else if (elapsed_us < (ACQ05_RAMP_DURATION_US + ACQ05_DWELL_DURATION_US)) {
                if (ch == CHANNEL_PEROVSKITE) {
                    seq->vset_dac_p_mv = sequencer_vcell_to_dac_vset(ch, seq->ramp_target_v_mv);
                } else {
                    seq->vset_dac_t_mv = sequencer_vcell_to_dac_vset(ch, seq->ramp_target_v_mv);
                }

                if (!seq->switch_toggled_in_dwell) {
                    gpio_set_sweep_en(&seq->gpio, ch, false); /* Switch COM -> NC (VCOMP) = Hold */
                    seq->switch_toggled_in_dwell = true;
                    seq->switch_toggle_timestamp_us = current_time_us;
                    seq->current_at_switch_toggle_ma = (ch == CHANNEL_PEROVSKITE) ? measured_i_p_ma : measured_i_t_ma;
                }
            } else if (elapsed_us < (ACQ05_RAMP_DURATION_US + ACQ05_DWELL_DURATION_US + ACQ05_RESTORE_DURATION_US)) {
                uint32_t restore_elapsed_us = elapsed_us - (ACQ05_RAMP_DURATION_US + ACQ05_DWELL_DURATION_US);
                float alpha = (float)restore_elapsed_us / (float)ACQ05_RESTORE_DURATION_US;
                float final_target = (ch == CHANNEL_PEROVSKITE) ? seq->hold_target_p_mv : seq->hold_target_t_mv;
                float v_cell = seq->ramp_target_v_mv + alpha * (final_target - seq->ramp_target_v_mv);
                if (ch == CHANNEL_PEROVSKITE) {
                    seq->vset_dac_p_mv = sequencer_vcell_to_dac_vset(ch, v_cell);
                } else {
                    seq->vset_dac_t_mv = sequencer_vcell_to_dac_vset(ch, v_cell);
                }
            } else {
                /* Return to steady-state HOLD */
                seq->state = STATE_HOLD;
                seq->state_start_time_us = current_time_us;
                update_dac_outputs(seq);
            }
            break;
        }

        default:
            break;
    }
}

void sequencer_trip_fault(acquisition_sequencer_t *seq, pv_fault_t fault) {
    if (!seq) return;
    seq->state = STATE_FAULT;
    seq->fault_code = fault;
    gpio_safe_all_off(&seq->gpio);

    /* Force DAC setpoints to safe zero-command (VSET = VBIAS) */
    seq->vset_dac_p_mv = PV_VBIAS_MV;
    seq->vset_dac_t_mv = PV_VBIAS_MV;
}
