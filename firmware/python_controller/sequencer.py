"""Acquisition Sequencer State Machine for Bench Hardware Bring-Up.

Coordinates:
- IDLE: Safe standby with sweep disabled and safe setpoints.
- HOLD: MPPT active hold loop (Proposal P3: 5 mV Perovskite, 20 mV Tandem;
  1.0 s baseline, 100 ms fast mode triggered on >5% delta I).
- PRE_RAMP: ACQ-05 soft setpoint ramping (500 us ramp to cutoff, 500 us dwell,
  zero-current switch actuation, 1000 us gentle restore).
- SWEEP: 60-point IV curve descent (ACQ-01 / ACQ-02 sampling schedule with 4
  conversions at 1.2, 1.3, 1.4, 1.5 ms per point; <=100 ms total sweep).
- POST_RAMP: ACQ-05 return-switch soft-ramp (500 us ramp, 500 us dwell,
  zero-current switch release, 1000 us restore to prior hold).
- FAULT: Emergency shutdown latching safe states on watchdog trip.
"""
from __future__ import annotations

import enum
from typing import Dict, List, Optional, Tuple

from .ads8866 import GAIN_P, GAIN_T, VBIAS_MV, VREF_ADC_MV
from .gpio import GPIOController, MuxChannel


class SequencerState(enum.Enum):
    """Acquisition state machine states."""
    IDLE = "IDLE"
    HOLD = "HOLD"
    PRE_RAMP = "PRE_RAMP"
    SWEEP = "SWEEP"
    POST_RAMP = "POST_RAMP"
    FAULT = "FAULT"


class ChannelType(enum.Enum):
    """Channel selection."""
    PEROVSKITE = "perovskite"
    TANDEM = "tandem"


class MPPTTracker:
    """Proposal P3 MPPT active hold tracker."""

    def __init__(self, channel: ChannelType, initial_target_mv: float):
        self.channel = channel
        self.target_v_mv = float(initial_target_mv)
        self.step_mv = 5.0 if channel == ChannelType.PEROVSKITE else 20.0
        self.interval_ms = 1000.0  # 1.0 s baseline
        self.fast_mode = False
        self.fast_mode_dwell = 0
        self.last_update_ms = 0.0
        self.last_current_ma = 0.0
        self.last_power_mw = 0.0
        self.last_direction = 1  # +1 or -1

    def update(self, current_time_ms: float, meas_v_mv: float, meas_i_ma: float) -> float:
        """Step MPPT controller and return updated voltage target in mV."""
        if self.last_update_ms == 0.0:
            self.last_update_ms = current_time_ms
            self.last_current_ma = meas_i_ma
            self.last_power_mw = (meas_v_mv * meas_i_ma) / 1000.0
            return self.target_v_mv

        dt_ms = current_time_ms - self.last_update_ms
        if dt_ms < self.interval_ms:
            return self.target_v_mv

        self.last_update_ms = current_time_ms

        # Irradiance change detection (5% relative threshold)
        if self.last_current_ma > 0.05:
            delta_i_rel = abs(meas_i_ma - self.last_current_ma) / self.last_current_ma
            if delta_i_rel >= 0.05:
                self.fast_mode = True
                self.interval_ms = 100.0  # Fast mode 100 ms
                self.fast_mode_dwell = 0
            elif self.fast_mode:
                self.fast_mode_dwell += 1
                if self.fast_mode_dwell >= 5:
                    self.fast_mode = False
                    self.interval_ms = 1000.0  # Revert to 1.0 s baseline
                    self.fast_mode_dwell = 0

        # Perturb and Observe
        power_mw = (meas_v_mv * meas_i_ma) / 1000.0
        delta_p = power_mw - self.last_power_mw

        if delta_p > 0.001:
            self.target_v_mv += self.last_direction * self.step_mv
        elif delta_p < -0.001:
            self.last_direction = -self.last_direction
            self.target_v_mv += self.last_direction * self.step_mv

        # Clamp targets to realistic operating window
        if self.channel == ChannelType.PEROVSKITE:
            self.target_v_mv = max(50.0, min(1200.0, self.target_v_mv))
        else:
            self.target_v_mv = max(200.0, min(5200.0, self.target_v_mv))

        self.last_current_ma = meas_i_ma
        self.last_power_mw = power_mw
        return self.target_v_mv


class AcquisitionSequencer:
    """Master acquisition sequencer state machine."""

    def __init__(self, gpio: Optional[GPIOController] = None):
        self.gpio = gpio if gpio is not None else GPIOController()
        self.state = SequencerState.IDLE
        self.fault_code: Optional[str] = None

        # Hold targets (terminal mV)
        self.hold_target_p_mv = 800.0
        self.hold_target_t_mv = 3500.0

        # Cutoff targets for ACQ-05 soft ramping
        self.cutoff_p_mv = 1200.0
        self.cutoff_t_mv = 5160.0

        # Active MPPT Trackers
        self.mppt_p = MPPTTracker(ChannelType.PEROVSKITE, self.hold_target_p_mv)
        self.mppt_t = MPPTTracker(ChannelType.TANDEM, self.hold_target_t_mv)

        # DAC outputs (mV at DAC pin)
        self.vset_dac_p_mv = self.cell_to_dac_v(ChannelType.PEROVSKITE, self.hold_target_p_mv)
        self.vset_dac_t_mv = self.cell_to_dac_v(ChannelType.TANDEM, self.hold_target_t_mv)

        # Sweep state
        self.active_channel: Optional[ChannelType] = None
        self.sweep_start_v_mv = 0.0
        self.sweep_point_index = 0
        self.sweep_points: List[Dict[str, float]] = []
        self.sweep_start_time_us = 0
        self.point_start_time_us = 0
        self.point_stage = 0
        self.sub_samples_v: List[float] = []
        self.sub_samples_i: List[float] = []

        # Soft ramp timing
        self.ramp_start_time_us = 0
        self.ramp_initial_v_mv = 0.0
        self.ramp_target_v_mv = 0.0
        self.switch_toggled_in_dwell = False
        self.switch_toggle_time_us = 0
        self.current_at_switch_toggle_ma = 0.0

        # Event log for testing and verification
        self.transition_log: List[Tuple[int, SequencerState]] = [(0, SequencerState.IDLE)]

    @staticmethod
    def cell_to_dac_v(channel: ChannelType, cell_v_mv: float) -> float:
        """Convert requested cell terminal voltage into DAC command voltage (VSET = VBIAS + Gain * Vcell)."""
        gain = GAIN_P if channel == ChannelType.PEROVSKITE else GAIN_T
        return VBIAS_MV + gain * cell_v_mv

    def start_hold(self, initial_p_mv: float = 800.0, initial_t_mv: float = 3500.0) -> None:
        """Transition from IDLE to continuous MPPT HOLD mode."""
        if self.state == SequencerState.FAULT:
            return
        self.hold_target_p_mv = initial_p_mv
        self.hold_target_t_mv = initial_t_mv
        self.mppt_p = MPPTTracker(ChannelType.PEROVSKITE, initial_p_mv)
        self.mppt_t = MPPTTracker(ChannelType.TANDEM, initial_t_mv)

        self.gpio.set_sweep_return("perovskite", False)
        self.gpio.set_sweep_return("tandem", False)
        self.gpio.set_mux(True, MuxChannel.PEROVSKITE)

        self.vset_dac_p_mv = self.cell_to_dac_v(ChannelType.PEROVSKITE, self.hold_target_p_mv)
        self.vset_dac_t_mv = self.cell_to_dac_v(ChannelType.TANDEM, self.hold_target_t_mv)

        self.state = SequencerState.HOLD
        self.transition_log.append((0, SequencerState.HOLD))

    def request_sweep(self, channel: ChannelType, start_v_mv: float, current_time_us: int) -> bool:
        """Initiate 60-point IV curve sweep with ACQ-05 pre-switch soft ramping.

        Transitions HOLD -> PRE_RAMP. Rejects duplicate or invalid requests.
        """
        if self.state != SequencerState.HOLD:
            return False

        self.active_channel = channel
        self.sweep_start_v_mv = start_v_mv
        self.sweep_point_index = 0
        self.sweep_points = []
        self.sweep_start_time_us = current_time_us

        # Setup ACQ-05 Pre-Switch Soft Ramp
        self.ramp_start_time_us = current_time_us
        self.ramp_initial_v_mv = self.hold_target_p_mv if channel == ChannelType.PEROVSKITE else self.hold_target_t_mv
        self.ramp_target_v_mv = self.cutoff_p_mv if channel == ChannelType.PEROVSKITE else self.cutoff_t_mv
        self.switch_toggled_in_dwell = False
        self.switch_toggle_time_us = 0
        self.current_at_switch_toggle_ma = 0.0

        self.state = SequencerState.PRE_RAMP
        self.transition_log.append((current_time_us, SequencerState.PRE_RAMP))
        return True

    def step(
        self,
        current_time_us: int,
        meas_v_p_mv: float,
        meas_i_p_ma: float,
        meas_v_t_mv: float,
        meas_i_t_ma: float,
    ) -> None:
        """Execute state machine step."""
        if self.state == SequencerState.FAULT:
            self.gpio.safe_all_off()
            return

        current_time_ms = current_time_us / 1000.0

        if self.state == SequencerState.HOLD:
            self.hold_target_p_mv = self.mppt_p.update(current_time_ms, meas_v_p_mv, meas_i_p_ma)
            self.hold_target_t_mv = self.mppt_t.update(current_time_ms, meas_v_t_mv, meas_i_t_ma)
            self.vset_dac_p_mv = self.cell_to_dac_v(ChannelType.PEROVSKITE, self.hold_target_p_mv)
            self.vset_dac_t_mv = self.cell_to_dac_v(ChannelType.TANDEM, self.hold_target_t_mv)

        elif self.state == SequencerState.PRE_RAMP:
            # ACQ-05 Soft-Ramp Protocol:
            # Phase 1 (0 to 500 us): Ramp setpoint to Cutoff
            # Phase 2 (500 to 1000 us): Dwell at Cutoff (current drops to 0.0 mA)
            # Switch toggle: Actuate SWEEP_EN inside dwell
            # Phase 3 (1000 to 2000 us): Smoothly slew to initial sweep voltage
            dt_us = current_time_us - self.ramp_start_time_us
            ch = self.active_channel

            if dt_us < 500:
                # Phase 1: Ramp to cutoff
                alpha = dt_us / 500.0
                v_cell = self.ramp_initial_v_mv + alpha * (self.ramp_target_v_mv - self.ramp_initial_v_mv)
                if ch == ChannelType.PEROVSKITE:
                    self.vset_dac_p_mv = self.cell_to_dac_v(ch, v_cell)
                else:
                    self.vset_dac_t_mv = self.cell_to_dac_v(ch, v_cell)
            elif dt_us < 1000:
                # Phase 2: Dwell at cutoff (0.0 mA current)
                if ch == ChannelType.PEROVSKITE:
                    self.vset_dac_p_mv = self.cell_to_dac_v(ch, self.ramp_target_v_mv)
                else:
                    self.vset_dac_t_mv = self.cell_to_dac_v(ch, self.ramp_target_v_mv)

                # Actuate switch inside dwell
                if not self.switch_toggled_in_dwell:
                    ch_name = "perovskite" if ch == ChannelType.PEROVSKITE else "tandem"
                    self.gpio.set_sweep_return(ch_name, True)
                    self.switch_toggled_in_dwell = True
                    self.switch_toggle_time_us = current_time_us
                    self.current_at_switch_toggle_ma = meas_i_p_ma if ch == ChannelType.PEROVSKITE else meas_i_t_ma
            elif dt_us < 2000:
                # Phase 3: Slew to sweep start point
                restore_dt = dt_us - 1000
                alpha = restore_dt / 1000.0
                v_cell = self.ramp_target_v_mv + alpha * (self.sweep_start_v_mv - self.ramp_target_v_mv)
                if ch == ChannelType.PEROVSKITE:
                    self.vset_dac_p_mv = self.cell_to_dac_v(ch, v_cell)
                else:
                    self.vset_dac_t_mv = self.cell_to_dac_v(ch, v_cell)
            else:
                # Enter SWEEP
                self.state = SequencerState.SWEEP
                self.transition_log.append((current_time_us, SequencerState.SWEEP))
                self.sweep_point_index = 0
                self.point_start_time_us = current_time_us
                self.point_stage = 0
                self.sub_samples_v = []
                self.sub_samples_i = []

                # Select MUX to sweeping channel
                mux_ch = MuxChannel.PEROVSKITE if ch == ChannelType.PEROVSKITE else MuxChannel.TANDEM
                self.gpio.set_mux(True, mux_ch)

                # Set DAC for point 0
                if ch == ChannelType.PEROVSKITE:
                    self.vset_dac_p_mv = self.cell_to_dac_v(ch, self.sweep_start_v_mv)
                else:
                    self.vset_dac_t_mv = self.cell_to_dac_v(ch, self.sweep_start_v_mv)

        elif self.state == SequencerState.SWEEP:
            # ACQ-01 / ACQ-02 60-Point Sweep Schedule
            pt_dt_us = current_time_us - self.point_start_time_us
            ch = self.active_channel
            cur_v = meas_v_p_mv if ch == ChannelType.PEROVSKITE else meas_v_t_mv
            cur_i = meas_i_p_ma if ch == ChannelType.PEROVSKITE else meas_i_t_ma

            # Sampling schedule: 1200, 1300, 1400, 1500 us
            if pt_dt_us >= 1200 and self.point_stage == 0:
                self.gpio.pulse_convst(True)
                self.sub_samples_v.append(cur_v)
                self.sub_samples_i.append(cur_i)
                self.point_stage = 1
            elif pt_dt_us >= 1300 and self.point_stage == 1:
                self.gpio.pulse_convst(True)
                self.sub_samples_v.append(cur_v)
                self.sub_samples_i.append(cur_i)
                self.point_stage = 2
            elif pt_dt_us >= 1400 and self.point_stage == 2:
                self.gpio.pulse_convst(True)
                self.sub_samples_v.append(cur_v)
                self.sub_samples_i.append(cur_i)
                self.point_stage = 3
            elif pt_dt_us >= 1500 and self.point_stage == 3:
                self.gpio.pulse_convst(True)
                self.sub_samples_v.append(cur_v)
                self.sub_samples_i.append(cur_i)
                self.point_stage = 4

                # Arithmetic average of 4 samples per ACQ-02
                avg_v = sum(self.sub_samples_v) / 4.0
                avg_i = sum(self.sub_samples_i) / 4.0
                self.sweep_points.append({
                    "point_index": self.sweep_point_index,
                    "voltage_mv": avg_v,
                    "current_ma": avg_i,
                    "timestamp_us": current_time_us,
                })

            if pt_dt_us >= 1666:
                # Advance to next point or finish sweep
                self.sweep_point_index += 1
                if self.sweep_point_index < 60:
                    self.point_start_time_us = current_time_us
                    self.point_stage = 0
                    self.sub_samples_v = []
                    self.sub_samples_i = []
                    self.gpio.pulse_convst(False)

                    # 59 evenly spaced points down to 0.0 mV
                    alpha = self.sweep_point_index / 59.0
                    next_v = self.sweep_start_v_mv * (1.0 - alpha)
                    if ch == ChannelType.PEROVSKITE:
                        self.vset_dac_p_mv = self.cell_to_dac_v(ch, next_v)
                    else:
                        self.vset_dac_t_mv = self.cell_to_dac_v(ch, next_v)
                else:
                    # Sweep finished; transition to POST_RAMP
                    self.state = SequencerState.POST_RAMP
                    self.transition_log.append((current_time_us, SequencerState.POST_RAMP))
                    self.ramp_start_time_us = current_time_us
                    self.ramp_initial_v_mv = 0.0  # Sweep ended at 0.0 V command
                    self.ramp_target_v_mv = self.cutoff_p_mv if ch == ChannelType.PEROVSKITE else self.cutoff_t_mv
                    self.switch_toggled_in_dwell = False
                    self.switch_toggle_time_us = 0
                    self.current_at_switch_toggle_ma = 0.0

        elif self.state == SequencerState.POST_RAMP:
            # ACQ-05 Post-Switch Soft Ramp:
            # Phase 1 (0 to 500 us): Ramp from 0.0 V command to Cutoff
            # Phase 2 (500 to 1000 us): Dwell at Cutoff (current falls to 0.0 mA)
            # Switch toggle: De-assert SWEEP_EN inside dwell
            # Phase 3 (1000 to 2000 us): Smoothly restore prior hold target
            dt_us = current_time_us - self.ramp_start_time_us
            ch = self.active_channel

            if dt_us < 500:
                alpha = dt_us / 500.0
                v_cell = self.ramp_initial_v_mv + alpha * (self.ramp_target_v_mv - self.ramp_initial_v_mv)
                if ch == ChannelType.PEROVSKITE:
                    self.vset_dac_p_mv = self.cell_to_dac_v(ch, v_cell)
                else:
                    self.vset_dac_t_mv = self.cell_to_dac_v(ch, v_cell)
            elif dt_us < 1000:
                if ch == ChannelType.PEROVSKITE:
                    self.vset_dac_p_mv = self.cell_to_dac_v(ch, self.ramp_target_v_mv)
                else:
                    self.vset_dac_t_mv = self.cell_to_dac_v(ch, self.ramp_target_v_mv)

                if not self.switch_toggled_in_dwell:
                    ch_name = "perovskite" if ch == ChannelType.PEROVSKITE else "tandem"
                    self.gpio.set_sweep_return(ch_name, False)
                    self.switch_toggled_in_dwell = True
                    self.switch_toggle_time_us = current_time_us
                    self.current_at_switch_toggle_ma = meas_i_p_ma if ch == ChannelType.PEROVSKITE else meas_i_t_ma
            elif dt_us < 2000:
                restore_dt = dt_us - 1000
                alpha = restore_dt / 1000.0
                final_target = self.hold_target_p_mv if ch == ChannelType.PEROVSKITE else self.hold_target_t_mv
                v_cell = self.ramp_target_v_mv + alpha * (final_target - self.ramp_target_v_mv)
                if ch == ChannelType.PEROVSKITE:
                    self.vset_dac_p_mv = self.cell_to_dac_v(ch, v_cell)
                else:
                    self.vset_dac_t_mv = self.cell_to_dac_v(ch, v_cell)
            else:
                # Return to HOLD
                self.state = SequencerState.HOLD
                self.transition_log.append((current_time_us, SequencerState.HOLD))
                self.active_channel = None

    def trip_fault(self, fault_code: str, timestamp_us: int) -> None:
        """Emergency safe shutdown into FAULT state."""
        self.state = SequencerState.FAULT
        self.fault_code = fault_code
        self.transition_log.append((timestamp_us, SequencerState.FAULT))
        self.gpio.safe_all_off()
        # Reset DAC outputs to safe bias level (0.0 V command)
        self.vset_dac_p_mv = VBIAS_MV
        self.vset_dac_t_mv = VBIAS_MV
