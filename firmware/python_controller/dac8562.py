"""TI DAC8562 16-bit Dual Voltage Output DAC Driver and Packet Serializer.

Handles 24-bit SPI master communication up to 20 MHz, setpoint code generation,
gain and reference control, and reset/power-down framing according to TI DAC8562 datasheet.
"""
from __future__ import annotations

import enum
from typing import Tuple, Union


class DAC8562Command(enum.IntEnum):
    """DAC8562 3-bit command definitions (Bits [21:19])."""
    WRITE_INPUT = 0x00       # 0b000: Write to input register n
    UPDATE_DAC = 0x01        # 0b001: Update DAC register n (software LDAC)
    WRITE_UPDATE_ALL = 0x02  # 0b010: Write input register n, update all DAC registers
    WRITE_UPDATE_N = 0x03    # 0b011: Write input register n, update DAC register n
    POWER_DOWN = 0x04        # 0b100: Power down / power up DAC
    RESET = 0x05             # 0b101: Software reset
    LDAC_SETUP = 0x06        # 0b110: Configure LDAC register
    INTERNAL_REF = 0x07      # 0b111: Internal reference and gain control


class DAC8562Address(enum.IntEnum):
    """DAC8562 3-bit address definitions (Bits [18:16])."""
    DAC_A = 0x00      # 0b000: DAC-A (Perovskite setpoint VSET_P)
    DAC_B = 0x01      # 0b001: DAC-B (Tandem setpoint VSET_T)
    BROADCAST = 0x07  # 0b111: Broadcast to both DAC-A and DAC-B


class DAC8562PowerMode(enum.IntEnum):
    """DAC8562 Power-down termination modes."""
    NORMAL = 0x0000
    OUTPUT_1K_GND = 0x0001
    OUTPUT_100K_GND = 0x0002
    OUTPUT_HIGH_Z = 0x0003


class DAC8562Packet:
    """Represents a 24-bit DAC8562 SPI transaction frame."""

    def __init__(self, cmd: Union[DAC8562Command, int], addr: Union[DAC8562Address, int], data: int):
        self.cmd = int(cmd) & 0x07
        self.addr = int(addr) & 0x07
        self.data = int(data) & 0xFFFF

    def to_bytes(self) -> bytes:
        """Serialize into 3 bytes [MSB, MID, LSB]."""
        header = ((self.cmd & 0x07) << 3) | (self.addr & 0x07)
        msb = (self.data >> 8) & 0xFF
        lsb = self.data & 0xFF
        return bytes([header, msb, lsb])

    def to_int24(self) -> int:
        """Serialize into a 24-bit integer."""
        b = self.to_bytes()
        return (b[0] << 16) | (b[1] << 8) | b[2]

    @classmethod
    def from_bytes(cls, raw: bytes) -> DAC8562Packet:
        """Deserialize from 3 bytes."""
        if len(raw) != 3:
            raise ValueError(f"DAC8562 packet requires exactly 3 bytes, got {len(raw)}")
        header = raw[0]
        cmd = (header >> 3) & 0x07
        addr = header & 0x07
        data = (raw[1] << 8) | raw[2]
        return cls(cmd, addr, data)

    @classmethod
    def from_int24(cls, val: int) -> DAC8562Packet:
        """Deserialize from a 24-bit integer."""
        raw = bytes([(val >> 16) & 0xFF, (val >> 8) & 0xFF, val & 0xFF])
        return cls.from_bytes(raw)

    def __repr__(self) -> str:
        return (
            f"DAC8562Packet(cmd={DAC8562Command(self.cmd).name}, "
            f"addr={DAC8562Address(self.addr).name if self.addr in (0, 1, 7) else self.addr}, "
            f"data=0x{self.data:04X})"
        )

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, DAC8562Packet):
            return False
        return (self.cmd == other.cmd) and (self.addr == other.addr) and (self.data == other.data)


class DAC8562Driver:
    """Master SPI interface driver for dual DAC8562."""

    def __init__(self, vref_mv: float = 2500.0, sclk_max_hz: int = 20_000_000):
        self.vref_mv = float(vref_mv)
        self.sclk_max_hz = int(sclk_max_hz)
        self.internal_ref_enabled = True

    def voltage_to_code(self, voltage_mv: float) -> int:
        """Convert target voltage in mV to 16-bit DAC register code [0..65535]."""
        if voltage_mv <= 0.0:
            return 0
        if voltage_mv >= self.vref_mv:
            return 0xFFFF
        code = round((voltage_mv / self.vref_mv) * 65535.0)
        return max(0, min(0xFFFF, code))

    def code_to_voltage(self, code: int) -> float:
        """Convert 16-bit code to setpoint voltage in mV."""
        return (float(code & 0xFFFF) / 65535.0) * self.vref_mv

    def write_and_update(self, addr: Union[DAC8562Address, int], voltage_mv: float) -> DAC8562Packet:
        """Generate write-and-update packet for channel with voltage in mV."""
        code = self.voltage_to_code(voltage_mv)
        return DAC8562Packet(DAC8562Command.WRITE_UPDATE_N, addr, code)

    def configure_internal_reference(self, enable: bool) -> DAC8562Packet:
        """Generate reference configuration packet (0b111 command, bit 0 = 0 to enable)."""
        self.internal_ref_enabled = enable
        data = 0x0000 if enable else 0x0001
        return DAC8562Packet(DAC8562Command.INTERNAL_REF, 0x00, data)

    def software_reset(self) -> DAC8562Packet:
        """Generate software reset packet."""
        return DAC8562Packet(DAC8562Command.RESET, 0x00, 0x0000)

    def set_power_mode(self, addr: Union[DAC8562Address, int], mode: DAC8562PowerMode) -> DAC8562Packet:
        """Generate power-down/up control packet."""
        return DAC8562Packet(DAC8562Command.POWER_DOWN, addr, int(mode))
