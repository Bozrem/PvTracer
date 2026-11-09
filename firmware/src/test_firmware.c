#include <stdio.h>
#include <stdlib.h>
#include <assert.h>
#include <math.h>
#include "pvtracer_types.h"
#include "ad5676r.h"
#include "dac8562.h"
#include "ads8866.h"
#include "pvtracer_gpio.h"
#include "acquisition_sequencer.h"
#include "safety_supervisor.h"

static void test_ad5676r(void) {
    printf("Testing AD5676R octal DAC serialization...\n");
    // Test write and update DAC0 (Perovskite VSET_P)
    ad5676r_packet_t p_0 = ad5676r_set_voltage_mv(AD5676R_ADDR_DAC0, 1250.0f, PV_VREF_DAC_MV);
    assert(p_0.bytes[0] == 0x30); // (0b0011 << 4) | 0b0000 = 0x30
    assert(p_0.bytes[1] == 0x80); // 1250 / 2500 * 65535 = 32767.5 -> 32768 = 0x8000
    assert(p_0.bytes[2] == 0x00);

    // Test write and update DAC1 (Tandem VSET_T)
    ad5676r_packet_t p_1 = ad5676r_set_voltage_mv(AD5676R_ADDR_DAC1, 2500.0f, PV_VREF_DAC_MV);
    assert(p_1.bytes[0] == 0x31); // (0b0011 << 4) | 0b0001 = 0x31
    assert(p_1.bytes[1] == 0xFF);
    assert(p_1.bytes[2] == 0xFF);

    // Test software reset (CMD 0x6)
    ad5676r_packet_t p_rst = ad5676r_software_reset();
    assert(p_rst.bytes[0] == 0x60); // (0b0110 << 4) | 0b0000 = 0x60
    assert(p_rst.bytes[1] == 0x00);
    assert(p_rst.bytes[2] == 0x00);

    // Test internal reference enable (CMD 0x7, DB0 = 0)
    ad5676r_packet_t p_ref_en = ad5676r_configure_reference(true);
    assert(p_ref_en.bytes[0] == 0x70); // (0b0111 << 4) | 0b0000 = 0x70
    assert(p_ref_en.bytes[1] == 0x00);
    assert(p_ref_en.bytes[2] == 0x00);

    // Test internal reference disable (CMD 0x7, DB0 = 1)
    ad5676r_packet_t p_ref_dis = ad5676r_configure_reference(false);
    assert(p_ref_dis.bytes[0] == 0x70);
    assert(p_ref_dis.bytes[1] == 0x00);
    assert(p_ref_dis.bytes[2] == 0x01);

    // Test voltage-to-code and code-to-voltage roundtrip
    uint16_t code = ad5676r_mv_to_code(1250.0f, PV_VREF_DAC_MV);
    float mv = ad5676r_code_to_mv(code, PV_VREF_DAC_MV);
    assert(fabsf(mv - 1250.0f) < 0.1f);
    printf("AD5676R tests passed.\n");
}

static void test_dac8562(void) {
    printf("Testing DAC8562 serialization...\n");
    // Test write and update channel A
    dac8562_packet_t p_a = dac8562_set_voltage_mv(DAC8562_ADDR_DAC_A, 1250.0f, PV_VREF_DAC_MV);
    assert(p_a.bytes[0] == 0x18); // (0b011 << 3) | 0b000 = 0x18
    assert(p_a.bytes[1] == 0x80); // 1250 / 2500 * 65535 = 32767.5 -> 32768 = 0x8000
    assert(p_a.bytes[2] == 0x00);

    // Test channel B
    dac8562_packet_t p_b = dac8562_set_voltage_mv(DAC8562_ADDR_DAC_B, 2500.0f, PV_VREF_DAC_MV);
    assert(p_b.bytes[0] == 0x19); // (0b011 << 3) | 0b001 = 0x19
    assert(p_b.bytes[1] == 0xFF);
    assert(p_b.bytes[2] == 0xFF);

    // Test reset
    dac8562_packet_t p_rst = dac8562_software_reset();
    assert(p_rst.bytes[0] == 0x28); // (0b101 << 3) | 0b000 = 0x28
    assert(p_rst.bytes[1] == 0x00);
    assert(p_rst.bytes[2] == 0x00);

    // Test internal reference enable
    dac8562_packet_t p_ref = dac8562_configure_reference(true);
    assert(p_ref.bytes[0] == 0x38); // (0b111 << 3) | 0b000 = 0x38
    assert(p_ref.bytes[1] == 0x00);
    assert(p_ref.bytes[2] == 0x00);
    printf("DAC8562 tests passed.\n");
}

static void test_ads8866(void) {
    printf("Testing ADS8866 dual deserialization & engineering scaling...\n");
    uint8_t sdo_v[2] = {0x80, 0x00}; // 32768
    uint8_t sdo_i[2] = {0x40, 0x00}; // 16384
    ads8866_raw_sample_t raw = ads8866_deserialize(sdo_v, sdo_i);
    assert(raw.raw_code_v == 32768);
    assert(raw.raw_code_i == 16384);

    pv_measurement_t meas_p = ads8866_compute_measurement(CHANNEL_PEROVSKITE, raw.raw_code_v, raw.raw_code_i);
    // V_adc = 32768 / 65535 * 2560 = 1280.02 mV
    // Vcell = (1280.02 - 250.0) / 1.3988 = 736.36 mV
    assert(fabsf(meas_p.voltage_mv - 736.36f) < 0.5f);
    // I_adc = 16384 / 65535 * 2560 = 640.01 mV
    // Icell = (640.01 - 250.0) / (200 * 3.01) = 0.6478 mA
    assert(fabsf(meas_p.current_ma - 0.6478f) < 0.01f);

    pv_measurement_t meas_t = ads8866_compute_measurement(CHANNEL_TANDEM, raw.raw_code_v, raw.raw_code_i);
    // Vcell = (1280.02 - 250.0) / 0.3487 = 2953.88 mV
    assert(fabsf(meas_t.voltage_mv - 2953.88f) < 1.0f);
    // Icell = (640.01 - 250.0) / (200 * 0.511) = 3.816 mA
    assert(fabsf(meas_t.current_ma - 3.816f) < 0.05f);
    printf("ADS8866 tests passed.\n");
}

static void test_gpio_and_mutex(void) {
    printf("Testing GPIO and STATE-02 sweep mutual exclusion...\n");
    pvtracer_gpio_state_t gpio;
    gpio_init(&gpio);

    assert(!gpio.sweep_en_p);
    assert(!gpio.sweep_en_t);
    assert(!gpio.mux_en);

    // MUX channel 1 (Tandem)
    gpio_set_mux(&gpio, true, MUX_CH_TANDEM);
    assert(gpio.mux_en);
    assert(gpio.mux_a0);
    assert(!gpio.mux_a1);
    assert(!gpio.mux_a2);

    // Set Perovskite sweep return
    bool ok_p = gpio_set_sweep_en(&gpio, CHANNEL_PEROVSKITE, true);
    assert(ok_p);
    assert(gpio.sweep_en_p);
    assert(!gpio.sweep_en_t);

    // Concurrent Tandem sweep request MUST BE REJECTED
    bool ok_t = gpio_set_sweep_en(&gpio, CHANNEL_TANDEM, true);
    assert(!ok_t);
    assert(gpio.sweep_en_p);
    assert(!gpio.sweep_en_t);

    gpio_safe_all_off(&gpio);
    assert(!gpio.sweep_en_p);
    assert(!gpio.sweep_en_t);
    assert(!gpio.mux_en);
    printf("GPIO tests passed.\n");
}

static void test_sequencer_and_acq05(void) {
    printf("Testing sequencer state machine & ACQ-05 soft-ramp timing...\n");
    acquisition_sequencer_t seq;
    sequencer_init(&seq);
    assert(seq.state == STATE_IDLE);

    sequencer_start_hold(&seq, 800.0f, 3500.0f);
    assert(seq.state == STATE_HOLD);

    // Request sweep
    uint32_t t_start = 10000;
    bool req = sequencer_request_sweep(&seq, CHANNEL_PEROVSKITE, 1000.0f, t_start);
    assert(req);
    assert(seq.state == STATE_PRE_RAMP);

    // Step through pre-ramp
    uint32_t switch_toggle_time = 0;
    for (uint32_t t = t_start + 10; t <= t_start + 2500; t += 10) {
        float i_meas = (t < t_start + 500) ? 2.5f * (1.0f - (float)(t - t_start) / 500.0f) : 0.0f;
        sequencer_step(&seq, t, 800.0f, i_meas, 3500.0f, 16.0f);
        if (seq.gpio.sweep_en_p && switch_toggle_time == 0) {
            switch_toggle_time = t;
        }
    }

    // Verify switch toggled inside dwell (500 us to 1000 us)
    assert(switch_toggle_time >= t_start + 500);
    assert(switch_toggle_time <= t_start + 1000);
    assert(seq.state == STATE_SWEEP);

    printf("ACQ-05 pre-ramp switch toggle verified at delta = %u us (inside dwell).\n",
           switch_toggle_time - t_start);
}

static void test_safety_supervisor(void) {
    printf("Testing STATE-02 safety supervisor watchdog and trip limits...\n");
    acquisition_sequencer_t seq;
    safety_supervisor_t sup;
    sequencer_init(&seq);
    supervisor_init(&sup);

    sequencer_start_hold(&seq, 800.0f, 3500.0f);
    supervisor_feed_heartbeat(&sup, 100);

    // Overcurrent on Perovskite (> 3.5 mA)
    bool ok1 = supervisor_check(&sup, &seq, 200, 3.8f, 16.0f);
    assert(!ok1);
    assert(sup.tripped);
    assert(sup.trip_reason == FAULT_OVERCURRENT);
    assert(seq.state == STATE_FAULT);
    assert(!seq.gpio.sweep_en_p);
    assert(!seq.gpio.sweep_en_t);

    // Reset and test communication loss
    supervisor_reset(&sup, &seq, 300);
    assert(!sup.tripped);
    assert(seq.state == STATE_IDLE);

    sequencer_start_hold(&seq, 800.0f, 3500.0f);
    supervisor_feed_heartbeat(&sup, 350);

    // Advance 1100 ms without heartbeat -> trip
    bool ok2 = supervisor_check(&sup, &seq, 1460, 2.5f, 16.0f);
    assert(!ok2);
    assert(sup.tripped);
    assert(sup.trip_reason == FAULT_COMM_LOSS);
    assert(seq.state == STATE_FAULT);

    printf("Safety supervisor tests passed.\n");
}

int main(void) {
    printf("=== PvTracer C Firmware Unit Test Suite ===\n");
    test_ad5676r();
    test_dac8562();
    test_ads8866();
    test_gpio_and_mutex();
    test_sequencer_and_acq05();
    test_safety_supervisor();
    printf("All C firmware unit tests passed successfully!\n");
    return 0;
}
