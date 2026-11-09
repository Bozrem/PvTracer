#ifndef DAC8562_H
#define DAC8562_H

#include "pvtracer_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/*
 * TI DAC8562 16-bit Dual DAC SPI Protocol:
 * Operates up to 20 MHz (max 50 MHz).
 * 24-bit input frame clocked on falling edge of SCLK while ~SYNC is low.
 *
 * Frame format:
 * [23:22] = 00b (Reserved / Don't care)
 * [21:19] = Command bits (C2, C1, C0)
 * [18:16] = Address bits (A2, A1, A0)
 * [15:0]  = 16-bit Data Word (D15..D0)
 */

#define DAC8562_CMD_WRITE_INPUT         0x00U /* 0b000: Write to input reg n */
#define DAC8562_CMD_UPDATE_DAC          0x01U /* 0b001: Update DAC reg n (Software LDAC) */
#define DAC8562_CMD_WRITE_UPDATE_ALL    0x02U /* 0b010: Write input reg n, update all */
#define DAC8562_CMD_WRITE_UPDATE_N      0x03U /* 0b011: Write input reg n, update DAC n */
#define DAC8562_CMD_POWER_DOWN          0x04U /* 0b100: Power-down/up control */
#define DAC8562_CMD_RESET               0x05U /* 0b101: Software reset */
#define DAC8562_CMD_LDAC_SETUP          0x06U /* 0b110: Configure LDAC register */
#define DAC8562_CMD_INTERNAL_REF        0x07U /* 0b111: Reference and gain control */

#define DAC8562_ADDR_DAC_A              0x00U /* 0b000: Channel A (Perovskite VSET_P) */
#define DAC8562_ADDR_DAC_B              0x01U /* 0b001: Channel B (Tandem VSET_T) */
#define DAC8562_ADDR_BROADCAST          0x07U /* 0b111: Both DAC-A and DAC-B */

/* Power-down modes for CMD_POWER_DOWN (Bits [9:0] of data word) */
#define DAC8562_PWR_NORMAL              0x0000U
#define DAC8562_PWR_1K_GND              0x0001U
#define DAC8562_PWR_100K_GND            0x0002U
#define DAC8562_PWR_HIGH_Z              0x0003U

/* Gain and Reference configuration */
#define DAC8562_REF_ENABLE              0x0000U /* Bit 0 = 0: Enable internal reference */
#define DAC8562_REF_DISABLE             0x0001U /* Bit 0 = 1: Disable internal reference */

typedef struct {
    uint8_t bytes[3]; /* 24-bit frame: bytes[0] = MSB, bytes[2] = LSB */
} dac8562_packet_t;

/**
 * Serialize command, address, and 16-bit data into a 24-bit DAC8562 SPI packet.
 */
dac8562_packet_t dac8562_serialize(uint8_t cmd, uint8_t addr, uint16_t data);

/**
 * Convert setpoint in mV to 16-bit code given reference voltage.
 */
uint16_t dac8562_mv_to_code(float voltage_mv, float vref_mv);

/**
 * Convert 16-bit code to mV given reference voltage.
 */
float dac8562_code_to_mv(uint16_t code, float vref_mv);

/**
 * Generate a write-and-update packet for a specific DAC channel with setpoint in mV.
 */
dac8562_packet_t dac8562_set_voltage_mv(uint8_t addr, float voltage_mv, float vref_mv);

/**
 * Generate internal reference enable/disable packet.
 */
dac8562_packet_t dac8562_configure_reference(bool enable_internal_ref);

/**
 * Generate software reset packet.
 */
dac8562_packet_t dac8562_software_reset(void);

/**
 * Generate power-down / normal operation packet.
 */
dac8562_packet_t dac8562_power_control(uint8_t addr, uint16_t mode);

#ifdef __cplusplus
}
#endif

#endif /* DAC8562_H */
