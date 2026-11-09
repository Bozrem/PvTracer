"""Mock Hardware and Virtual SPI Bus Analyzer for Bench Firmware Bring-Up.

Simulates:
- Analog Devices AD5676R octal 16-bit SPI DAC (board hardware U2).
- TI DAC8562 dual 16-bit SPI DAC (alternate dual-channel stuffing).
- TI ADS8866 16-bit SAR ADCs triggered on ADC_CONVST edge with DOUT generation.
- TMUX1108 8:1 analog multiplexer and TS5A3159 SPDT return switches.
- Connected synthetic cell emulators for Perovskite and Tandem channels.
"""
from __future__ import annotations

import dataclasses
from typing import Dict, List, Optional, Tuple, Union

from .ad5676r import AD5676RCommand, AD5676RPacket
from .ads8866 import ADS8866Driver, GAIN_P, GAIN_T, INA_GAIN, RSHUNT_P_OHM, RSHUNT_T_OHM, VBIAS_MV, VREF_ADC_MV
from .dac8562 import DAC8562Command, DAC8562Packet


@dataclasses.dataclass
class SPITransaction:
    """Record of an SPI bus transaction captured by the virtual analyzer."""
    timestamp_us: int
    packet_type: str  # "AD5676R", "DAC8562", or "ADS8866"
    raw_bytes: bytes
    decoded_info: str


class MockSPIBusAnalyzer:
    """Virtual logic analyzer capturing and verifying SPI transactions."""

    def __init__(self):
        self.transactions: List[SPITransaction] = []

    def log_dac_write(self, timestamp_us: int, packet: Union[AD5676RPacket, DAC8562Packet]) -> None:
        """Capture DAC SPI write (supports both AD5676R and DAC8562)."""
        if isinstance(packet, AD5676RPacket):
            self.log_ad5676r_write(timestamp_us, packet)
        else:
            cmd_name = DAC8562Command(packet.cmd).name if packet.cmd in DAC8562Command._value2member_map_ else f"0x{packet.cmd:X}"
            info = f"CMD={cmd_name} ADDR=0x{packet.addr:X} DATA=0x{packet.data:04X}"
            self.transactions.append(
                SPITransaction(timestamp_us=timestamp_us, packet_type="DAC8562", raw_bytes=packet.to_bytes(), decoded_info=info)
            )

    def log_ad5676r_write(self, timestamp_us: int, packet: AD5676RPacket) -> None:
        """Capture AD5676R octal SPI write."""
        cmd_name = AD5676RCommand(packet.cmd).name if packet.cmd in AD5676RCommand._value2member_map_ else f"0x{packet.cmd:X}"
        info = f"CMD={cmd_name} ADDR=0x{packet.addr:X} DATA=0x{packet.data:04X}"
        self.transactions.append(
            SPITransaction(timestamp_us=timestamp_us, packet_type="AD5676R", raw_bytes=packet.to_bytes(), decoded_info=info)
        )

    def log_adc_read(self, timestamp_us: int, sdo_v: bytes, sdo_i: bytes) -> None:
        """Capture dual ADS8866 SPI read."""
        raw_v = (sdo_v[0] << 8) | sdo_v[1]
        raw_i = (sdo_i[0] << 8) | sdo_i[1]
        info = f"SDO_V=0x{raw_v:04X} SDO_I=0x{raw_i:04X}"
        self.transactions.append(
            SPITransaction(
                timestamp_us=timestamp_us,
                packet_type="ADS8866",
                raw_bytes=sdo_v + sdo_i,
                decoded_info=info,
            )
        )

    def get_dac_packets(self) -> List[DAC8562Packet]:
        """Return all logged DAC8562 packets."""
        return [
            DAC8562Packet.from_bytes(tx.raw_bytes)
            for tx in self.transactions
            if tx.packet_type == "DAC8562"
        ]

    def get_ad5676r_packets(self) -> List[AD5676RPacket]:
        """Return all logged AD5676R packets."""
        return [
            AD5676RPacket.from_bytes(tx.raw_bytes)
            for tx in self.transactions
            if tx.packet_type == "AD5676R"
        ]


class MockCellEmulator:
    """Synthetic PV Cell Emulator producing realistic (V, I) responses."""

    def __init__(self, voc_mv: float, isc_ma: float, cell_type: str):
        self.voc_mv = float(voc_mv)
        self.isc_ma = float(isc_ma)
        self.cell_type = cell_type

    def get_current_at_voltage(self, v_cell_mv: float) -> float:
        """Simple diode-like IV curve response: I = Isc * (1 - (V / Voc)^m)."""
        if v_cell_mv <= 0.0:
            return self.isc_ma
        if v_cell_mv >= self.voc_mv:
            return 0.0
        v_norm = v_cell_mv / self.voc_mv
        # Approximate characteristic curvature with exponent 6..8
        i = self.isc_ma * (1.0 - (v_norm ** 7.0))
        return max(0.0, i)


class MockHardware:
    """Mock hardware environment for physical bench firmware execution."""

    def __init__(self):
        self.analyzer = MockSPIBusAnalyzer()
        self.adc_driver = ADS8866Driver(VREF_ADC_MV)

        # Emulated cells
        self.cell_p = MockCellEmulator(voc_mv=1100.0, isc_ma=3.0, cell_type="perovskite")
        self.cell_t = MockCellEmulator(voc_mv=4800.0, isc_ma=17.0, cell_type="tandem")

        # Active physical terminal voltages (mV)
        self.v_term_p_mv = 800.0
        self.v_term_t_mv = 3500.0

        # Internal reference status
        self.vref_raw_enabled = False

        # Fault injection overrides
        self.override_current_p_ma: Optional[float] = None
        self.override_current_t_ma: Optional[float] = None

    def sample_channel(self, channel_type: str, v_cmd_mv: float, timestamp_us: int) -> Tuple[bytes, bytes, float, float]:
        """Simulate physical channel measurement and return raw SPI DOUT bytes."""
        ch_lower = channel_type.lower()
        if ch_lower.startswith("perov"):
            self.v_term_p_mv = v_cmd_mv
            if self.override_current_p_ma is not None:
                i_actual = self.override_current_p_ma
            else:
                i_actual = self.cell_p.get_current_at_voltage(v_cmd_mv)
            sdo_v, sdo_i = self.adc_driver.mock_encode(self.v_term_p_mv, i_actual, "perovskite")
            v_actual = self.v_term_p_mv
        else:
            self.v_term_t_mv = v_cmd_mv
            if self.override_current_t_ma is not None:
                i_actual = self.override_current_t_ma
            else:
                i_actual = self.cell_t.get_current_at_voltage(v_cmd_mv)
            sdo_v, sdo_i = self.adc_driver.mock_encode(self.v_term_t_mv, i_actual, "tandem")
            v_actual = self.v_term_t_mv

        self.analyzer.log_adc_read(timestamp_us, sdo_v, sdo_i)
        return sdo_v, sdo_i, v_actual, i_actual
