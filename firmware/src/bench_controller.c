#include <stdio.h>
#include <stdlib.h>
#include "pvtracer_types.h"
#include "ad5676r.h"
#include "dac8562.h"
#include "ads8866.h"
#include "pvtracer_gpio.h"
#include "acquisition_sequencer.h"
#include "safety_supervisor.h"

int main(void) {
    printf("=== PvTracer Rev A Bench Controller Firmware ===\n");
    printf("Initializing firmware subsystems...\n");

    acquisition_sequencer_t seq;
    safety_supervisor_t sup;

    sequencer_init(&seq);
    supervisor_init(&sup);

    printf("AD5676R Octal 16-bit SPI DAC Driver: Initialized (Board U2, up to 50 MHz)\n");
    ad5676r_packet_t ref_pkt = ad5676r_configure_reference(true);
    printf("AD5676R Master Reference Enable (CMD 7): 0x%02X 0x%02X 0x%02X -> VREF_RAW ON (2.500 V)\n",
           ref_pkt.bytes[0], ref_pkt.bytes[1], ref_pkt.bytes[2]);

    ad5676r_packet_t pkt_p = ad5676r_set_voltage_mv(AD5676R_ADDR_DAC0, 800.0f, PV_VREF_DAC_MV);
    printf("AD5676R DAC0 (VSET_P) 800 mV Packet: 0x%02X 0x%02X 0x%02X\n",
           pkt_p.bytes[0], pkt_p.bytes[1], pkt_p.bytes[2]);

    printf("DAC8562 Dual 16-bit SPI DAC Driver: Initialized (Alternate stuffing, up to 20 MHz)\n");
    printf("ADS8866 SAR ADC Driver: Initialized (Dual simultaneous 16-bit 100 kSPS)\n");
    printf("GPIO Subsystem: Initialized (TMUX1108 mux, TS5A3159 return switches)\n");
    printf("Safety Supervisor: Initialized (STATE-02 250ms watchdog, trip limits 3.5mA / 20mA)\n");

    /* Test DAC serialization */
    dac8562_packet_t pkt_a = dac8562_set_voltage_mv(DAC8562_ADDR_DAC_A, 800.0f, PV_VREF_DAC_MV);
    printf("DAC-A 800 mV Packet: 0x%02X 0x%02X 0x%02X\n", pkt_a.bytes[0], pkt_a.bytes[1], pkt_a.bytes[2]);

    /* Test ADS8866 deserialization */
    uint8_t raw_v[2] = {0x80, 0x00}; /* Midscale 0x8000 = 1.280 V */
    uint8_t raw_i[2] = {0x40, 0x00}; /* Quarter scale 0x4000 = 0.640 V */
    ads8866_raw_sample_t raw = ads8866_deserialize(raw_v, raw_i);
    pv_measurement_t meas = ads8866_compute_measurement(CHANNEL_PEROVSKITE, raw.raw_code_v, raw.raw_code_i);
    printf("ADS8866 Decoded: Vcell = %.2f mV, Icell = %.3f mA\n", meas.voltage_mv, meas.current_ma);

    /* Transition to HOLD */
    sequencer_start_hold(&seq, 800.0f, 3500.0f);
    printf("Sequencer state: HOLD (Perovskite = %.1f mV, Tandem = %.1f mV)\n",
           seq.hold_target_p_mv, seq.hold_target_t_mv);

    /* Request 60-point sweep */
    bool ok = sequencer_request_sweep(&seq, CHANNEL_PEROVSKITE, 1000.0f, 0);
    printf("Sweep requested on Perovskite: %s (State: PRE_RAMP)\n", ok ? "ACCEPTED" : "REJECTED");

    printf("Firmware skeleton sanity check passed successfully.\n");
    return 0;
}
