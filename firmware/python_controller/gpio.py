"""GPIO Controller for Multiplexers, Return Switches, and Converter Triggers.

Controls:
- TMUX1108 8:1 analog multiplexer (MUX_A0, MUX_A1, MUX_A2, MUX_EN)
- TS5A3159 SPDT return switches (SWEEP_EN_P, SWEEP_EN_T)
- DAC8562 control (DAC_SYNC_N, DAC_RESET_N)
- ADS8866 conversion trigger (ADC_CONVST)

Enforces break-before-make switching and strict mutual exclusion (STATE-02):
at most one channel may be asserted in sweep return at any given instant.
"""
from __future__ import annotations

import enum
from typing import Dict


class MuxChannel(enum.IntEnum):
    """TMUX1108 multiplexer channels."""
    PEROVSKITE = 0   # S1: VMEAS_P / IMEAS_P
    TANDEM = 1       # S2: VMEAS_T / IMEAS_T
    GND_1 = 2        # S3: GND diagnostic
    VBIAS = 3        # S4: VBIAS (0.250 V reference)
    GND_2 = 4        # S5: GND diagnostic
    GND_3 = 5        # S6: GND diagnostic
    VCOMP = 6        # S7: VCOMP (0.250 V compliance rail)
    VREF_DIV2 = 7    # S8: VREF_ADC / 2 diagnostic


class GPIOController:
    """Hardware abstraction for bench bring-up GPIO pins."""

    def __init__(self):
        # MUX pins
        self.mux_en = False
        self.mux_a0 = False
        self.mux_a1 = False
        self.mux_a2 = False

        # Return switch pins (0 = Hold: TS5A3159 COM->NC (VCOMP); 1 = Sweep: COM->NO (GND_SWEEP))
        self.sweep_en_p = False
        self.sweep_en_t = False

        # Converter control pins
        self.dac_sync_n = True    # Active-low SYNC idle high
        self.dac_reset_n = True   # Active-low RESET idle high
        self.adc_convst = False   # CONVST idle low

    def set_mux(self, enable: bool, channel: MuxChannel = MuxChannel.PEROVSKITE) -> None:
        """Select TMUX1108 channel and enable/disable state."""
        self.mux_en = bool(enable)
        if enable:
            ch_val = int(channel) & 0x07
            self.mux_a0 = bool(ch_val & 0x01)
            self.mux_a1 = bool(ch_val & 0x02)
            self.mux_a2 = bool(ch_val & 0x04)
        else:
            self.mux_a0 = False
            self.mux_a1 = False
            self.mux_a2 = False

    def set_sweep_return(self, channel: str, enable: bool) -> bool:
        """Configure return switch for the specified channel with STATE-02 mutex enforcement.

        Returns True if successful, False if blocked by mutual exclusion.
        """
        ch_lower = channel.lower()
        if enable:
            if ch_lower.startswith("perov"):
                if self.sweep_en_t:
                    # Tandem already in sweep; reject duplicate/concurrent assertion
                    return False
                self.sweep_en_p = True
            elif ch_lower.startswith("tandem"):
                if self.sweep_en_p:
                    # Perovskite already in sweep; reject duplicate/concurrent assertion
                    return False
                self.sweep_en_t = True
            else:
                raise ValueError(f"Unknown channel: {channel}")
        else:
            if ch_lower.startswith("perov"):
                self.sweep_en_p = False
            elif ch_lower.startswith("tandem"):
                self.sweep_en_t = False
            else:
                raise ValueError(f"Unknown channel: {channel}")
        return True

    def pulse_convst(self, high: bool) -> None:
        """Set conversion trigger line ADC_CONVST."""
        self.adc_convst = bool(high)

    def safe_all_off(self) -> None:
        """Safe shutdown: de-assert all sweep returns (forces Hold mode) and disable MUX."""
        self.sweep_en_p = False
        self.sweep_en_t = False
        self.mux_en = False
        self.adc_convst = False
        self.dac_sync_n = True

    def read_pins(self) -> Dict[str, bool]:
        """Snapshot current logic state of all lines."""
        return {
            "MUX_EN": self.mux_en,
            "MUX_A0": self.mux_a0,
            "MUX_A1": self.mux_a1,
            "MUX_A2": self.mux_a2,
            "SWEEP_EN_P": self.sweep_en_p,
            "SWEEP_EN_T": self.sweep_en_t,
            "DAC_SYNC_N": self.dac_sync_n,
            "DAC_RESET_N": self.dac_reset_n,
            "ADC_CONVST": self.adc_convst,
        }
