#include "pvtracer_gpio.h"

void gpio_init(pvtracer_gpio_state_t *state) {
    if (!state) return;
    state->mux_en = false;
    state->mux_a0 = false;
    state->mux_a1 = false;
    state->mux_a2 = false;
    state->sweep_en_p = false; /* TS5A3159 COM -> NC (VCOMP) = Hold Mode */
    state->sweep_en_t = false; /* TS5A3159 COM -> NC (VCOMP) = Hold Mode */
    state->dac_sync_n = true;  /* Active-low SYNC idle high */
    state->dac_reset_n = true; /* Active-low RESET idle high */
    state->adc_convst = false; /* CONVST idle low */
}

void gpio_set_mux(pvtracer_gpio_state_t *state, bool enable, mux_channel_t ch) {
    if (!state) return;
    state->mux_en = enable;
    if (enable) {
        state->mux_a0 = ((uint8_t)ch & 0x01U) != 0U;
        state->mux_a1 = ((uint8_t)ch & 0x02U) != 0U;
        state->mux_a2 = ((uint8_t)ch & 0x04U) != 0U;
    } else {
        state->mux_a0 = false;
        state->mux_a1 = false;
        state->mux_a2 = false;
    }
}

bool gpio_set_sweep_en(pvtracer_gpio_state_t *state, pv_channel_t ch, bool enable) {
    if (!state) return false;

    if (enable) {
        /* STATE-02: Exactly one channel in sweep at any time */
        if (ch == CHANNEL_PEROVSKITE) {
            if (state->sweep_en_t) {
                /* Tandem is currently sweeping; reject concurrent sweep */
                return false;
            }
            state->sweep_en_p = true;
        } else if (ch == CHANNEL_TANDEM) {
            if (state->sweep_en_p) {
                /* Perovskite is currently sweeping; reject concurrent sweep */
                return false;
            }
            state->sweep_en_t = true;
        } else {
            return false;
        }
    } else {
        /* De-asserting sweep return (returning to Hold mode) */
        if (ch == CHANNEL_PEROVSKITE) {
            state->sweep_en_p = false;
        } else if (ch == CHANNEL_TANDEM) {
            state->sweep_en_t = false;
        }
    }
    return true;
}

void gpio_pulse_adc_convst(pvtracer_gpio_state_t *state, bool high) {
    if (!state) return;
    state->adc_convst = high;
}

void gpio_safe_all_off(pvtracer_gpio_state_t *state) {
    if (!state) return;
    state->sweep_en_p = false; /* Force Hold mode */
    state->sweep_en_t = false; /* Force Hold mode */
    state->mux_en = false;      /* Disable MUX */
    state->adc_convst = false;
    state->dac_sync_n = true;
}
