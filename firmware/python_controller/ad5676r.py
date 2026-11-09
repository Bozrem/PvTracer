"""Analog Devices AD5676R 16-bit Octal Voltage Output DAC Driver and Packet Serializer.

Handles 24-bit SPI master communication up to 50 MHz, setpoint code generation,
gain and reference control, and reset/power-down framing according to AD5676R datasheet.
"""
from __future__ import annotations

import enum
from typing import Tuple, Union


class AD5676RCommand(enum.IntEnum):
    """AD5676R 4-bit command definitions (Bits [23:20])."""
    NOP = 0x00               # 0b0000: No operation
    WRITE_INPUT = 0x01       # 0b0001: Write to input register n (dependent on LDAC)
    UPDATE_DAC = 0x02        # 0b0010: Update DAC register n with contents of input register n
    WRITE_UPDATE_N = 0x03    # 0b0011: Write to and update DAC channel n
    POWER_DOWN = 0x04        # 0b0100: Power-down / power-up DAC
    LDAC_MASK = 0x05         # 0b0101: Hardware LDAC mask register
    SOFTWARE_RESET = 0x06    # 0b0110: Software reset (power-on reset)
    INTERNAL_REF = 0x07      # 0b0111: Internal reference setup register
    DCEN_SETUP = 0x08        # 0b1000: Set up DCEN register (daisy-chain enable)
    READBACK_SETUP = 0x09    # 0b1001: Set up readback register


class AD5676RAddress(enum.IntEnum):
    """AD5676R 4-bit channel address definitions (Bits [19:16])."""
    DAC0 = 0x00     # 0b0000: Channel 0 (Perovskite VSET_P, Pin 2)
    DAC1 = 0x01     # 0b0001: Channel 1 (Tandem VSET_T, Pin 1)
    DAC2 = 0x02     # 0b0010: Channel 2 (NC, Pin 20)
    DAC3 = 0x03     # 0b0011: Channel 3 (NC, Pin 19)
    DAC4 = 0x04     # 0b0100: Channel 4 (NC, Pin 12)
    DAC5 = 0x05     # 0b0101: Channel 5 (NC, Pin 11)
    DAC6 = 0x06     # 0b0110: Channel 6 (NC, Pin 10)
    DAC7 = 0x07     # 0b0111: Channel 7 (NC, Pin 9)
    ALL_DACS = 0x0F # 0b1111: All DAC channels (broadcast)


class AD5676RPowerMode(enum.IntEnum):
    """AD5676R Power-down termination modes."""
    NORMAL = 0x0000
    OUTPUT_1K_GND = 0x0001
    OUTPUT_100K_GND = 0x0002
    OUTPUT_HIGH_Z = 0x0003


class AD5676RPacket:
    """Represents a 24-bit AD5676R SPI transaction frame."""

    def __init__(self, cmd: Union[AD5676RCommand, int], addr: Union[AD5676RAddress, int], data: int):
        self.cmd = int(cmd) & 0x0F
        self.addr = int(addr) & 0x0F
        self.data = int(data) & 0xFFFF

    def to_bytes(self) -> bytes:
        """Serialize into 3 bytes [MSB, MID, LSB].

        Byte 0: [23:20] = CMD, [19:16] = ADDR
        Byte 1: [15:8]  = DATA high
        Byte 2: [7:0]   = DATA low
        """
        header = ((self.cmd & 0x0F) << 4) | (self.addr & 0x0F)
        msb = (self.data >> 8) & 0xFF
        lsb = self.data & 0xFF
        return bytes([header, msb, lsb])

    def to_int24(self) -> int:
        """Serialize into a 24-bit integer."""
        b = self.to_bytes()
        return (b[0] << 16) | (b[1] << 8) | b[2]

    @classmethod
    def from_bytes(cls, raw: bytes) -> AD5676RPacket:
        """Construct AD5676RPacket from 3-byte sequence."""
        if len(raw) != 3:
            raise ValueError(f"Expected exactly 3 bytes for AD5676R frame, got {len(raw)}")
        cmd = (raw[0] >> 4) & 0x0F
        addr = raw[0] & 0x0F
        data = (raw[1] << 8) | raw[2]
        return cls(cmd, addr, data)

    @classmethod
    def from_int24(cls, val: int) -> AD5676RPacket:
        """Construct AD5676RPacket from a 24-bit integer."""
        b = bytes([(val >> 16) & 0xFF, (val >> 8) & 0xFF, val & 0xFF])
        return cls.from_bytes(b)

    def __repr__(self) -> str:
        cmd_name = AD5676RCommand(self.cmd).name if self.cmd in AD5676RCommand._value2member_map_ else f"0x{self.cmd:X}"
        addr_name = AD5676RAddress(self.addr).name if self.addr in AD5676RAddress._value2member_map_ else f"0x{self.addr:X}"
        return f"AD5676RPacket(cmd={cmd_name}, addr={addr_name}, data=0x{self.data:04X})"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, AD5676RPacket):
            return False
        return (self.cmd == other.cmd) and (self.addr == other.addr) and (self.data == other.data)


class AD5676RDriver:
    """High-level AD5676R SPI Driver for setpoint control and reference configuration."""

    def __init__(self, vref_mv: float = 2500.0, sclk_max_hz: int = 50_000_000):
        self.vref_mv = float(vref_mv)
        self.sclk_max_hz = sclk_max_hz
        self.internal_ref_enabled = False

    def voltage_to_code(self, voltage_mv: float) -> int:
        """Convert voltage in mV to 16-bit DAC register code."""
        if self.vref_mv <= 0.0 or voltage_mv <= 0.0:
            return 0x0000
        if voltage_mv >= self.vref_mv:
            return 0xFFFF
        code = round((voltage_mv / self.vref_mv) * 65535.0)
        return max(0x0000, min(0xFFFF, code))

    def code_to_voltage(self, code: int) -> float:
        """Convert 16-bit DAC register code to millivolts."""
        code = max(0x0000, min(0xFFFF, int(code)))
        return (code / 65535.0) * self.vref_mv

    def write_and_update(self, addr: Union[AD5676RAddress, int], voltage_mv: float) -> AD5676RPacket:
        """Generate write-and-update packet for specified channel."""
        code = self.voltage_to_code(voltage_mv)
        return AD5676RPacket(AD5676RCommand.WRITE_UPDATE_N, addr, code)

    def configure_internal_reference(self, enable: bool) -> AD5676RPacket:
        """Generate internal reference enable/disable packet.

        Note: On power-up/reset, AD5676R internal reference defaults to OFF (high-Z).
        Must write CMD 0x7, Addr 0x0, Data 0x0000 to enable the 2.500 V precision reference.
        """
        self.internal_ref_enabled = enable
        data = 0x0000 if enable else 0x0001
        return AD5676RPacket(AD5676RCommand.INTERNAL_REF, 0x00, data)

    def software_reset(self) -> AD5676RPacket:
        """Generate software reset packet.

        Resets DAC registers to midscale (0x8000 = 1.250 V) per RSTSEL pin tied to VLOGIC.
        Internal reference defaults back to disabled.
        """
        self.internal_ref_enabled = False
        return AD5676RPacket(AD5676RCommand.SOFTWARE_RESET, 0x00, 0x0000)

    def power_down_channels(self, channels_mask: int, mode: AD5676RPowerMode) -> AD5676RPacket:
        """Generate power-down command for masked channels."""
        data = 0
        for ch in range(8):
            if channels_mask & (1 << ch):
                data |= (int(mode) & 0x03) << (ch * 2)
        return AD5676RPacket(AD5676RCommand.POWER_DOWN, 0x00, data)
