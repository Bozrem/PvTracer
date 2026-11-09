"""Safety Supervisor Watchdog and Over-Current Protection (STATE-02).

Enforces:
1. Sweep duration watchdog: terminates stuck sweeps within 250 ms.
2. Host communication loss timeout (configurable, default 1.0 s).
3. Over-current trip limits:
   - Perovskite channel: 3.5 mA trip limit.
   - Tandem channel: 20.0 mA trip limit.
4. Automatic safe shutdown:
   - Immediately pulls SWEEP_EN low on all channels (forces Hold return).
   - Resets DAC setpoints to safe 0.0 V command (VSET = VBIAS).
   - Disables analog multiplexer (MUX_EN = 0).
   - Latches fault state and requires host re-initialization before resuming.
"""
from __future__ import annotations

import enum
from typing import Optional

from .sequencer import AcquisitionSequencer, SequencerState


class FaultCode(enum.Enum):
    """Safety supervisor trip reasons."""
    NONE = "NONE"
    SWEEP_TIMEOUT = "SWEEP_TIMEOUT"
    OVERCURRENT_TRIP = "OVERCURRENT_TRIP"
    COMM_LOSS = "COMM_LOSS"
    DUPLICATE_SWEEP = "DUPLICATE_SWEEP"


class SafetySupervisor:
    """Supervises firmware and hardware safety interlocks."""

    def __init__(
        self,
        heartbeat_timeout_ms: float = 1000.0,
        sweep_watchdog_timeout_ms: float = 250.0,
        max_i_perovskite_ma: float = 3.5,
        max_i_tandem_ma: float = 20.0,
    ):
        self.heartbeat_timeout_ms = float(heartbeat_timeout_ms)
        self.sweep_watchdog_timeout_ms = float(sweep_watchdog_timeout_ms)
        self.max_i_perovskite_ma = float(max_i_perovskite_ma)
        self.max_i_tandem_ma = float(max_i_tandem_ma)

        self.last_heartbeat_time_ms: Optional[float] = None
        self.tripped = False
        self.trip_reason = FaultCode.NONE
        self.trip_timestamp_ms: Optional[float] = None

    def feed_heartbeat(self, current_time_ms: float) -> None:
        """Feed the host watchdog timer."""
        self.last_heartbeat_time_ms = float(current_time_ms)

    def safe_shutdown(self, sequencer: AcquisitionSequencer, reason: FaultCode, timestamp_ms: float) -> None:
        """Execute emergency safe shutdown."""
        self.tripped = True
        self.trip_reason = reason
        self.trip_timestamp_ms = timestamp_ms
        sequencer.trip_fault(reason.value, int(timestamp_ms * 1000.0))

    def check(
        self,
        sequencer: AcquisitionSequencer,
        current_time_ms: float,
        meas_i_p_ma: float,
        meas_i_t_ma: float,
    ) -> bool:
        """Perform comprehensive supervisor safety checks.

        Returns True if system is healthy, False if tripped.
        """
        if self.tripped:
            sequencer.trip_fault(self.trip_reason.value, int(current_time_ms * 1000.0))
            return False

        # 1. Host Communication Loss Check
        if self.last_heartbeat_time_ms is not None:
            if (current_time_ms - self.last_heartbeat_time_ms) > self.heartbeat_timeout_ms:
                self.safe_shutdown(sequencer, FaultCode.COMM_LOSS, current_time_ms)
                return False

        # 2. Over-Current Trip Protection (3.5 mA Perovskite / 20.0 mA Tandem)
        if abs(meas_i_p_ma) > self.max_i_perovskite_ma:
            self.safe_shutdown(sequencer, FaultCode.OVERCURRENT_TRIP, current_time_ms)
            return False

        if abs(meas_i_t_ma) > self.max_i_tandem_ma:
            self.safe_shutdown(sequencer, FaultCode.OVERCURRENT_TRIP, current_time_ms)
            return False

        # 3. Sweep Duration Watchdog (STATE-02: must end within 250 ms)
        if sequencer.state in (SequencerState.SWEEP, SequencerState.PRE_RAMP, SequencerState.POST_RAMP):
            sweep_duration_ms = current_time_ms - (sequencer.sweep_start_time_us / 1000.0)
            if sweep_duration_ms > self.sweep_watchdog_timeout_ms:
                self.safe_shutdown(sequencer, FaultCode.SWEEP_TIMEOUT, current_time_ms)
                return False

        return True

    def reset(self, sequencer: AcquisitionSequencer, current_time_ms: float) -> bool:
        """Reset supervisor after safe re-initialization."""
        self.tripped = False
        self.trip_reason = FaultCode.NONE
        self.trip_timestamp_ms = None
        self.last_heartbeat_time_ms = current_time_ms
        sequencer.state = SequencerState.IDLE
        sequencer.fault_code = None
        sequencer.gpio.safe_all_off()
        return True
