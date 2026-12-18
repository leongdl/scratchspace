"""Builds the sample Houdini 19.0 scene and saves it. Run with hython:

    hython make_scene.py TEXTURE OUTPUT_DIR SCENE.hip

  /obj/sphere     a polygon sphere turning 0-20 degrees over frames 1-2
  /obj/floor      a grid under it
  /mat/checker    a Principled Shader whose base color reads TEXTURE
  /obj/cam1       a camera, /obj/key and /obj/fill two lights
  /out/mantra1    Mantra, 640x480, writes OUTPUT_DIR/houdini19_mantra.$F4.png
  /out/karma1     Karma CPU (the ROP imports /obj into USD itself), 640x480,
                  writes OUTPUT_DIR/houdini19_karma.$F4.png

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
    mantra.parm("vm_picture").set(os.path.join(output_dir, "houdini19_mantra.$F4.png"))
    mantra.parm("vm_samplesx").set(2)
    mantra.parm("vm_samplesy").set(2)

    # The Karma ROP in /out imports /obj into USD itself and renders it with
    # Karma CPU. It is optional: the scene is still written without it.
    try:
        karma = out.createNode("karma", "karma1")
        _set(karma, "trange", 1)
        _set(karma, "f1", 1)
        _set(karma, "f2", 2)
        _set(karma, "camera", "/obj/cam1")
        if karma.parmTuple("resolution") is not None:
            karma.parmTuple("resolution").set((640, 480))
        _set(karma, "picture", os.path.join(output_dir, "houdini19_karma.$F4.png"))
    except hou.Error as e:
        print("[make_scene] no Karma ROP: {0}".format(e))
    out.layoutChildren()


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
