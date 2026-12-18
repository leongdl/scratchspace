"""Renders one frame of a ROP in a Houdini scene. Run with `hython hython_render.py`.

Reads its settings from the environment:
  RENDER_HIP          the .hip to render (already a worker path)
  RENDER_ROP          the ROP to render, for example /out/mantra1
  RENDER_FRAME        the frame number
  RENDER_OUTPUT_DIR   the ROP's image goes here, keeping its file name
  PATH_MAPPING_RULES  the OpenJD rules file, or empty for none
  ALLOW_MISSING_INPUTS  1 renders even when an input is missing after mapping
HOUDINI_PATHMAP, set by the task from the same rules before hython starts,
maps anything opened at render time. This script also rewrites the scene's
file parameters with the rules, so the paths it prints are what renders.
"""
import os
import subprocess
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import apply_path_mapping  # noqa: E402

import hou  # noqa: E402

# The image parameter of each ROP type this script knows.
OUTPUT_PARMS = {"ifd": "vm_picture", "karma": "picture", "usdrender": "outputimage", "opengl": "picture"}


def render():
    hip = os.environ["RENDER_HIP"]
    rop_path = os.environ["RENDER_ROP"]
    frame = int(os.environ["RENDER_FRAME"])
    out_dir = os.environ["RENDER_OUTPUT_DIR"]
    rules = apply_path_mapping.load_rules(os.environ.get("PATH_MAPPING_RULES", ""))

    print("[render] Houdini {0}, scene {1}, {2}, frame {3}".format(
        hou.applicationVersionString(), hip, rop_path, frame))
    print("[license] category={0} apprentice={1} HOUDINI_PATHMAP={2}".format(
        hou.licenseCategory(), hou.isApprentice(), os.environ.get("HOUDINI_PATHMAP", "")))
    try:
        hou.hipFile.load(hip, suppress_save_prompt=True)
    except hou.LoadWarning as e:
        print("[render] load warning: {0}".format(e))

    missing = apply_path_mapping.apply_to_scene(rules)
    if missing and os.environ.get("ALLOW_MISSING_INPUTS") != "1":
        raise RuntimeError("{0} input file(s) missing after path mapping".format(missing))

    rop = hou.node(rop_path)
    if rop is None:
        raise RuntimeError("No ROP {0} in {1}".format(rop_path, hip))
    parm = rop.parm(OUTPUT_PARMS.get(rop.type().name().split("::")[0], "picture"))
    if parm is None:
        raise RuntimeError("Don't know the image parameter of {0} ({1})".format(rop_path, rop.type().name()))
    parm.set(os.path.join(out_dir, os.path.basename(parm.unexpandedString())))
    written = parm.evalAsStringAtFrame(frame)
    print("[render] {0} -> {1}".format(rop_path, written))
    sys.stdout.flush()

    rop.render(frame_range=(frame, frame), verbose=True, output_progress=True)
    errors = rop.errors()
    if errors:
        raise RuntimeError("{0}: {1}".format(rop_path, "; ".join(errors)))
    if not os.path.isfile(written):
        raise RuntimeError("{0} did not write {1}".format(rop_path, written))
    print("[render] wrote {0} ({1} bytes)".format(written, os.path.getsize(written)))
    _print_used_licenses()


def _print_used_licenses():
    """Prints what hserver says this hython (and the renderer) checked out."""
    try:
        out = subprocess.check_output(["hserver", "-l"], stderr=subprocess.STDOUT)
    except (OSError, subprocess.CalledProcessError) as e:
        print("[license] hserver -l failed: {0}".format(e))
        return
    lines = out.decode("utf-8", "replace").splitlines()
    for i, line in enumerate(lines):
        if line.startswith("Used Licenses"):
            for used in lines[i:]:
                if not used.strip():
                    break
                print("[license] {0}".format(used.rstrip()))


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
