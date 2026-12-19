"""Writes the sample Cinema 4D 2024 scene. Run with c4dpy:

    c4dpy make_scene.py TEXTURE.png IMAGE_OUTPUT_DIR SCENE.c4d

A sphere with a material whose color channel is a bitmap shader reading
TEXTURE.png by its absolute path, a floor, a camera and two lights,
rendered by the Standard renderer at 640x480 to PNG, frames 0-1, the sphere
turning 20 degrees between them. The render output path is
IMAGE_OUTPUT_DIR/cinema4d2024_standard_ (Commandline's -oimage overrides it).
"""
import math
import os
import sys

import c4d
from c4d import documents


def say(text):
    """Writes a line to file descriptor 1: c4dpy does not show print() output."""
    os.write(1, (text + "\n").encode("utf-8"))


def key(obj, param_id, component, frame, value, fps):
    """Adds a linear key for one component of a vector parameter."""
    desc = c4d.DescID(c4d.DescLevel(param_id, c4d.DTYPE_VECTOR, 0),
                      c4d.DescLevel(component, c4d.DTYPE_REAL, 0))
    track = obj.FindCTrack(desc)
    if track is None:
        track = c4d.CTrack(obj, desc)
        obj.InsertTrackSorted(track)
    curve = track.GetCurve()
    k = curve.AddKey(c4d.BaseTime(frame, fps))["key"]
    k.SetValue(curve, value)
    k.SetInterpolation(curve, c4d.CINTERPOLATION_LINEAR)


def material(doc, name, color=None, texture=None):
    mat = c4d.BaseMaterial(c4d.Mmaterial)
    mat.SetName(name)
    if color is not None:
        mat[c4d.MATERIAL_COLOR_COLOR] = color
    if texture is not None:
        shader = c4d.BaseShader(c4d.Xbitmap)
        shader[c4d.BITMAPSHADER_FILENAME] = texture
        mat.InsertShader(shader)
        mat[c4d.MATERIAL_COLOR_SHADER] = shader
    mat[c4d.MATERIAL_USE_REFLECTION] = False
    doc.InsertMaterial(mat)
    return mat


def assign(obj, mat, projection):
    tag = obj.MakeTag(c4d.Ttexture)
    tag[c4d.TEXTURETAG_MATERIAL] = mat
    tag[c4d.TEXTURETAG_PROJECTION] = projection
    return tag


def main(texture, image_dir, scene):
    doc = documents.BaseDocument()
    fps = 30
    doc.SetFps(fps)
    doc.SetMinTime(c4d.BaseTime(0, fps))
    doc.SetMaxTime(c4d.BaseTime(1, fps))

    checker = material(doc, "checker", texture=texture)
    grey = material(doc, "floor", color=c4d.Vector(0.55, 0.55, 0.6))

    sphere = c4d.BaseObject(c4d.Osphere)
    sphere.SetName("sphere")
    sphere[c4d.PRIM_SPHERE_RAD] = 100.0
    sphere[c4d.PRIM_SPHERE_SUB] = 48
    sphere.SetAbsPos(c4d.Vector(0, 100, 0))
    assign(sphere, checker, c4d.TEXTURETAG_PROJECTION_SPHERICAL)
    key(sphere, c4d.ID_BASEOBJECT_REL_ROTATION, c4d.VECTOR_X, 0, 0.0, fps)
    key(sphere, c4d.ID_BASEOBJECT_REL_ROTATION, c4d.VECTOR_X, 1, math.radians(20.0), fps)
    doc.InsertObject(sphere)

    floor = c4d.BaseObject(c4d.Oplane)
    floor.SetName("floor")
    floor[c4d.PRIM_PLANE_WIDTH] = 1200.0
    floor[c4d.PRIM_PLANE_HEIGHT] = 1200.0
    assign(floor, grey, c4d.TEXTURETAG_PROJECTION_UVW)
    doc.InsertObject(floor)

    key_light = c4d.BaseObject(c4d.Olight)
    key_light.SetName("key")
    key_light[c4d.LIGHT_TYPE] = c4d.LIGHT_TYPE_OMNI
    key_light[c4d.LIGHT_SHADOWTYPE] = c4d.LIGHT_SHADOWTYPE_AREA
    key_light[c4d.LIGHT_BRIGHTNESS] = 1.0
    key_light.SetAbsPos(c4d.Vector(-300, 450, -350))
    doc.InsertObject(key_light)

    fill = c4d.BaseObject(c4d.Olight)
    fill.SetName("fill")
    fill[c4d.LIGHT_TYPE] = c4d.LIGHT_TYPE_OMNI
    fill[c4d.LIGHT_BRIGHTNESS] = 0.35
    fill.SetAbsPos(c4d.Vector(400, 200, -200))
    doc.InsertObject(fill)

    cam = c4d.CameraObject()
    cam.SetName("render_cam")
    cam.SetAbsPos(c4d.Vector(0, 180, -520))
    cam.SetAbsRot(c4d.Vector(0, math.radians(-10.0), 0))
    doc.InsertObject(cam)
    bd = doc.GetRenderBaseDraw()
    if bd is not None:
        bd.SetSceneCamera(cam)
    else:
        say("[make_scene] no render BaseDraw; the camera is not the scene camera")

    rd = doc.GetActiveRenderData()
    rd[c4d.RDATA_RENDERENGINE] = c4d.RDATA_RENDERENGINE_STANDARD
    rd[c4d.RDATA_XRES] = 640.0
    rd[c4d.RDATA_YRES] = 480.0
    rd[c4d.RDATA_FRAMESEQUENCE] = c4d.RDATA_FRAMESEQUENCE_MANUAL
    rd[c4d.RDATA_FRAMEFROM] = c4d.BaseTime(0, fps)
    rd[c4d.RDATA_FRAMETO] = c4d.BaseTime(1, fps)
    rd[c4d.RDATA_SAVEIMAGE] = True
    rd[c4d.RDATA_FORMAT] = c4d.FILTER_PNG
    rd[c4d.RDATA_PATH] = os.path.join(image_dir, "cinema4d2024_standard_")
    rd[c4d.RDATA_ANTIALIASING] = c4d.RDATA_ANTIALIASING_GEOMETRY

    folder = os.path.dirname(os.path.abspath(scene))
    if not os.path.isdir(folder):
        os.makedirs(folder)
    ok = documents.SaveDocument(doc, scene, c4d.SAVEDOCUMENTFLAGS_DONTADDTORECENTLIST, c4d.FORMAT_C4DEXPORT)
    say("[make_scene] {0} {1} (texture {2}, output {3})".format(
        "wrote" if ok else "FAILED to write", scene, texture, rd[c4d.RDATA_PATH]))
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1], sys.argv[2], sys.argv[3]))
