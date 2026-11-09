"""Bench Bring-Up Controller and Automated Test Client.

Provides top-level orchestrator for laboratory bench testing, connecting
the acquisition sequencer, safety supervisor, and SPI hardware/mock interfaces.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Union

from .ad5676r import AD5676RAddress, AD5676RDriver
from .ads8866 import ADS8866Driver, VREF_ADC_MV
from .dac8562 import DAC8562Address, DAC8562Driver
from .gpio import GPIOController
from .mock_hardware import MockHardware
from .sequencer import AcquisitionSequencer, ChannelType, SequencerState
from .supervisor import FaultCode, SafetySupervisor


class BenchClient:
    """Bench top bring-up client for physical and mock hardware testing."""

    def __init__(
        self,
        hardware: Optional[MockHardware] = None,
        dac_driver: Optional[Union[AD5676RDriver, DAC8562Driver]] = None,
    ):
        self.hardware = hardware if hardware is not None else MockHardware()
        self.gpio = GPIOController()
        self.dac_driver = dac_driver if dac_driver is not None else DAC8562Driver()
        self.adc_driver = ADS8866Driver(VREF_ADC_MV)
        self.sequencer = AcquisitionSequencer(gpio=self.gpio)
        self.supervisor = SafetySupervisor()
        self.current_time_us = 0

    def initialize(self) -> None:
        """Run power-up startup and hardware reset sequence (STATE-01)."""
        self.gpio.safe_all_off()
        rst_pkt = self.dac_driver.software_reset()
        self.hardware.analyzer.log_dac_write(self.current_time_us, rst_pkt)
        ref_pkt = self.dac_driver.configure_internal_reference(True)
        self.hardware.analyzer.log_dac_write(self.current_time_us, ref_pkt)
        self.supervisor.feed_heartbeat(self.current_time_us / 1000.0)

    def start_hold(self, initial_p_mv: float = 800.0, initial_t_mv: float = 3500.0) -> None:
        """Start MPPT hold on both channels."""
        self.sequencer.start_hold(initial_p_mv, initial_t_mv)
        self.supervisor.feed_heartbeat(self.current_time_us / 1000.0)

    def step_time(self, duration_us: int, dt_us: int = 100) -> None:
        """Advance simulation/bench time, ticking sequencer and safety supervisor."""
        target_time_us = self.current_time_us + duration_us
        while self.current_time_us < target_time_us:
            self.current_time_us += dt_us
            cur_ms = self.current_time_us / 1000.0

            # Get physical mock or live readings
            v_p_cmd = self.sequencer.hold_target_p_mv
            v_t_cmd = self.sequencer.hold_target_t_mv
            if self.sequencer.state in (SequencerState.PRE_RAMP, SequencerState.SWEEP, SequencerState.POST_RAMP):
                if self.sequencer.active_channel == ChannelType.PEROVSKITE:
                    # Invert DAC setpoint back to cell voltage
                    v_p_cmd = (self.sequencer.vset_dac_p_mv - 250.0) / (698.0 / 499.0)
                else:
                    v_t_cmd = (self.sequencer.vset_dac_t_mv - 250.0) / (174.0 / 499.0)

            sdo_v_p, sdo_i_p, v_p_actual, i_p_actual = self.hardware.sample_channel(
                "perovskite", v_p_cmd, self.current_time_us
            )
            sdo_v_t, sdo_i_t, v_t_actual, i_t_actual = self.hardware.sample_channel(
                "tandem", v_t_cmd, self.current_time_us
            )

            # Step sequencer
            self.sequencer.step(
                self.current_time_us,
                v_p_actual,
                i_p_actual,
                v_t_actual,
                i_t_actual,
            )

            # Log DAC writes whenever setpoints change
            addr_p = AD5676RAddress.DAC0 if isinstance(self.dac_driver, AD5676RDriver) else DAC8562Address.DAC_A
            addr_t = AD5676RAddress.DAC1 if isinstance(self.dac_driver, AD5676RDriver) else DAC8562Address.DAC_B

            pkt_p = self.dac_driver.write_and_update(addr_p, self.sequencer.vset_dac_p_mv)
            self.hardware.analyzer.log_dac_write(self.current_time_us, pkt_p)

            pkt_t = self.dac_driver.write_and_update(addr_t, self.sequencer.vset_dac_t_mv)
            self.hardware.analyzer.log_dac_write(self.current_time_us, pkt_t)

            # Step supervisor checks
            self.supervisor.check(self.sequencer, cur_ms, i_p_actual, i_t_actual)

    def run_iv_sweep(self, channel: ChannelType, start_v_mv: float) -> List[Dict[str, float]]:
        """Execute complete 60-point IV curve sweep and return measured points."""
        ok = self.sequencer.request_sweep(channel, start_v_mv, self.current_time_us)
        if not ok:
            raise RuntimeError(f"Sweep request rejected in state {self.sequencer.state.name}")

        # Run until sweep and post-ramp complete (or timeout)
        start_us = self.current_time_us
        max_duration_us = 260_000  # 260 ms safety bound
        while self.sequencer.state in (SequencerState.PRE_RAMP, SequencerState.SWEEP, SequencerState.POST_RAMP):
            self.supervisor.feed_heartbeat(self.current_time_us / 1000.0)
            self.step_time(100, dt_us=100)
            if (self.current_time_us - start_us) > max_duration_us:
                break

        return list(self.sequencer.sweep_points)
