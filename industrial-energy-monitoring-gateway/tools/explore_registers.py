"""
Explore how the sample register responses from the boilerplate should be decoded.

Each block of 12 registers is read as 6 pairs. For every pair we try several
interpretations and print them side by side, so the physically plausible one
(~230 V / ~50 Hz expected) can be identified.
"""
import struct

# Sample responses taken from the comments at the end of exporter-ecoadapt.py
BLOCKS = {
    352: [49709, 17262, 20887, 15905, 45177, 15748, 0, 0, 0, 0, 0, 0],
    388: [34030, 17262, 13400, 15907, 22707, 15748, 0, 0, 0, 0, 0, 0],
    424: [54339, 16973, 54339, 16973, 43051, 16949, 0, 0, 0, 0, 0, 0],
}


def float32(high, low):
    """Combine two 16-bit registers into a float32 (IEEE 754, big-endian)."""
    return struct.unpack(">f", struct.pack(">HH", high, low))[0]


for address, regs in BLOCKS.items():
    pairs = [(regs[i], regs[i + 1]) for i in range(0, len(regs), 2)]
    print(f"\nBlock {address}: {[hex(r) for r in regs]}")
    print("  float32, high word first :", ["%.4g" % float32(a, b) for a, b in pairs])
    print("  float32, low word first  :", ["%.4g" % float32(b, a) for a, b in pairs])
    print("  uint16 x 0.01            :", [round(r * 0.01, 2) for r in regs[:6]])
    print("  uint32, high word first  :", [(a << 16) | b for a, b in pairs])
