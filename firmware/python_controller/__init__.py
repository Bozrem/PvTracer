"""PvTracer Rev A Bench Controller Firmware and Python Client.

Provides:
- AD5676R SPI Driver: 24-bit serialization, setpoint generation, reference/gain control for Analog Devices octal 16-bit DAC.
- DAC8562 SPI Driver: 24-bit serialization, setpoint generation, reference/gain control.
- ADS8866 Dual SAR ADC Driver: simultaneous 16-bit deserialization and calibrated engineering conversion.
- GPIO Controller: TMUX1108 mux and TS5A3159 return switches with mutual exclusion.
- AcquisitionSequencer: MPPT active hold loop, ACQ-05 soft-ramp protocol, and 60-point IV curve sweep.
- SafetySupervisor: STATE-02 watchdog timer (250 ms), overcurrent trips (3.5 mA / 20 mA), and safe shutdown.
- MockHardware: Virtual SPI bus analyzer and hardware emulator.
"""

from .ad5676r import (
    AD5676RDriver,
    AD5676RCommand,
    AD5676RAddress,
    AD5676RPacket,
    AD5676RPowerMode,
)
from .dac8562 import DAC8562Driver, DAC8562Command, DAC8562Address, DAC8562Packet
from .ads8866 import ADS8866Driver, ADS8866Sample
from .gpio import GPIOController, MuxChannel
from .sequencer import AcquisitionSequencer, SequencerState, ChannelType
from .supervisor import SafetySupervisor, FaultCode
from .mock_hardware import MockHardware, MockSPIBusAnalyzer
from .bench_client import BenchClient

__all__ = [
    "AD5676RDriver",
    "AD5676RCommand",
    "AD5676RAddress",
    "AD5676RPacket",
    "AD5676RPowerMode",
    "DAC8562Driver",
    "DAC8562Command",
    "DAC8562Address",
    "DAC8562Packet",
    "ADS8866Driver",
    "ADS8866Sample",
    "GPIOController",
    "MuxChannel",
    "AcquisitionSequencer",
    "SequencerState",
    "ChannelType",
    "SafetySupervisor",
    "FaultCode",
    "MockHardware",
    "MockSPIBusAnalyzer",
    "BenchClient",
]
