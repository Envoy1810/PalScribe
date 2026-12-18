"""Read Palworld .sav containers (PlM = Oodle, PlZ = zlib) into raw GVAS bytes.

Read-only: PalScribe never writes save files.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import ooz


class SaveFormatError(ValueError):
    pass


def decompress_sav(data: bytes) -> bytes:
    """Return the uncompressed GVAS payload of a .sav file."""
    if len(data) < 12:
        raise SaveFormatError("file too short")
    uncompressed_len, compressed_len = struct.unpack_from("<II", data, 0)
    magic = data[8:11]
    save_type = data[11]
    body = data[12:]

    if magic == b"PlM":
        out = ooz.decompress(body[:compressed_len], uncompressed_len)
    elif magic == b"PlZ":
        if save_type == 0x30:
            out = body
        elif save_type == 0x31:
            out = zlib.decompress(body)
        elif save_type == 0x32:
            out = zlib.decompress(zlib.decompress(body))
        else:
            raise SaveFormatError(f"unknown PlZ save type 0x{save_type:02x}")
    else:
        raise SaveFormatError(f"unknown magic {magic!r}")

    if len(out) != uncompressed_len:
        raise SaveFormatError(f"size mismatch: got {len(out)}, header says {uncompressed_len}")
    return out


def read_sav(path: str | Path) -> bytes:
    return decompress_sav(Path(path).read_bytes())
