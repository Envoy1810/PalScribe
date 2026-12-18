"""Draws packaging/palscribe.ico (a teal egg on a dark tile) with no image libraries."""

import struct
import zlib
from pathlib import Path


def png(size: int) -> bytes:
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            u, v = (x + 0.5) / size, (y + 0.5) / size
            # rounded dark tile
            r = 0.2
            dx, dy = max(r - u, 0, u - (1 - r)), max(r - v, 0, v - (1 - r))
            inside_tile = dx * dx + dy * dy <= r * r
            # egg: an ellipse, narrower at the top
            ex, ey = (u - 0.5), (v - 0.54)
            w = 0.27 * (1 - 0.18 * (ey < 0) * (-ey / 0.34))
            egg = (ex / w) ** 2 + (ey / 0.34) ** 2 <= 1
            band = egg and 0.56 < v < 0.64  # a darker stripe across the egg
            spot = egg and (u - 0.42) ** 2 + (v - 0.40) ** 2 < 0.004  # highlight
            if spot:
                c = (220, 255, 245, 255)
            elif band:
                c = (14, 120, 104, 255)
            elif egg:
                c = (45, 212, 180, 255)
            elif inside_tile:
                c = (17, 24, 33, 255)
            else:
                c = (0, 0, 0, 0)
            row += bytes(c)
        rows.append(bytes(row))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b"")


sizes = [16, 32, 48, 256]
images = [png(s) for s in sizes]
header = struct.pack("<HHH", 0, 1, len(sizes))
offset = 6 + 16 * len(sizes)
entries = b""
for s, img in zip(sizes, images):
    entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(img), offset)
    offset += len(img)
out = Path(__file__).with_name("palscribe.ico")
out.write_bytes(header + entries + b"".join(images))
print("wrote", out, out.stat().st_size, "bytes")
