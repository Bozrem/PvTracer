#include "ads8866.h"

ads8866_raw_sample_t ads8866_deserialize(const uint8_t sdo_v_bytes[2], const uint8_t sdo_i_bytes[2]) {
    ads8866_raw_sample_t sample;
    sample.raw_code_v = (uint16_t)(((uint16_t)sdo_v_bytes[0] << 8) | (uint16_t)sdo_v_bytes[1]);
    sample.raw_code_i = (uint16_t)(((uint16_t)sdo_i_bytes[0] << 8) | (uint16_t)sdo_i_bytes[1]);
    return sample;
}

float ads8866_code_to_adc_mv(uint16_t raw_code, float vref_adc_mv) {
    return ((float)raw_code / 65535.0f) * vref_adc_mv;
}

pv_measurement_t ads8866_compute_measurement(pv_channel_t ch, uint16_t raw_v, uint16_t raw_i) {
    pv_measurement_t meas;
    meas.raw_voltage = raw_v;
    meas.raw_current = raw_i;
    meas.valid = true;

    float v_adc_mv = ads8866_code_to_adc_mv(raw_v, PV_VREF_ADC_MV);
    float i_adc_mv = ads8866_code_to_adc_mv(raw_i, PV_VREF_ADC_MV);

    /* VMEAS = VBIAS + Gain * Vcell  ==>  Vcell = (VMEAS - VBIAS) / Gain */
    /* IMEAS = VBIAS + 200 * Rshunt * Ishunt ==> Ishunt = (IMEAS - VBIAS) / (200 * Rshunt) */
    if (ch == CHANNEL_PEROVSKITE) {
        meas.voltage_mv = (v_adc_mv - PV_VBIAS_MV) / PV_GAIN_P;
        meas.current_ma = (i_adc_mv - PV_VBIAS_MV) / (PV_INA_GAIN * PV_RSHUNT_P_OHM);
    } else {
        meas.voltage_mv = (v_adc_mv - PV_VBIAS_MV) / PV_GAIN_T;
        meas.current_ma = (i_adc_mv - PV_VBIAS_MV) / (PV_INA_GAIN * PV_RSHUNT_T_OHM);
    }

    return meas;
}

void ads8866_serialize_mock(uint16_t code, uint8_t out_bytes[2]) {
    out_bytes[0] = (uint8_t)((code >> 8) & 0xFFU);
    out_bytes[1] = (uint8_t)(code & 0xFFU);
}
