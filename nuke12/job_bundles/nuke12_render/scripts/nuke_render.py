"""Renders one frame of a Nuke script. Run with `Nuke12.2 -t nuke_render.py`.

Reads its settings from the environment:
  RENDER_SCRIPT      the .nk to render (already a worker path)
  RENDER_FRAME       the frame number
  RENDER_OUTPUT_DIR  every Write node writes here, keeping its file name
Path mapping for the paths saved in the script is installed at startup by
nuke_startup/init.py. Nuke 12 runs this with its Python 2.7.
"""
from __future__ import print_function

import os
import sys
import traceback

import nuke


def _env(key):
    try:
        return nuke.env[key]
    except Exception:
        return None


def render():
    script = os.environ["RENDER_SCRIPT"]
    frame = int(os.environ["RENDER_FRAME"])
    out_dir = os.environ["RENDER_OUTPUT_DIR"]

    print("[render] Nuke {0}, Python {1}, script {2}, frame {3}".format(
        nuke.NUKE_VERSION_STRING, sys.version.split()[0], script, frame))
    # Nuke prints nothing on a successful checkout, so record the mode it got.
    # (nuke.licenseInfo() opens a Qt WebEngine view, which fails headless.)
    print("[license] nukex={0} nc={1} ple={2} indie={3}".format(
        _env("nukex"), _env("nc"), _env("ple"), _env("indie")))
    nuke.scriptOpen(script)
    nuke.frame(frame)

    for node in nuke.allNodes(recurseGroups=True):
        knob = node.knob("file")
        if knob is None or node.Class().startswith("Write"):
            continue
        resolved = nuke.filename(node, nuke.REPLACE)
        print("[render] {0} {1}: saved {2!r}, resolved {3!r} ({4})".format(
            node.Class(), node.name(), knob.value(), resolved,
            "found" if resolved and os.path.exists(resolved) else "MISSING"))

    writes = [n for n in nuke.allNodes(recurseGroups=True)
              if n.Class() == "Write" and not n["disable"].value()]
    if not writes:
        raise RuntimeError("No enabled Write node in " + script)
    for w in writes:
        w["file"].setValue(os.path.join(out_dir, os.path.basename(w["file"].value())))
        print("[render] {0} -> {1}".format(w.name(), w["file"].value()))
        sys.stdout.flush()
        nuke.execute(w, frame, frame, 1)
        written = nuke.filename(w, nuke.REPLACE)
        if not os.path.isfile(written):
            raise RuntimeError("{0} did not write {1}".format(w.name(), written))
        print("[render] wrote {0} ({1} bytes)".format(written, os.path.getsize(written)))


# Exit with an explicit status so a failed render fails the task.
try:
    render()
    status = 0
except Exception:
    traceback.print_exc()
    status = 1
sys.stdout.flush()
sys.stderr.flush()
os._exit(status)
