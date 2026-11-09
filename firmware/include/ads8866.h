#ifndef ADS8866_H
#define ADS8866_H

#include "pvtracer_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/*
 * TI ADS8866 16-bit 100 kSPS SAR ADC:
 * Operates in 3-wire CS mode with DIN tied to 3V3.
 *
 * Operation:
 * 1. ADC_CONVST rising edge triggers simultaneous conversion on U6 (voltage) and U7 (current).
 * 2. Minimum conversion time: 710 ns, typical cycle period: 10 us (100 kSPS).
 * 3. ADC_CONVST falling edge brings DOUT out of high-Z presenting MSB (bit 15).
 * 4. 16 SCLK clocks shift out bits [15:0] on SDO_V and SDO_I in parallel.
 */

#define ADS8866_MAX_SAMPLE_RATE_HZ     100000U /* 100 kSPS maximum conversion rate */
#define ADS8866_CONV_TIME_TYP_NS        710U    /* Typical conversion time */
#define ADS8866_CONV_TIME_MAX_NS        8800U   /* Maximum conversion time */
#define ADS8866_RESOLUTION_BITS         16U

typedef struct {
    uint16_t raw_code_v; /* 16-bit code from U6 (Voltage ADC) */
    uint16_t raw_code_i; /* 16-bit code from U7 (Current ADC) */
} ads8866_raw_sample_t;

/**
 * Deserialize simultaneous 16-bit SPI DOUT words from dual ADS8866 ADCs.
 */
ads8866_raw_sample_t ads8866_deserialize(const uint8_t sdo_v_bytes[2], const uint8_t sdo_i_bytes[2]);

/**
 * Convert 16-bit raw ADC code to analog voltage in mV at ADC input pin.
 */
float ads8866_code_to_adc_mv(uint16_t raw_code, float vref_adc_mv);

/**
 * Compute calibrated cell terminal voltage (mV) and current (mA) from raw ADC codes.
 * Accounts for analog differential amplifier gain, shunt resistance, and VBIAS offset.
 */
pv_measurement_t ads8866_compute_measurement(pv_channel_t ch, uint16_t raw_v, uint16_t raw_i);

/**
 * Serialize 16-bit sample into big-endian byte array (utility for mock hardware/testing).
 */
void ads8866_serialize_mock(uint16_t code, uint8_t out_bytes[2]);

#ifdef __cplusplus
}
#endif

#endif /* ADS8866_H */
