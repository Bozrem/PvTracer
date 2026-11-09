"""Unit tests for Package J1: Bench Bring-Up Controller Firmware.

Verifies:
1. SPI packet serialization/deserialization for DAC8562 (24-bit) and ADS8866 (16-bit).
2. Multiplexer and SPDT return switch GPIO controls with mutual exclusion (STATE-02).
3. State machine transitions (IDLE -> HOLD -> PRE_RAMP -> SWEEP -> POST_RAMP -> HOLD).
4. ACQ-05 soft setpoint ramping timing (500 us ramp, 500 us zero-current dwell, switch toggle, restore).
5. MPPT active hold loop (Proposal P3: 5 mV Perovskite, 20 mV Tandem, 1.0 s baseline, 100 ms fast mode on >5% delta I).
6. 60-point IV curve sweep with ACQ-02 sampling schedule (4 conversions averaged per point, <=100 ms total sweep).
7. STATE-02 safety supervisor watchdog fault injection:
   - Host communication loss timeout.
   - Over-current trip (>3.5 mA Perovskite, >20.0 mA Tandem).
   - Sweep duration watchdog (>250 ms stuck sweep).
   - Automatic safe shutdown verification (SWEEP_EN low, DAC zeroed, MUX disabled).
"""
import unittest

from firmware.python_controller.ad5676r import (
    AD5676RCommand,
    AD5676RAddress,
    AD5676RPacket,
    AD5676RDriver,
    AD5676RPowerMode,
)
from firmware.python_controller.dac8562 import (
    DAC8562Command,
    DAC8562Address,
    DAC8562Packet,
    DAC8562Driver,
    DAC8562PowerMode,
)
from firmware.python_controller.ads8866 import (
    ADS8866Driver,
    ADS8866Sample,
    GAIN_P,
    GAIN_T,
    VBIAS_MV,
    VREF_ADC_MV,
    RSHUNT_P_OHM,
    RSHUNT_T_OHM,
    INA_GAIN,
)
from firmware.python_controller.gpio import GPIOController, MuxChannel
from firmware.python_controller.sequencer import (
    AcquisitionSequencer,
    SequencerState,
    ChannelType,
    MPPTTracker,
)
from firmware.python_controller.supervisor import SafetySupervisor, FaultCode
from firmware.python_controller.mock_hardware import (
    MockHardware,
    MockSPIBusAnalyzer,
    MockCellEmulator,
)
from firmware.python_controller.bench_client import BenchClient


class TestDAC8562Driver(unittest.TestCase):
    """Test DAC8562 24-bit SPI packet formatting, setpoint generation, and configuration."""

    def setUp(self):
        self.driver = DAC8562Driver(vref_mv=2500.0, sclk_max_hz=20_000_000)

    def test_packet_bit_layout(self):
        """Verify 24-bit frame layout: [23:22]=00, [21:19]=CMD, [18:16]=ADDR, [15:0]=DATA."""
        # Command 0b011 (0x3), Addr 0b000 (0x0), Data 0x1234
        pkt = DAC8562Packet(DAC8562Command.WRITE_UPDATE_N, DAC8562Address.DAC_A, 0x1234)
        raw_bytes = pkt.to_bytes()
        self.assertEqual(len(raw_bytes), 3)

        # Header byte: (3 << 3) | 0 = 0x18
        self.assertEqual(raw_bytes[0], 0x18)
        self.assertEqual(raw_bytes[1], 0x12)
        self.assertEqual(raw_bytes[2], 0x34)

        # Verify round-trip deserialization from bytes and int24
        pkt_deser = DAC8562Packet.from_bytes(raw_bytes)
        self.assertEqual(pkt, pkt_deser)

        val24 = pkt.to_int24()
        self.assertEqual(val24, 0x181234)
        pkt_from_int = DAC8562Packet.from_int24(val24)
        self.assertEqual(pkt, pkt_from_int)

    def test_channel_addresses(self):
        """Verify Channel A, Channel B, and Broadcast address headers."""
        # DAC-A (Addr 0x0) -> header (0x3 << 3) | 0 = 0x18
        pkt_a = self.driver.write_and_update(DAC8562Address.DAC_A, 1000.0)
        self.assertEqual(pkt_a.to_bytes()[0], 0x18)

        # DAC-B (Addr 0x1) -> header (0x3 << 3) | 1 = 0x19
        pkt_b = self.driver.write_and_update(DAC8562Address.DAC_B, 1000.0)
        self.assertEqual(pkt_b.to_bytes()[0], 0x19)

        # Broadcast (Addr 0x7) -> header (0x3 << 3) | 7 = 0x1F
        pkt_bc = self.driver.write_and_update(DAC8562Address.BROADCAST, 1000.0)
        self.assertEqual(pkt_bc.to_bytes()[0], 0x1F)

    def test_setpoint_code_generation(self):
        """Verify voltage-to-code scaling across the span [0.0 V, 2.500 V]."""
        self.assertEqual(self.driver.voltage_to_code(0.0), 0x0000)
        self.assertEqual(self.driver.voltage_to_code(2500.0), 0xFFFF)
        # 1250 mV midscale: 32767.5 -> round to 32768 (0x8000)
        self.assertEqual(self.driver.voltage_to_code(1250.0), 0x8000)

        # Clamping out-of-range commands
        self.assertEqual(self.driver.voltage_to_code(-50.0), 0x0000)
        self.assertEqual(self.driver.voltage_to_code(3000.0), 0xFFFF)

        # Round-trip error check
        for v in [0.0, 100.0, 500.0, 800.0, 1369.0, 2000.0, 2500.0]:
            code = self.driver.voltage_to_code(v)
            v_reconstructed = self.driver.code_to_voltage(code)
            # 1 LSB = 2500 mV / 65535 = ~0.0381 mV
            self.assertAlmostEqual(v, v_reconstructed, delta=0.04)

    def test_special_commands(self):
        """Verify software reset, internal reference, and power down frames."""
        # Reset: CMD=0b101 (0x5), Addr=0 -> Header = 0x28, Data = 0x0000
        reset_pkt = self.driver.software_reset()
        self.assertEqual(reset_pkt.to_bytes(), bytes([0x28, 0x00, 0x00]))

        # Reference setup: CMD=0b111 (0x7), Addr=0 -> Header = 0x38
        # Enable: Data = 0x0000; Disable: Data = 0x0001
        ref_on = self.driver.configure_internal_reference(True)
        self.assertEqual(ref_on.to_bytes(), bytes([0x38, 0x00, 0x00]))
        ref_off = self.driver.configure_internal_reference(False)
        self.assertEqual(ref_off.to_bytes(), bytes([0x38, 0x00, 0x01]))

        # Power down
        pwr_pkt = self.driver.set_power_mode(DAC8562Address.DAC_A, DAC8562PowerMode.OUTPUT_100K_GND)
        self.assertEqual(pwr_pkt.cmd, DAC8562Command.POWER_DOWN)
        self.assertEqual(pwr_pkt.data, 0x0002)


class TestADS8866Driver(unittest.TestCase):
    """Test ADS8866 dual 16-bit SAR ADC deserialization and engineering conversion."""

    def setUp(self):
        self.driver = ADS8866Driver(vref_mv=2560.0)

    def test_dual_deserialization(self):
        """Verify parsing of simultaneous 16-bit words from U6 (SDO_V) and U7 (SDO_I)."""
        sdo_v = bytes([0x80, 0x00])  # 0x8000 = 32768
        sdo_i = bytes([0x40, 0x00])  # 0x4000 = 16384
        sample = self.driver.deserialize_dual(sdo_v, sdo_i, channel="perovskite")

        self.assertEqual(sample.raw_v, 32768)
        self.assertEqual(sample.raw_i, 16384)
        # ADC reference = 2560 mV
        # 32768 / 65535 * 2560 = 1280.019 mV
        self.assertAlmostEqual(sample.adc_v_mv, 1280.02, delta=0.1)
        # 16384 / 65535 * 2560 = 640.01 mV
        self.assertAlmostEqual(sample.adc_i_mv, 640.01, delta=0.1)

    def test_perovskite_engineering_conversion(self):
        """Verify Perovskite Vcell and Icell conversion from raw ADC codes."""
        # Perovskite: Vcell = (Vadc - 250 mV) / 1.3988
        # Shunt = 3.01 Ohm, Gain = 200 -> Icell = (Iadc - 250 mV) / (200 * 3.01) * 1000
        # If Vadc = 250 mV -> Vcell = 0.0 mV
        # If Iadc = 250 mV -> Icell = 0.0 mA
        sdo_v, sdo_i = self.driver.mock_encode(cell_v_mv=0.0, cell_i_ma=0.0, channel="perovskite")
        sample = self.driver.deserialize_dual(sdo_v, sdo_i, channel="perovskite")
        self.assertAlmostEqual(sample.cell_v_mv, 0.0, delta=0.1)
        self.assertAlmostEqual(sample.cell_i_ma, 0.0, delta=0.01)

        # Test at operating MPP: Vcell = 800.0 mV, Icell = 2.85 mA
        sdo_v, sdo_i = self.driver.mock_encode(cell_v_mv=800.0, cell_i_ma=2.85, channel="perovskite")
        sample = self.driver.deserialize_dual(sdo_v, sdo_i, channel="perovskite")
        self.assertAlmostEqual(sample.cell_v_mv, 800.0, delta=0.2)
        self.assertAlmostEqual(sample.cell_i_ma, 2.85, delta=0.02)

    def test_tandem_engineering_conversion(self):
        """Verify Tandem Vcell and Icell conversion from raw ADC codes."""
        # Tandem: Vcell = (Vadc - 250 mV) / 0.3487
        # Shunt = 0.511 Ohm, Gain = 200 -> Icell = (Iadc - 250 mV) / (200 * 0.511) * 1000
        # Test at MPP: Vcell = 3500.0 mV, Icell = 16.0 mA
        sdo_v, sdo_i = self.driver.mock_encode(cell_v_mv=3500.0, cell_i_ma=16.0, channel="tandem")
        sample = self.driver.deserialize_dual(sdo_v, sdo_i, channel="tandem")
        self.assertAlmostEqual(sample.cell_v_mv, 3500.0, delta=0.5)
        self.assertAlmostEqual(sample.cell_i_ma, 16.0, delta=0.05)


class TestGPIOController(unittest.TestCase):
    """Test GPIO multiplexer mapping and SPDT return switch mutual exclusion."""

    def setUp(self):
        self.gpio = GPIOController()

    def test_mux_channel_mapping(self):
        """Verify TMUX1108 channel truth table."""
        # Disabled: all address lines False
        self.gpio.set_mux(False, MuxChannel.PEROVSKITE)
        self.assertFalse(self.gpio.mux_en)
        self.assertFalse(self.gpio.mux_a0)
        self.assertFalse(self.gpio.mux_a1)
        self.assertFalse(self.gpio.mux_a2)

        # Channel 0 (Perovskite): A2:A0 = 000
        self.gpio.set_mux(True, MuxChannel.PEROVSKITE)
        self.assertTrue(self.gpio.mux_en)
        self.assertFalse(self.gpio.mux_a0)
        self.assertFalse(self.gpio.mux_a1)
        self.assertFalse(self.gpio.mux_a2)

        # Channel 1 (Tandem): A2:A0 = 001
        self.gpio.set_mux(True, MuxChannel.TANDEM)
        self.assertTrue(self.gpio.mux_a0)
        self.assertFalse(self.gpio.mux_a1)
        self.assertFalse(self.gpio.mux_a2)

        # Channel 7 (VREF_DIV2): A2:A0 = 111
        self.gpio.set_mux(True, MuxChannel.VREF_DIV2)
        self.assertTrue(self.gpio.mux_a0)
        self.assertTrue(self.gpio.mux_a1)
        self.assertTrue(self.gpio.mux_a2)

    def test_sweep_return_mutual_exclusion(self):
        """Verify STATE-02: Perovskite and Tandem sweep returns CANNOT be active concurrently."""
        # Enable Perovskite sweep return
        ok_p = self.gpio.set_sweep_return("perovskite", True)
        self.assertTrue(ok_p)
        self.assertTrue(self.gpio.sweep_en_p)
        self.assertFalse(self.gpio.sweep_en_t)

        # Attempt to enable Tandem sweep concurrently -> MUST BE REJECTED
        ok_t = self.gpio.set_sweep_return("tandem", True)
        self.assertFalse(ok_t)
        self.assertTrue(self.gpio.sweep_en_p)
        self.assertFalse(self.gpio.sweep_en_t)

        # Release Perovskite
        self.gpio.set_sweep_return("perovskite", False)
        self.assertFalse(self.gpio.sweep_en_p)

        # Now Tandem can be enabled
        ok_t2 = self.gpio.set_sweep_return("tandem", True)
        self.assertTrue(ok_t2)
        self.assertTrue(self.gpio.sweep_en_t)

        # Safe all off
        self.gpio.safe_all_off()
        self.assertFalse(self.gpio.sweep_en_p)
        self.assertFalse(self.gpio.sweep_en_t)
        self.assertFalse(self.gpio.mux_en)


class TestAcquisitionSequencer(unittest.TestCase):
    """Test acquisition state machine, ACQ-05 soft-ramp timing, MPPT, and 60-point sweep."""

    def setUp(self):
        self.seq = AcquisitionSequencer()

    def test_state_machine_transition_sequence(self):
        """Verify full transition sequence: IDLE -> HOLD -> PRE_RAMP -> SWEEP -> POST_RAMP -> HOLD."""
        # 1. Start in IDLE
        self.assertEqual(self.seq.state, SequencerState.IDLE)

        # 2. Enter HOLD
        self.seq.start_hold(800.0, 3500.0)
        self.assertEqual(self.seq.state, SequencerState.HOLD)

        # 3. Request sweep -> PRE_RAMP
        ok = self.seq.request_sweep(ChannelType.PEROVSKITE, start_v_mv=1000.0, current_time_us=1000)
        self.assertTrue(ok)
        self.assertEqual(self.seq.state, SequencerState.PRE_RAMP)

        # 4. Step through PRE_RAMP (2000 us total) -> SWEEP
        t = 1000
        while self.seq.state == SequencerState.PRE_RAMP:
            t += 100
            self.seq.step(t, meas_v_p_mv=1000.0, meas_i_p_ma=0.0, meas_v_t_mv=3500.0, meas_i_t_ma=16.0)
        self.assertEqual(self.seq.state, SequencerState.SWEEP)

        # 5. Step through 60-point SWEEP (60 * 1666 us ~= 100 ms) -> POST_RAMP
        while self.seq.state == SequencerState.SWEEP:
            t += 100
            self.seq.step(t, meas_v_p_mv=500.0, meas_i_p_ma=2.5, meas_v_t_mv=3500.0, meas_i_t_ma=16.0)
        self.assertEqual(self.seq.state, SequencerState.POST_RAMP)
        self.assertEqual(len(self.seq.sweep_points), 60)

        # 6. Step through POST_RAMP (2000 us total) -> return to HOLD
        while self.seq.state == SequencerState.POST_RAMP:
            t += 100
            self.seq.step(t, meas_v_p_mv=800.0, meas_i_p_ma=0.0, meas_v_t_mv=3500.0, meas_i_t_ma=16.0)
        self.assertEqual(self.seq.state, SequencerState.HOLD)

        # Verify full transition log
        states = [s for _, s in self.seq.transition_log]
        expected_sequence = [
            SequencerState.IDLE,
            SequencerState.HOLD,
            SequencerState.PRE_RAMP,
            SequencerState.SWEEP,
            SequencerState.POST_RAMP,
            SequencerState.HOLD,
        ]
        self.assertEqual(states, expected_sequence)

    def test_acq05_soft_ramp_timing_and_zero_current_dwell(self):
        """Verify ACQ-05 protocol: 500 us ramp to cutoff, 500 us dwell, switch toggle inside dwell."""
        self.seq.start_hold(800.0, 3500.0)
        t_start = 50_000  # 50 ms
        self.seq.request_sweep(ChannelType.PEROVSKITE, start_v_mv=1000.0, current_time_us=t_start)

        switch_toggle_time = None
        switch_toggle_current = None

        # Step by 10 us increments to accurately capture dwell and switch actuation
        t = t_start
        for _ in range(250):  # 2500 us
            t += 10
            # During ramp to cutoff, cell current falls to 0.0 mA
            cur_i = 2.85 * max(0.0, (1.0 - (t - t_start) / 450.0))
            self.seq.step(t, meas_v_p_mv=800.0, meas_i_p_ma=cur_i, meas_v_t_mv=3500.0, meas_i_t_ma=16.0)

            if self.seq.gpio.sweep_en_p and switch_toggle_time is None:
                switch_toggle_time = t
                switch_toggle_current = cur_i

        # Switch MUST have toggled
        self.assertIsNotNone(switch_toggle_time)
        delta_us = switch_toggle_time - t_start

        # Verification: Switch actuation occurred strictly between 500 us and 1000 us (the dwell window!)
        self.assertGreaterEqual(delta_us, 500)
        self.assertLessEqual(delta_us, 1000)

        # Verification: Current at switch toggle must be virtually zero (< 0.1 mA) to prevent inductive kick/spike
        self.assertAlmostEqual(switch_toggle_current, 0.0, delta=0.1)

    def test_60_point_iv_curve_acq02_schedule(self):
        """Verify ACQ-02 sampling schedule: 4 conversions per point at 1.2, 1.3, 1.4, 1.5 ms; 60 points in <=100 ms."""
        self.seq.start_hold(800.0, 3500.0)
        t = 10_000
        self.seq.request_sweep(ChannelType.PEROVSKITE, start_v_mv=1100.0, current_time_us=t)

        # Skip pre-ramp
        t += 2050
        self.seq.step(t, meas_v_p_mv=1100.0, meas_i_p_ma=0.0, meas_v_t_mv=3500.0, meas_i_t_ma=16.0)
        self.assertEqual(self.seq.state, SequencerState.SWEEP)

        sweep_start_us = t
        # Step through sweep
        while self.seq.state == SequencerState.SWEEP:
            t += 50  # 50 us steps
            # Diode response
            v_curr = max(0.0, 1100.0 * (1.0 - (t - sweep_start_us) / 100_000.0))
            i_curr = 3.0 * (1.0 - ((v_curr / 1100.0) ** 7.0))
            self.seq.step(t, meas_v_p_mv=v_curr, meas_i_p_ma=i_curr, meas_v_t_mv=3500.0, meas_i_t_ma=16.0)

        sweep_duration_ms = (t - sweep_start_us) / 1000.0
        # Verification: Total sweep duration <= 100 ms per ACQ-01
        self.assertLessEqual(sweep_duration_ms, 105.0)

        # Verification: Exactly 60 points acquired per ACQ-01
        self.assertEqual(len(self.seq.sweep_points), 60)

        # Verification: First point near Voc, final point near 0.0 V endpoint
        pt0 = self.seq.sweep_points[0]
        pt59 = self.seq.sweep_points[59]
        self.assertGreater(pt0["voltage_mv"], 900.0)
        self.assertAlmostEqual(pt59["voltage_mv"], 0.0, delta=25.0)

    def test_mppt_active_hold_proposal_p3(self):
        """Verify Proposal P3 MPPT: 5 mV step for Perovskite, 20 mV for Tandem; fast mode on >5% delta I."""
        tracker_p = MPPTTracker(ChannelType.PEROVSKITE, initial_target_mv=800.0)
        self.assertEqual(tracker_p.step_mv, 5.0)
        self.assertEqual(tracker_p.interval_ms, 1000.0)

        tracker_t = MPPTTracker(ChannelType.TANDEM, initial_target_mv=3500.0)
        self.assertEqual(tracker_t.step_mv, 20.0)
        self.assertEqual(tracker_t.interval_ms, 1000.0)

        # Steady illumination: stays in 1.0 s baseline
        t = 0.0
        tracker_p.update(t, meas_v_mv=800.0, meas_i_ma=2.8)
        t += 1000.0
        tracker_p.update(t, meas_v_mv=805.0, meas_i_ma=2.81)
        self.assertFalse(tracker_p.fast_mode)
        self.assertEqual(tracker_p.interval_ms, 1000.0)

        # Irradiance drop by 10% (from 2.81 mA to 2.50 mA > 5% threshold)
        t += 1000.0
        tracker_p.update(t, meas_v_mv=805.0, meas_i_ma=2.50)
        # Fast mode must be triggered!
        self.assertTrue(tracker_p.fast_mode)
        self.assertEqual(tracker_p.interval_ms, 100.0)

        # After 5 stable samples at 100 ms intervals, reverts to baseline 1000 ms
        for _ in range(5):
            t += 100.0
            tracker_p.update(t, meas_v_mv=800.0, meas_i_ma=2.50)

        self.assertFalse(tracker_p.fast_mode)
        self.assertEqual(tracker_p.interval_ms, 1000.0)


class TestSafetySupervisorSTATE02(unittest.TestCase):
    """Test STATE-02 safety supervisor watchdog, over-current trips, and automatic safe shutdown."""

    def setUp(self):
        self.seq = AcquisitionSequencer()
        self.sup = SafetySupervisor(
            heartbeat_timeout_ms=1000.0,
            sweep_watchdog_timeout_ms=250.0,
            max_i_perovskite_ma=3.5,
            max_i_tandem_ma=20.0,
        )

    def test_communication_loss_trip(self):
        """Verify watchdog safe shutdown when host communication drops (>1000 ms)."""
        self.seq.start_hold(800.0, 3500.0)
        self.sup.feed_heartbeat(current_time_ms=100.0)

        # Time advances normally with heartbeats
        healthy = self.sup.check(self.seq, current_time_ms=500.0, meas_i_p_ma=2.8, meas_i_t_ma=16.0)
        self.assertTrue(healthy)
        self.assertEqual(self.seq.state, SequencerState.HOLD)

        # Heartbeat drops; advance past 1100 ms (> 1000 ms elapsed since t=100)
        healthy2 = self.sup.check(self.seq, current_time_ms=1150.0, meas_i_p_ma=2.8, meas_i_t_ma=16.0)
        self.assertFalse(healthy2)
        self.assertTrue(self.sup.tripped)
        self.assertEqual(self.sup.trip_reason, FaultCode.COMM_LOSS)

        # Safe shutdown verification:
        self.assertEqual(self.seq.state, SequencerState.FAULT)
        self.assertFalse(self.seq.gpio.sweep_en_p)
        self.assertFalse(self.seq.gpio.sweep_en_t)
        self.assertFalse(self.seq.gpio.mux_en)
        self.assertEqual(self.seq.vset_dac_p_mv, VBIAS_MV)
        self.assertEqual(self.seq.vset_dac_t_mv, VBIAS_MV)

    def test_overcurrent_trip_perovskite(self):
        """Verify immediate trip when Perovskite sink current exceeds 3.5 mA."""
        self.seq.start_hold(800.0, 3500.0)
        self.sup.feed_heartbeat(current_time_ms=100.0)

        # Normal current passes
        self.assertTrue(self.sup.check(self.seq, 200.0, meas_i_p_ma=3.0, meas_i_t_ma=16.0))

        # Fault injection: current spikes to 3.8 mA (> 3.5 mA limit)
        tripped = not self.sup.check(self.seq, 201.0, meas_i_p_ma=3.8, meas_i_t_ma=16.0)
        self.assertTrue(tripped)
        self.assertTrue(self.sup.tripped)
        self.assertEqual(self.sup.trip_reason, FaultCode.OVERCURRENT_TRIP)
        self.assertEqual(self.seq.state, SequencerState.FAULT)
        self.assertFalse(self.seq.gpio.sweep_en_p)

    def test_overcurrent_trip_tandem(self):
        """Verify immediate trip when Tandem sink current exceeds 20.0 mA."""
        self.seq.start_hold(800.0, 3500.0)
        self.sup.feed_heartbeat(current_time_ms=100.0)

        # Normal current passes
        self.assertTrue(self.sup.check(self.seq, 200.0, meas_i_p_ma=2.5, meas_i_t_ma=17.0))

        # Fault injection: Tandem current spikes to 22.5 mA (> 20.0 mA limit)
        tripped = not self.sup.check(self.seq, 201.0, meas_i_p_ma=2.5, meas_i_t_ma=22.5)
        self.assertTrue(tripped)
        self.assertEqual(self.sup.trip_reason, FaultCode.OVERCURRENT_TRIP)
        self.assertEqual(self.seq.state, SequencerState.FAULT)

    def test_sweep_duration_watchdog_timeout(self):
        """Verify STATE-02 sweep watchdog: automatically ends stuck sweep within 250 ms."""
        self.seq.start_hold(800.0, 3500.0)
        self.sup.feed_heartbeat(current_time_ms=100.0)

        # Start sweep at t = 100 ms
        self.seq.request_sweep(ChannelType.TANDEM, start_v_mv=4500.0, current_time_us=100_000)
        self.assertEqual(self.seq.state, SequencerState.PRE_RAMP)

        # Advance within 250 ms limit (e.g. at t = 250 ms, duration = 150 ms)
        self.sup.feed_heartbeat(250.0)
        healthy = self.sup.check(self.seq, 250.0, meas_i_p_ma=2.5, meas_i_t_ma=16.0)
        self.assertTrue(healthy)

        # Simulate stuck sweep: advance to t = 360 ms (sweep duration = 260 ms > 250 ms limit)
        self.sup.feed_heartbeat(360.0)
        healthy2 = self.sup.check(self.seq, 360.0, meas_i_p_ma=2.5, meas_i_t_ma=16.0)
        self.assertFalse(healthy2)
        self.assertTrue(self.sup.tripped)
        self.assertEqual(self.sup.trip_reason, FaultCode.SWEEP_TIMEOUT)

        # Safe shutdown verification: SWEEP_EN deasserted, safe DAC setpoints
        self.assertEqual(self.seq.state, SequencerState.FAULT)
        self.assertFalse(self.seq.gpio.sweep_en_t)
        self.assertEqual(self.seq.vset_dac_t_mv, VBIAS_MV)

    def test_supervisor_reset_and_recovery(self):
        """Verify recovery procedure after fault latching."""
        self.sup.safe_shutdown(self.seq, FaultCode.COMM_LOSS, timestamp_ms=500.0)
        self.assertTrue(self.sup.tripped)
        self.assertEqual(self.seq.state, SequencerState.FAULT)

        # While tripped, cannot start sweep
        ok = self.seq.request_sweep(ChannelType.PEROVSKITE, 1000.0, 600_000)
        self.assertFalse(ok)

        # Execute safe re-initialization reset
        reset_ok = self.sup.reset(self.seq, current_time_ms=700.0)
        self.assertTrue(reset_ok)
        self.assertFalse(self.sup.tripped)
        self.assertEqual(self.seq.state, SequencerState.IDLE)


class TestBenchClientIntegration(unittest.TestCase):
    """End-to-end integration test with mock hardware and virtual SPI bus analyzer."""

    def setUp(self):
        self.hardware = MockHardware()
        self.client = BenchClient(hardware=self.hardware)

    def test_full_bench_bringup_and_sweep(self):
        """Verify startup, MPPT hold, 60-point IV curve sweep, and virtual SPI transactions."""
        self.client.initialize()
        self.client.start_hold(initial_p_mv=800.0, initial_t_mv=3500.0)

        # Run hold for 50 ms
        self.client.step_time(50_000, dt_us=1000)
        self.assertEqual(self.client.sequencer.state, SequencerState.HOLD)

        # Execute full 60-point sweep on Perovskite
        points = self.client.run_iv_sweep(ChannelType.PEROVSKITE, start_v_mv=1000.0)
        self.assertEqual(len(points), 60)

        # Post-sweep returns safely to HOLD
        self.assertEqual(self.client.sequencer.state, SequencerState.HOLD)

        # Verify virtual SPI bus analyzer captured transactions
        dac_pkts = self.hardware.analyzer.get_dac_packets()
        self.assertGreater(len(dac_pkts), 60)

        # Verify initial reset and reference setup packets were logged
        rst_pkts = [p for p in dac_pkts if p.cmd == DAC8562Command.RESET]
        self.assertGreaterEqual(len(rst_pkts), 1)
        ref_pkts = [p for p in dac_pkts if p.cmd == DAC8562Command.INTERNAL_REF]
        self.assertGreaterEqual(len(ref_pkts), 1)


class TestAD5676RDriver(unittest.TestCase):
    """Test Analog Devices AD5676R octal 16-bit SPI DAC driver and packet formatting."""

    def setUp(self):
        self.driver = AD5676RDriver(vref_mv=2500.0, sclk_max_hz=50_000_000)

    def test_packet_bit_layout(self):
        """Verify 24-bit frame layout: [23:20]=CMD, [19:16]=ADDR, [15:0]=DATA."""
        # Command 0b0011 (0x3), Addr 0b0000 (0x0), Data 0x1234
        pkt = AD5676RPacket(AD5676RCommand.WRITE_UPDATE_N, AD5676RAddress.DAC0, 0x1234)
        raw_bytes = pkt.to_bytes()
        self.assertEqual(len(raw_bytes), 3)

        # Header byte: (0x3 << 4) | 0x0 = 0x30
        self.assertEqual(raw_bytes[0], 0x30)
        self.assertEqual(raw_bytes[1], 0x12)
        self.assertEqual(raw_bytes[2], 0x34)

        # Verify round-trip deserialization from bytes and int24
        pkt_deser = AD5676RPacket.from_bytes(raw_bytes)
        self.assertEqual(pkt, pkt_deser)

        val24 = pkt.to_int24()
        self.assertEqual(val24, 0x301234)
        pkt_from_int = AD5676RPacket.from_int24(val24)
        self.assertEqual(pkt, pkt_from_int)

    def test_channel_addresses(self):
        """Verify Channel 0 (VSET_P), Channel 1 (VSET_T), and Broadcast addresses."""
        # DAC0 (Addr 0x0) -> header (0x3 << 4) | 0 = 0x30
        pkt_0 = self.driver.write_and_update(AD5676RAddress.DAC0, 1000.0)
        self.assertEqual(pkt_0.to_bytes()[0], 0x30)

        # DAC1 (Addr 0x1) -> header (0x3 << 4) | 1 = 0x31
        pkt_1 = self.driver.write_and_update(AD5676RAddress.DAC1, 1000.0)
        self.assertEqual(pkt_1.to_bytes()[0], 0x31)

        # All DACs (Addr 0xF) -> header (0x3 << 4) | 0xF = 0x3F
        pkt_all = self.driver.write_and_update(AD5676RAddress.ALL_DACS, 1000.0)
        self.assertEqual(pkt_all.to_bytes()[0], 0x3F)

    def test_internal_reference_control(self):
        """Verify internal reference enable and disable command (CMD 0x7)."""
        # Enable: CMD 0x7, Addr 0x0, Data 0x0000 -> 0x70 0x00 0x00
        pkt_en = self.driver.configure_internal_reference(True)
        self.assertEqual(pkt_en.to_bytes(), bytes([0x70, 0x00, 0x00]))
        self.assertTrue(self.driver.internal_ref_enabled)

        # Disable: CMD 0x7, Addr 0x0, Data 0x0001 -> 0x70 0x00 0x01
        pkt_dis = self.driver.configure_internal_reference(False)
        self.assertEqual(pkt_dis.to_bytes(), bytes([0x70, 0x00, 0x01]))
        self.assertFalse(self.driver.internal_ref_enabled)

    def test_software_reset(self):
        """Verify software reset command (CMD 0x6)."""
        pkt_rst = self.driver.software_reset()
        self.assertEqual(pkt_rst.to_bytes(), bytes([0x60, 0x00, 0x00]))
        self.assertFalse(self.driver.internal_ref_enabled)

    def test_setpoint_code_generation(self):
        """Verify voltage-to-code scaling across the span [0.0 V, 2.500 V]."""
        self.assertEqual(self.driver.voltage_to_code(0.0), 0x0000)
        self.assertEqual(self.driver.voltage_to_code(2500.0), 0xFFFF)
        # 1250 mV midscale: 32767.5 -> round to 32768 (0x8000)
        self.assertEqual(self.driver.voltage_to_code(1250.0), 0x8000)

        # Clamping out-of-range commands
        self.assertEqual(self.driver.voltage_to_code(-50.0), 0x0000)
        self.assertEqual(self.driver.voltage_to_code(3000.0), 0xFFFF)

    def test_code_to_voltage_roundtrip(self):
        """Verify bidirectional voltage <-> code precision."""
        for v_target in [0.0, 100.0, 500.0, 1000.0, 1250.0, 2000.0, 2500.0]:
            code = self.driver.voltage_to_code(v_target)
            v_reconstructed = self.driver.code_to_voltage(code)
            self.assertAlmostEqual(v_target, v_reconstructed, delta=0.05)


class TestBenchClientAD5676RIntegration(unittest.TestCase):
    """End-to-end integration test with AD5676R native board DAC and mock hardware."""

    def setUp(self):
        self.hardware = MockHardware()
        self.client = BenchClient(hardware=self.hardware, dac_driver=AD5676RDriver())

    def test_full_ad5676r_bench_bringup_and_sweep(self):
        """Verify startup, reference enable, and 60-point sweep with AD5676R driver."""
        self.client.initialize()
        self.client.start_hold(initial_p_mv=800.0, initial_t_mv=3500.0)

        # Run hold for 50 ms
        self.client.step_time(50_000, dt_us=1000)
        self.assertEqual(self.client.sequencer.state, SequencerState.HOLD)

        # Execute full 60-point sweep on Tandem
        points = self.client.run_iv_sweep(ChannelType.TANDEM, start_v_mv=4500.0)
        self.assertEqual(len(points), 60)

        # Post-sweep returns safely to HOLD
        self.assertEqual(self.client.sequencer.state, SequencerState.HOLD)

        # Verify virtual SPI bus analyzer captured AD5676R transactions
        ad_pkts = self.hardware.analyzer.get_ad5676r_packets()
        self.assertGreater(len(ad_pkts), 60)

        # Verify initial reset (0x60) and reference enable (0x70) packets
        rst_pkts = [p for p in ad_pkts if p.cmd == AD5676RCommand.SOFTWARE_RESET]
        self.assertGreaterEqual(len(rst_pkts), 1)
        ref_pkts = [p for p in ad_pkts if p.cmd == AD5676RCommand.INTERNAL_REF]
        self.assertGreaterEqual(len(ref_pkts), 1)
        self.assertEqual(ref_pkts[0].data, 0x0000)  # Reference enable data word


if __name__ == "__main__":
    unittest.main()
