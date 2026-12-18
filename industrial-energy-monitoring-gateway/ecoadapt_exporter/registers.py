"""
Power-Elec 6 Modbus register map and decoding.

Source: EcoAdapt "Integration Manual Power-Elec 6" (05-2019), section 3.

This module only contains facts about the device and pure functions: no
network access. Keeping "what the registers mean" separate from "how they are
fetched" makes it testable with the synthetic test vectors.
"""
import struct
from typing import List, Sequence

# Hardware layout (section 3.4B): 6 connectors x 3 channels = 18 channels
NUM_CONNECTORS = 6
CHANNELS_PER_CONNECTOR = 3

# General information (section 3.4A)
REG_SOFTWARE_VERSION = 0  # 1 word: major version (MSB), minor version (LSB)
REG_TABLE_VERSION = 1  # 1 word
REG_MAC_ADDRESS = 2  # 3 words, most significant word first

# The per-circuit map below is only valid for Modbus table version 2
# (version 2 is not backward compatible with version 1 for circuit data).
SUPPORTED_TABLE_VERSION = 2

# Per-circuit information (section 3.4B): first register of each range
REG_CIRCUIT_CONFIG = 8  # enum, 1 word per channel
REG_RMS_VOLTAGE = 352  # float32 [V], 2 words per channel
REG_FREQUENCY = 424  # float32 [Hz], 2 words per channel

WORDS_ENUM = 1
WORDS_FLOAT32 = 2

CIRCUIT_MODES = {
    0: "disabled",
    1: "single phase",
    2: "three-phase with neutral",
    3: "balanced three-phase with neutral",
    4: "three-phase without neutral",
    5: "balanced three-phase without neutral",
    6: "three-phase with voltage transformer",
}


def register_address(range_start: int, connector: int, channel: int,
                     words_per_channel: int) -> int:
    """Address of a channel's value inside a range (manual, section 3.4B):
    start + ((n - 1) * 3 + m - 1) * wpc
    """
    index = (connector - 1) * CHANNELS_PER_CONNECTOR + (channel - 1)
    return range_start + index * words_per_channel


def decode_float32(regs: Sequence[int]) -> float:
    """Decode a float32 stored in 2 registers, least significant word first
    (manual, section 3.2). Each register itself is big-endian.
    """
    if len(regs) != 2:
        raise ValueError(f"float32 needs exactly 2 registers, got {len(regs)}")
    low, high = regs
    return struct.unpack(">f", struct.pack(">HH", high, low))[0]


def encode_float32(value: float) -> List[int]:
    """Inverse of decode_float32 (used by the simulator): [low word, high word]."""
    high, low = struct.unpack(">HH", struct.pack(">f", value))
    return [low, high]


def decode_software_version(reg: int) -> str:
    """0x0202 -> '2.2' (major in the high byte, minor in the low byte)."""
    return f"{reg >> 8}.{reg & 0xFF}"


def decode_mac_address(regs: Sequence[int]) -> str:
    """3 registers, most significant word first -> 'AA:BB:CC:DD:EE:FF'.
    Note: the opposite word order of the float32 values.
    """
    if len(regs) != 3:
        raise ValueError(f"MAC address needs exactly 3 registers, got {len(regs)}")
    raw = struct.pack(">HHH", *regs)
    return ":".join(f"{b:02X}" for b in raw)


def decode_circuit_mode(reg: int) -> str:
    return CIRCUIT_MODES.get(reg, f"unknown ({reg})")
