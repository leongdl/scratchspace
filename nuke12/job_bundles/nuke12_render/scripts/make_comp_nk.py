"""Writes the sample project: a checker texture and a Nuke 12 script that reads it.

    make_comp_nk.py PROJECT_DIR OUTPUT_DIR

  PROJECT_DIR/textures/checker.png   512x512 checker, written with the standard library
  PROJECT_DIR/comp.nk                Read -> Reformat -> Transform -> Grade -> Write, frames 1-2

The script stores absolute paths, as an artist's does: the Read points at
PROJECT_DIR/textures/checker.png and the Write at OUTPUT_DIR, so a farm
render only finds the texture through path mapping.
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


NK = """#! /usr/local/Nuke12.2v9/libnuke-12.2.9.so -nx
version 12.2 v9
Root {{
 inputs 0
 name {nk}
 frame 1
 first_frame 1
 last_frame 2
 format "640 480 0 0 640 480 1 PC_Video"
}}
Read {{
 inputs 0
 file_type png
 file {texture}
 format "512 512 0 0 512 512 1 square_512"
 origset true
 name Read1
}}
Reformat {{
 format "640 480 0 0 640 480 1 PC_Video"
 resize fit
 name Reformat1
}}
Transform {{
 rotate {{{{curve x1 0 x2 20}}}}
 scale 0.8
 center {{320 240}}
 name Transform1
}}
Grade {{
 white {{1.1 1.0 0.9 1}}
 gamma 0.9
 name Grade1
}}
Write {{
 file {output}/nuke12_comp.####.png
 file_type png
 create_directories true
 name Write1
}}
"""


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    project = os.path.abspath(argv[1])
    output = os.path.abspath(argv[2])
    textures = os.path.join(project, "textures")
    if not os.path.isdir(textures):
        os.makedirs(textures)
    texture = os.path.join(textures, "checker.png")
    write_checker_png(texture)
    nk = os.path.join(project, "comp.nk")
    with open(nk, "w") as f:
        f.write(NK.format(nk=nk, texture=texture, output=output))
    print("wrote {0} and {1}".format(nk, texture))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
