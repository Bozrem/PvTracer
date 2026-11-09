#include "dac8562.h"
#include <math.h>

dac8562_packet_t dac8562_serialize(uint8_t cmd, uint8_t addr, uint16_t data) {
    dac8562_packet_t packet;
    /*
     * 24-bit frame layout:
     * Byte 0: [23:22] = 00b, [21:19] = CMD (3 bits), [18:16] = ADDR (3 bits)
     * Byte 1: [15:8]  = DATA high byte
     * Byte 2: [7:0]   = DATA low byte
     */
    uint8_t header = (uint8_t)(((cmd & 0x07U) << 3) | (addr & 0x07U));
    packet.bytes[0] = header;
    packet.bytes[1] = (uint8_t)((data >> 8) & 0xFFU);
    packet.bytes[2] = (uint8_t)(data & 0xFFU);
    return packet;
}

uint16_t dac8562_mv_to_code(float voltage_mv, float vref_mv) {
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

float dac8562_code_to_mv(uint16_t code, float vref_mv) {
    return ((float)code / 65535.0f) * vref_mv;
}

dac8562_packet_t dac8562_set_voltage_mv(uint8_t addr, float voltage_mv, float vref_mv) {
    uint16_t code = dac8562_mv_to_code(voltage_mv, vref_mv);
    return dac8562_serialize(DAC8562_CMD_WRITE_UPDATE_N, addr, code);
}

dac8562_packet_t dac8562_configure_reference(bool enable_internal_ref) {
    /*
     * For internal reference configuration (Command 0b111):
     * Address: 0b000
     * Data: Bit 0 = 0 to enable, Bit 0 = 1 to disable
     */
    uint16_t data = enable_internal_ref ? DAC8562_REF_ENABLE : DAC8562_REF_DISABLE;
    return dac8562_serialize(DAC8562_CMD_INTERNAL_REF, 0x00U, data);
}

dac8562_packet_t dac8562_software_reset(void) {
    /* Command 0b101, Address 0b000, Data 0x0000 */
    return dac8562_serialize(DAC8562_CMD_RESET, 0x00U, 0x0000U);
}

dac8562_packet_t dac8562_power_control(uint8_t addr, uint16_t mode) {
    /* Command 0b100, Address = channel, Data = mode */
    return dac8562_serialize(DAC8562_CMD_POWER_DOWN, addr, mode);
}
