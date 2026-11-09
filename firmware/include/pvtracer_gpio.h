#ifndef PVTRACER_GPIO_H
#define PVTRACER_GPIO_H

#include "pvtracer_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/*
 * GPIO Line Definitions for PvTracer Rev A Bench Controller:
 * - TMUX1108 multiplexer controls: MUX_A0, MUX_A1, MUX_A2, MUX_EN
 * - SPDT return switch controls: SWEEP_EN_P, SWEEP_EN_T
 * - DAC control: DAC_SYNC_N, DAC_RESET_N
 * - ADC control: ADC_CONVST
 */

typedef enum {
    MUX_CH_PEROVSKITE = 0, /* S1: VMEAS_P / IMEAS_P */
    MUX_CH_TANDEM     = 1, /* S2: VMEAS_T / IMEAS_T */
    MUX_CH_GND_1      = 2, /* S3: GND diagnostic */
    MUX_CH_VBIAS      = 3, /* S4: VBIAS diagnostic */
    MUX_CH_GND_2      = 4, /* S5: GND diagnostic */
    MUX_CH_GND_3      = 5, /* S6: GND diagnostic */
    MUX_CH_VCOMP      = 6, /* S7: VCOMP diagnostic */
    MUX_CH_VREF_DIV2  = 7  /* S8: VREF_DIV2 diagnostic */
} mux_channel_t;

typedef struct {
    bool mux_en;
    bool mux_a0;
    bool mux_a1;
    bool mux_a2;
    bool sweep_en_p;
    bool sweep_en_t;
    bool dac_sync_n;
    bool dac_reset_n;
    bool adc_convst;
} pvtracer_gpio_state_t;

/**
 * Initialize GPIO states to safe defaults:
 * All sweep returns disabled (0 = Hold mode), MUX disabled, DAC reset deasserted, CONVST low.
 */
void gpio_init(pvtracer_gpio_state_t *state);

/**
 * Configure TMUX1108 channel selection.
 */
void gpio_set_mux(pvtracer_gpio_state_t *state, bool enable, mux_channel_t ch);

/**
 * Configure SPDT sweep return switch for selected channel.
 * Strictly enforces mutual exclusion (STATE-02): at most one channel can have SWEEP_EN active.
 * Returns true if successful, false if mutual exclusion or invalid request prevented setting.
 */
bool gpio_set_sweep_en(pvtracer_gpio_state_t *state, pv_channel_t ch, bool enable);

/**
 * Trigger an ADC conversion edge on ADC_CONVST.
 */
void gpio_pulse_adc_convst(pvtracer_gpio_state_t *state, bool high);

/**
 * Safe shutdown: de-assert all sweep returns (forces Hold mode) and disable MUX.
 */
void gpio_safe_all_off(pvtracer_gpio_state_t *state);

#ifdef __cplusplus
}
#endif

#endif /* PVTRACER_GPIO_H */
