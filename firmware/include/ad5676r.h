#ifndef AD5676R_H
#define AD5676R_H

#include "pvtracer_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/*
 * Analog Devices AD5676R Octal 16-bit SPI DAC Protocol:
 * Operates up to 50 MHz SPI clock rate.
 * 24-bit input shift register clocked on falling edge of SCLK while ~SYNC is low.
 *
 * 24-bit Frame Layout:
 * [23:20] = 4-bit Command bits (C3, C2, C1, C0)
 * [19:16] = 4-bit DAC Channel Address (A3, A2, A1, A0)
 * [15:0]  = 16-bit Data Word (D15..D0)
 *
 * Byte 0: [23:20] = CMD (4 bits), [19:16] = ADDR (4 bits)
 * Byte 1: [15:8]  = DATA high byte
 * Byte 2: [7:0]   = DATA low byte
 */

/* AD5676R Command Definitions (Table 9 in Rev E Datasheet) */
#define AD5676R_CMD_NOP                 0x00U /* 0b0000: No operation */
#define AD5676R_CMD_WRITE_INPUT         0x01U /* 0b0001: Write to input reg n (dependent on LDAC) */
#define AD5676R_CMD_UPDATE_DAC          0x02U /* 0b0010: Update DAC reg n with contents of input reg n */
#define AD5676R_CMD_WRITE_UPDATE_N      0x03U /* 0b0011: Write to and update DAC channel n */
#define AD5676R_CMD_POWER_DOWN          0x04U /* 0b0100: Power-down / power-up DAC */
#define AD5676R_CMD_LDAC_MASK           0x05U /* 0b0101: Hardware LDAC mask register */
#define AD5676R_CMD_SOFTWARE_RESET      0x06U /* 0b0110: Software reset (power-on reset) */
#define AD5676R_CMD_INTERNAL_REF        0x07U /* 0b0111: Internal reference setup register */
#define AD5676R_CMD_DCEN_SETUP          0x08U /* 0b1000: Daisy-chain enable register */
#define AD5676R_CMD_READBACK_SETUP      0x09U /* 0b1001: Readback register setup */

/* AD5676R Channel Addresses */
#define AD5676R_ADDR_DAC0               0x00U /* VOUT0 -> Perovskite VSET_P (Pin 2) */
#define AD5676R_ADDR_DAC1               0x01U /* VOUT1 -> Tandem VSET_T (Pin 1) */
#define AD5676R_ADDR_DAC2               0x02U /* VOUT2 (NC, Pin 20) */
#define AD5676R_ADDR_DAC3               0x03U /* VOUT3 (NC, Pin 19) */
#define AD5676R_ADDR_DAC4               0x04U /* VOUT4 (NC, Pin 12) */
#define AD5676R_ADDR_DAC5               0x05U /* VOUT5 (NC, Pin 11) */
#define AD5676R_ADDR_DAC6               0x06U /* VOUT6 (NC, Pin 10) */
#define AD5676R_ADDR_DAC7               0x07U /* VOUT7 (NC, Pin 9) */
#define AD5676R_ADDR_ALL                0x0FU /* All DAC channels */

/* Internal Reference Configuration (Command 0x07, Address 0x00) */
#define AD5676R_REF_ENABLE              0x0000U /* DB0 = 0: Enable internal 2.500 V reference */
#define AD5676R_REF_DISABLE             0x0001U /* DB0 = 1: Disable internal reference (power-on default) */

/* Power-Down Modes for Command 0x04 (Bits [1:0] per channel pair) */
#define AD5676R_PWR_NORMAL              0x0000U /* Normal operation */
#define AD5676R_PWR_1K_GND              0x0001U /* 1 kOhm to GND */
#define AD5676R_PWR_100K_GND            0x0002U /* 100 kOhm to GND */
#define AD5676R_PWR_HIGH_Z              0x0003U /* Three-state / High-Z */

typedef struct {
    uint8_t bytes[3]; /* 24-bit frame: bytes[0] = MSB, bytes[2] = LSB */
} ad5676r_packet_t;

/**
 * Serialize 4-bit command, 4-bit address, and 16-bit data into a 24-bit AD5676R SPI packet.
 */
ad5676r_packet_t ad5676r_serialize(uint8_t cmd, uint8_t addr, uint16_t data);

/**
 * Convert setpoint in mV to 16-bit DAC code given reference voltage.
 */
uint16_t ad5676r_mv_to_code(float voltage_mv, float vref_mv);

/**
 * Convert 16-bit DAC code to mV given reference voltage.
 */
float ad5676r_code_to_mv(uint16_t code, float vref_mv);

/**
 * Generate a write-and-update packet for a specific DAC channel with setpoint in mV.
 */
ad5676r_packet_t ad5676r_set_voltage_mv(uint8_t addr, float voltage_mv, float vref_mv);

/**
 * Generate internal reference enable/disable packet (Command 0x07).
 * Power-on default is disabled; MUST be enabled to power VREF_RAW, VREF_ADC, VBIAS, and VCOMP.
 */
ad5676r_packet_t ad5676r_configure_reference(bool enable_internal_ref);

/**
 * Generate software reset packet (Command 0x06).
 * Resets registers to midscale (0x8000) per hardware RSTSEL = VLOGIC pull-up.
 */
ad5676r_packet_t ad5676r_software_reset(void);

/**
 * Generate power-down / power-up packet (Command 0x04).
 */
ad5676r_packet_t ad5676r_power_control(uint16_t channels_mask, uint16_t mode);

#ifdef __cplusplus
}
#endif

#endif /* AD5676R_H */
