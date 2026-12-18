"""Builds the sample Houdini 18.5 scene and saves it. Run with hython:

    hython make_scene.py TEXTURE OUTPUT_DIR SCENE.hip

  /obj/sphere     a polygon sphere turning 0-20 degrees over frames 1-2
  /obj/floor      a grid under it
  /mat/checker    a Principled Shader whose base color reads TEXTURE
  /obj/cam1       a camera, /obj/key and /obj/fill two lights
  /out/mantra1    Mantra, 640x480, writes OUTPUT_DIR/houdini18_mantra.$F4.png
  /out/karma1     Karma (beta in 18.5): a USD Render ROP on /stage/karma_settings,
                  which imports /obj; 640x480, writes OUTPUT_DIR/houdini18_karma.$F4.png

The texture and output paths are saved as absolute paths, as an artist's
scene saves them, so a farm render only finds the texture through path
mapping. The texture file doesn't need to exist on the machine that runs
this script. hython checks out a Houdini license to run.
"""
import os
import sys

import hou


def build(texture, output_dir):
    hou.hipFile.clear(suppress_save_prompt=True)
    hou.playbar.setFrameRange(1, 2)
    hou.setFrame(1)

    mat = hou.node("/mat").createNode("principledshader::2.0", "checker")
    mat.parm("basecolor_useTexture").set(1)
    mat.parm("basecolor_texture").set(texture)
    mat.parm("rough").set(0.4)

    obj = hou.node("/obj")
    sphere = obj.createNode("geo", "sphere")
    s = sphere.createNode("sphere")
    s.parm("type").set("poly")
    s.parm("freq").set(12)
    uv = sphere.createNode("uvproject")
    uv.setInput(0, s)
    uv.parm("projtype").set(1)  # polar, so the checker wraps the sphere
    uv.setDisplayFlag(True)
    uv.setRenderFlag(True)
    sphere.parm("shop_materialpath").set(mat.path())
    sphere.parm("ty").set(1)
    sphere.parm("ry").setExpression("($F - 1) * 20")

    floor = obj.createNode("geo", "floor")
    g = floor.createNode("grid")
    g.parm("sizex").set(8)
    g.parm("sizey").set(8)
    g.setDisplayFlag(True)
    g.setRenderFlag(True)

    cam = obj.createNode("cam", "cam1")
    cam.parm("resx").set(640)
    cam.parm("resy").set(480)
    cam.parmTuple("t").set((0, 2.2, 6))
    cam.parmTuple("r").set((-12, 0, 0))

    key = obj.createNode("hlight::2.0", "key")
    key.parmTuple("t").set((4, 6, 4))
    key.parmTuple("r").set((-45, 45, 0))
    key.parm("light_intensity").set(1.2)
    fill = obj.createNode("envlight", "fill")
    fill.parm("light_intensity").set(0.4)
    obj.layoutChildren()

    out = hou.node("/out")
    mantra = out.createNode("ifd", "mantra1")
    mantra.parm("trange").set(1)  # render the frame range
    for name, value in (("f1", 1), ("f2", 2), ("f3", 1)):
        mantra.parm(name).deleteAllKeyframes()
        mantra.parm(name).set(value)
    mantra.parm("camera").set(cam.path())
    mantra.parm("vm_picture").set(os.path.join(output_dir, "houdini18_mantra.$F4.png"))
    mantra.parm("vm_samplesx").set(2)
    mantra.parm("vm_samplesy").set(2)

    # Houdini 18.5 has no Karma ROP in /out (it came in 19.0); Karma (beta in
    # 18.5) renders a LOP stage. /stage/import_obj brings /obj into USD,
    # /stage/karma_settings adds Karma's render settings, and /out/karma1, a
    # USD Render ROP, renders that stage. Optional: the scene is still written
    # without it.
    try:
        _karma_lops(out, output_dir)
    except Exception as e:  # optional, and Karma is beta in 18.5
        print("[make_scene] no Karma ROP: {0}".format(e))
    out.layoutChildren()


def _karma_lops(out, output_dir):
    picture = os.path.join(output_dir, "houdini18_karma.$F4.png")
    stage = hou.node("/stage")
    imp = stage.createNode("sceneimport", "import_obj")
    # 18.5's Scene Import LOP imports nothing until Objects is set.
    imp.parm("objects").set("*")
    settings = stage.createNode("karma", "karma_settings")
    settings.setInput(0, imp)
    settings.setDisplayFlag(True)
    stage.layoutChildren()

    # The camera's USD path depends on sceneimport's hierarchy settings; read it.
    cameras = [p.GetPath().pathString for p in imp.stage().Traverse() if p.GetTypeName() == "Camera"]
    if not cameras:
        raise RuntimeError("/stage/import_obj imported no camera")
    print("[make_scene] Karma camera {0}".format(cameras[0]))
    _set(settings, "camera", cameras[0])
    _set(settings, "resolutionx", 640)
    _set(settings, "resolutiony", 480)
    _set(settings, "picture", picture)

    rop = out.createNode("usdrender", "karma1")
    _set(rop, "loppath", settings.path())
    _set(rop, "trange", 1)
    _set(rop, "f1", 1)
    _set(rop, "f2", 2)
    _set(rop, "outputimage", picture)


def _set(node, name, value):
    parm = node.parm(name)
    if parm is None:
        print("[make_scene] {0} has no parameter {1}".format(node.path(), name))
        return
    parm.set(value)


def main(argv):
    if len(argv) != 4:
        print(__doc__)
        return 2
    texture, output_dir, scene = (os.path.abspath(a) for a in argv[1:])
    build(texture, output_dir)
    folder = os.path.dirname(scene)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    hou.hipFile.save(scene)
    print("wrote {0} (texture {1}, output {2})".format(scene, texture, output_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
