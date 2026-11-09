#include "ad5676r.h"
#include <math.h>

ad5676r_packet_t ad5676r_serialize(uint8_t cmd, uint8_t addr, uint16_t data) {
    ad5676r_packet_t packet;
    /*
     * 24-bit frame layout:
     * Byte 0: [23:20] = CMD (4 bits), [19:16] = ADDR (4 bits)
     * Byte 1: [15:8]  = DATA high byte
     * Byte 2: [7:0]   = DATA low byte
     */
    uint8_t header = (uint8_t)(((cmd & 0x0FU) << 4) | (addr & 0x0FU));
    packet.bytes[0] = header;
    packet.bytes[1] = (uint8_t)((data >> 8) & 0xFFU);
    packet.bytes[2] = (uint8_t)(data & 0xFFU);
    return packet;
}

uint16_t ad5676r_mv_to_code(float voltage_mv, float vref_mv) {
    if (vref_mv <= 0.0f) {
        return 0U;
    }
    if (voltage_mv <= 0.0f) {
        return 0U;
    }
    if (voltage_mv >= vref_mv) {
        return 0xFFFFU;
    }
    float scaled = (voltage_mv / vref_mv) * 65535.0f;
    int32_t code = (int32_t)lroundf(scaled);
    if (code < 0) {
        code = 0;
    } else if (code > 0xFFFF) {
        code = 0xFFFF;
    }
    return (uint16_t)code;
}

float ad5676r_code_to_mv(uint16_t code, float vref_mv) {
    return ((float)code / 65535.0f) * vref_mv;
}

ad5676r_packet_t ad5676r_set_voltage_mv(uint8_t addr, float voltage_mv, float vref_mv) {
    uint16_t code = ad5676r_mv_to_code(voltage_mv, vref_mv);
    return ad5676r_serialize(AD5676R_CMD_WRITE_UPDATE_N, addr, code);
}

ad5676r_packet_t ad5676r_configure_reference(bool enable_internal_ref) {
    /*
     * Internal reference setup register (Command 0b0111 = 0x7):
     * Address: 0b0000 = 0x0
     * Data: DB0 = 0 to enable, DB0 = 1 to disable internal reference
     */
    uint16_t data = enable_internal_ref ? AD5676R_REF_ENABLE : AD5676R_REF_DISABLE;
    return ad5676r_serialize(AD5676R_CMD_INTERNAL_REF, 0x00U, data);
}

ad5676r_packet_t ad5676r_software_reset(void) {
    /* Command 0b0110 = 0x6, Address 0b0000 = 0x0, Data 0x0000 */
    return ad5676r_serialize(AD5676R_CMD_SOFTWARE_RESET, 0x00U, 0x0000U);
}

ad5676r_packet_t ad5676r_power_control(uint16_t channels_mask, uint16_t mode) {
    /*
     * Power-down register (Command 0b0100 = 0x4):
     * Address: 0b0000 = 0x0
     * Data word controls 2-bit power-down modes across channels.
     */
    uint16_t data = 0U;
    for (uint8_t ch = 0; ch < 8; ++ch) {
        if (channels_mask & (1U << ch)) {
            data |= (uint16_t)((mode & 0x03U) << (ch * 2));
        }
    }
    return ad5676r_serialize(AD5676R_CMD_POWER_DOWN, 0x00U, data);
}
