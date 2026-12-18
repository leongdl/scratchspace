"""Writes the sample texture: a 512x512 checker PNG, with the standard library only.

    make_texture.py TEXTURE.png
"""
import os
import struct
import sys
import zlib


def write_checker_png(path, size=512, squares=8):
    """A colored checker: orange and teal squares with a gradient, no third-party modules."""
    rows = []
    step = size // squares
    for y in range(size):
        row = bytearray([0])  # PNG filter type 0 for each scanline
        for x in range(size):
            on = ((x // step) + (y // step)) % 2 == 0
            g = 64 + (128 * y) // size
            row += bytes((235, g, 40)) if on else bytes((30, 140 + g // 2, 160))
        rows.append(bytes(row))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    folder = os.path.dirname(os.path.abspath(sys.argv[1]))
    if not os.path.isdir(folder):
        os.makedirs(folder)
    write_checker_png(sys.argv[1])
    print("wrote {0}".format(sys.argv[1]))
