"""Adapts a .ass exported by MtoA 3.1 (Arnold 5.2) or 4.0 (Arnold 6) for kick from Arnold 7.

Arnold 7 removed the syncolor color manager that these MtoA releases export, and kick
stops at the parse error. This drops that node and the options reference to
it, so Arnold 7 uses its built-in OCIO config. That config's rendering space
is linear Rec.709, the same space the syncolor node declares ("scene-linear
Rec 709/sRGB"), so the colors match.

Usage: python3 upgrade_ass_for_arnold7.py IN.ass OUT.ass
"""
import re
import sys

SYNCOLOR_BLOCK = re.compile(r"^color_manager_syncolor\s*\{.*?^\}\s*\n", re.S | re.M)
OPTIONS_CM = re.compile(r"^(\s*)color_manager\s+\S+\s*\n", re.M)


def upgrade(text):
    names = re.findall(r"^color_manager_syncolor\s*\{\s*name\s+(\S+)", text, re.M)
    text, removed = SYNCOLOR_BLOCK.subn("", text)
    for name in names:
        text = re.sub(r"^\s*color_manager\s+\"?%s\"?\s*\n" % re.escape(name), "", text, flags=re.M)
    return text, removed


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    with open(argv[1]) as f:
        text, removed = upgrade(f.read())
    with open(argv[2], "w") as f:
        f.write(text)
    print("[upgrade-ass] {0} -> {1}: removed {2} color_manager_syncolor node(s)".format(argv[1], argv[2], removed))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
