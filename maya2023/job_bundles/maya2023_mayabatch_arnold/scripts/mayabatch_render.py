"""Renders one frame with Arnold inside `maya -batch`, or exports it to .ass.

Run with (Maya 2023 runs Python 3, which has no execfile):
    maya -batch -command 'python("exec(open(\\"<this file>\\").read())")'

Inputs come from environment variables, because `maya -batch -command` takes
no script arguments:
    RENDER_MODE             render (default) or export
    RENDER_SCENE            scene file, as saved on the submitting machine
    RENDER_FRAME            frame number
    RENDER_OUTPUT_DIR       directory for the rendered images
    RENDER_CAMERA           camera to render (default renderCam)
    RENDER_WIDTH, RENDER_HEIGHT
    PATH_MAPPING_RULES      {{Session.PathMappingRulesFile}}, may be empty
    ABORT_ON_LICENSE_FAIL   1 (default) fails the render when Arnold gets no
                            license, instead of writing a watermarked image
"""
from __future__ import print_function

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals()
                else os.environ["RENDER_SCRIPTS_DIR"])

import maya.cmds as cmds
import maya.mel as mel

import apply_path_mapping

# stdout is a pipe under docker exec, so Python buffers it, and Maya 2023 exits
# a batch session without flushing that buffer. Line buffering keeps the
# [render] and [path-mapping] lines in the task log.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)


def export_ass(output_dir, frame, camera):
    """Exports the frame to <output_dir>/ass/teapot.<frame>.ass for kick.

    The scene was opened without dirmap, so the .ass keeps the paths as saved
    on the submitting machine. The render step runs in another session, with
    other session paths, and maps them with its own rules through ARNOLD_PATHMAP.
    """
    import maya.cmds as cmds

    ass_dir = os.path.join(output_dir, "ass")
    if not os.path.isdir(ass_dir):
        os.makedirs(ass_dir)
    cmds.setAttr("defaultRenderGlobals.imageFilePrefix", "teapot", type="string")
    cmds.arnoldExportAss(filename=os.path.join(ass_dir, "teapot.ass"), camera=camera,
                         startFrame=frame, endFrame=frame, frameStep=1)
    written = sorted(f for f in os.listdir(ass_dir) if f.endswith(".ass"))
    if not written:
        raise RuntimeError("arnoldExportAss wrote nothing to " + ass_dir)
    print("[export] wrote " + ", ".join(os.path.join(ass_dir, f) for f in written))


def main():
    rules = apply_path_mapping.load_rules(os.environ.get("PATH_MAPPING_RULES", ""))
    exporting = os.environ.get("RENDER_MODE", "render") == "export"
    # dirmap must be enabled before the scene loads so file nodes resolve to
    # the worker's copies as they are read. An export leaves it off: MtoA
    # writes resolved paths, and the .ass must keep the paths as saved so the
    # render step, in another session, can map them with its own rules.
    if not exporting:
        apply_path_mapping.apply_dirmap(rules)

    scene = apply_path_mapping.map_path(os.environ["RENDER_SCENE"], rules)
    output_dir = apply_path_mapping.map_path(os.environ["RENDER_OUTPUT_DIR"], rules)
    frame = int(os.environ["RENDER_FRAME"])
    camera = os.environ.get("RENDER_CAMERA", "renderCam")

    print("[render] opening " + scene)
    cmds.file(scene, open=True, force=True)
    missing = apply_path_mapping.report_file_paths()
    if missing:
        print("[render] WARNING: {0} file texture(s) not found".format(missing))

    cmds.loadPlugin("mtoa", quiet=True)
    cmds.setAttr("defaultRenderGlobals.currentRenderer", "arnold", type="string")
    # Auto-tx writes .tx files next to the source textures, which are read-only
    # or session-scoped on a worker. Arnold reads the PNG directly instead.
    cmds.setAttr("defaultArnoldRenderOptions.autotx", 0)
    # Info-level Arnold log on stdout, so licensing and render stats land in the task log.
    cmds.setAttr("defaultArnoldRenderOptions.log_to_console", 1)
    cmds.setAttr("defaultArnoldRenderOptions.log_verbosity", 2)
    cmds.setAttr("defaultArnoldRenderOptions.abortOnLicenseFail",
                 int(os.environ.get("ABORT_ON_LICENSE_FAIL", "1") != "0"))
    cmds.setAttr("defaultArnoldDriver.aiTranslator", "png", type="string")
    cmds.setAttr("defaultRenderGlobals.animation", 1)
    cmds.setAttr("defaultRenderGlobals.putFrameBeforeExt", 1)
    cmds.setAttr("defaultRenderGlobals.extensionPadding", 4)
    cmds.setAttr("defaultRenderGlobals.startFrame", frame)
    cmds.setAttr("defaultRenderGlobals.endFrame", frame)
    cmds.setAttr("defaultResolution.width", int(os.environ.get("RENDER_WIDTH", "640")))
    cmds.setAttr("defaultResolution.height", int(os.environ.get("RENDER_HEIGHT", "480")))
    cameras = {cmds.listRelatives(c, parent=True)[0]: c for c in cmds.ls(type="camera")}
    if camera not in cameras:
        raise RuntimeError("Camera {0} not in scene; cameras: {1}".format(camera, sorted(cameras)))
    for transform, shape in cameras.items():
        cmds.setAttr(shape + ".renderable", transform == camera)

    if not os.path.isdir(output_dir):
        os.makedirs(output_dir)
    cmds.workspace(fileRule=["images", output_dir])

    if exporting:
        export_ass(output_dir, frame, camera)
        return

    cmds.setAttr("defaultRenderGlobals.imageFilePrefix", os.path.join(output_dir, "teapot"), type="string")

    print("[render] frame {0}, camera {1} -> {2}".format(frame, camera, output_dir))
    # The entry point `Render -r arnold` uses (see MtoA's arnoldRenderer.xml):
    # renders the frame range in defaultRenderGlobals to imageFilePrefix.
    mel.eval('mayaBatchRenderProcedure(0, "", "", "arnold", "")')

    images = [f for f in os.listdir(output_dir) if f.endswith(".png")]
    if not images:
        raise RuntimeError("Arnold wrote no image to " + output_dir)
    print("[render] wrote " + ", ".join(sorted(images)))


try:
    main()
except Exception:
    import traceback
    # stdout: stderr is block-buffered on a pipe and os._exit doesn't flush it.
    traceback.print_exc(file=sys.stdout)
    sys.stdout.flush()
    # maya -batch exits 0 after an exception in -command; force a failure.
    os._exit(1)
