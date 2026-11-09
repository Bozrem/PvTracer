"""TI ADS8866 16-bit 100 kSPS SAR ADC Interface and Engineering Unit Converter.

Simultaneously deserializes dual 16-bit SAR conversions (U6 for Voltage, U7 for Current)
triggered by timer edge on ADC_CONVST in 3-wire CS mode. Converts raw codes to calibrated
terminal voltage (mV) and current (mA).
"""
from __future__ import annotations

import dataclasses
from typing import Tuple


# PvTracer Analog Network Constants
VREF_ADC_MV = 2560.0    # 2.560 V ADC reference (Gain 1.024 from 2.500 V)
VBIAS_MV = 250.0        # 0.250 V quiet measurement bias
INA_GAIN = 200.0        # INA190A4 Current sense amplifier gain (200 V/V)

# Resistor Ratios and Shunts
R1_OHM = 499000.0       # 499 kOhm
R2_P_OHM = 698000.0     # Perovskite feedback resistor (698 kOhm)
R2_T_OHM = 174000.0     # Tandem feedback resistor (174 kOhm)
GAIN_P = R2_P_OHM / R1_OHM  # ~1.3988
GAIN_T = R2_T_OHM / R1_OHM  # ~0.3487

RSHUNT_P_OHM = 3.01     # Perovskite Kelvin shunt resistor (3.01 Ohm)
RSHUNT_T_OHM = 0.511    # Tandem Kelvin shunt resistor (0.511 Ohm)


@dataclasses.dataclass(frozen=True)
class ADS8866Sample:
    """Decoded simultaneous conversion sample from dual ADS8866 ADCs."""
    raw_v: int
    raw_i: int
    adc_v_mv: float
    adc_i_mv: float
    cell_v_mv: float
    cell_i_ma: float
    channel: str

    @classmethod
    def from_raw_codes(
        cls,
        raw_v: int,
        raw_i: int,
        channel: str = "perovskite",
        vref_mv: float = VREF_ADC_MV,
    ) -> ADS8866Sample:
        """Construct sample from 16-bit raw ADC integer codes."""
        code_v = raw_v & 0xFFFF
        code_i = raw_i & 0xFFFF

        v_adc = (code_v / 65535.0) * vref_mv
        i_adc = (code_i / 65535.0) * vref_mv

        ch_lower = channel.lower()
        if ch_lower.startswith("perov"):
            cell_v = (v_adc - VBIAS_MV) / GAIN_P
            # Ishunt = (IMEAS - VBIAS) / (200 * Rshunt)
            cell_i = (i_adc - VBIAS_MV) / (INA_GAIN * RSHUNT_P_OHM)
            tag = "perovskite"
        else:
            cell_v = (v_adc - VBIAS_MV) / GAIN_T
            cell_i = (i_adc - VBIAS_MV) / (INA_GAIN * RSHUNT_T_OHM)
            tag = "tandem"

        return cls(
            raw_v=code_v,
            raw_i=code_i,
            adc_v_mv=v_adc,
            adc_i_mv=i_adc,
            cell_v_mv=cell_v,
            cell_i_ma=cell_i,
            channel=tag,
        )


class ADS8866Driver:
    """Master SPI interface for dual simultaneous ADS8866 ADCs."""

    def __init__(self, vref_mv: float = VREF_ADC_MV):
        self.vref_mv = float(vref_mv)

    def deserialize_dual(
        self,
        sdo_v_bytes: bytes,
        sdo_i_bytes: bytes,
        channel: str = "perovskite",
    ) -> ADS8866Sample:
        """Deserialize simultaneous 16-bit big-endian words from U6 (SDO_V) and U7 (SDO_I)."""
        if len(sdo_v_bytes) != 2:
            raise ValueError(f"sdo_v_bytes must be exactly 2 bytes, got {len(sdo_v_bytes)}")
        if len(sdo_i_bytes) != 2:
            raise ValueError(f"sdo_i_bytes must be exactly 2 bytes, got {len(sdo_i_bytes)}")

        raw_v = (sdo_v_bytes[0] << 8) | sdo_v_bytes[1]
        raw_i = (sdo_i_bytes[0] << 8) | sdo_i_bytes[1]

        return ADS8866Sample.from_raw_codes(raw_v, raw_i, channel=channel, vref_mv=self.vref_mv)

    def mock_encode(
        self,
        cell_v_mv: float,
        cell_i_ma: float,
        channel: str = "perovskite",
    ) -> Tuple[bytes, bytes]:
        """Convert known physical cell voltage and current into simulated raw SPI bytes (for test harness)."""
        ch_lower = channel.lower()
        if ch_lower.startswith("perov"):
            v_adc = VBIAS_MV + GAIN_P * cell_v_mv
            i_adc = VBIAS_MV + (INA_GAIN * RSHUNT_P_OHM * cell_i_ma)
        else:
            v_adc = VBIAS_MV + GAIN_T * cell_v_mv
            i_adc = VBIAS_MV + (INA_GAIN * RSHUNT_T_OHM * cell_i_ma)

        code_v = max(0, min(0xFFFF, round((v_adc / self.vref_mv) * 65535.0)))
        code_i = max(0, min(0xFFFF, round((i_adc / self.vref_mv) * 65535.0)))

        sdo_v = bytes([(code_v >> 8) & 0xFF, code_v & 0xFF])
        sdo_i = bytes([(code_i >> 8) & 0xFF, code_i & 0xFF])
        return sdo_v, sdo_i
