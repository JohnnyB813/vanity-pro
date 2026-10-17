"""Generate the repo-native Vanity Pro icon as an uncompressed Windows ICO."""
from pathlib import Path
import struct

size = 64
pixels = bytearray()
for y in range(size - 1, -1, -1):
    for x in range(size):
        v = 14 < y < 51 and (abs(x - (18 + (y - 14) // 3)) < 5 or abs(x - (46 - (y - 14) // 3)) < 5)
        r, g, b, a = (224, 255, 246, 255) if v else ((20, 150, 154, 255) if 6 <= x < 58 and 6 <= y < 58 else (0, 0, 0, 0))
        pixels.extend((b, g, r, a))
mask = bytes(((size + 31) // 32) * 4 * size)
dib = struct.pack('<IIIHHIIIIII', 40, size, size * 2, 1, 32, 0, len(pixels), 0, 0, 0, 0) + pixels + mask
ico = struct.pack('<HHH', 0, 1, 1) + struct.pack('<BBBBHHII', size, size, 0, 0, 1, 32, len(dib), 22) + dib
out = Path(__file__).resolve().parents[1] / 'assets/vanity.ico'
out.parent.mkdir(exist_ok=True)
out.write_bytes(ico)
