"""Builds teapot.ma: the Utah teapot with a checker-textured aiStandardSurface.

Run in Maya 2023's mayapy:
    mayapy make_teapot_scene.py <teapot.obj> <checker.png> <out.ma>

The texture path is stored as an absolute path, the way artists' scenes
usually are, so the farm render exercises path mapping.
"""
from __future__ import print_function

import struct
import sys
import zlib

import maya.standalone

maya.standalone.initialize(name="python")
import maya.cmds as cmds  # noqa: E402


def write_checker_png(path, size=512, squares=8):
    """Writes an RGB checkerboard PNG with only the standard library."""
    step = size // squares
    rows = []
    for y in range(size):
        row = bytearray([0])  # filter type None
        for x in range(size):
            light = ((x // step) + (y // step)) % 2 == 0
            row.extend((230, 120, 40) if light else (30, 30, 35))
        rows.append(bytes(row))

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)))
        f.write(chunk(b"IDAT", zlib.compress(b"".join(rows), 9)))
        f.write(chunk(b"IEND", b""))


def main(obj_path, texture_path, out_path, shader_type="aiStandardSurface"):
    write_checker_png(texture_path)
    cmds.file(new=True, force=True)
    cmds.loadPlugin("objExport", quiet=True)
    cmds.loadPlugin("mtoa", quiet=True)

    before = set(cmds.ls(type="transform"))
    cmds.file(obj_path, i=True, type="OBJ", options="mo=0", ignoreVersion=True)
    teapot = [t for t in cmds.ls(type="transform") if t not in before][0]
    teapot = cmds.rename(teapot, "teapot")
    cmds.polySoftEdge(teapot, angle=60, constructionHistory=False)
    cmds.polyAutoProjection(teapot, constructionHistory=False)

    shader = cmds.shadingNode(shader_type, asShader=True, name="teapotMtl")
    if shader_type == "aiStandardSurface":
        cmds.setAttr(shader + ".specular", 0.6)
        cmds.setAttr(shader + ".specularRoughness", 0.25)
    sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="teapotSG")
    cmds.connectAttr(shader + ".outColor", sg + ".surfaceShader")
    tex = cmds.shadingNode("file", asTexture=True, name="checkerTex")
    cmds.setAttr(tex + ".fileTextureName", texture_path, type="string")
    cmds.connectAttr(tex + ".outColor", shader + (".baseColor" if shader_type == "aiStandardSurface" else ".color"))
    cmds.sets(teapot, edit=True, forceElement=sg)

    ground = cmds.polyPlane(name="ground", width=40, height=40)[0]
    ground_mtl = cmds.shadingNode(shader_type, asShader=True, name="groundMtl")
    cmds.setAttr(ground_mtl + (".baseColor" if shader_type == "aiStandardSurface" else ".color"),
                 0.5, 0.5, 0.55, type="double3")
    ground_sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="groundSG")
    cmds.connectAttr(ground_mtl + ".outColor", ground_sg + ".surfaceShader")
    cmds.sets(ground, edit=True, forceElement=ground_sg)

    if shader_type == "aiStandardSurface":
        # Arnold uses physical light falloff, so light with Arnold lights.
        sky = cmds.shadingNode("aiSkyDomeLight", asLight=True, name="sky")
        cmds.setAttr(sky + ".intensity", 0.6)
        key = cmds.shadingNode("aiAreaLight", asLight=True, name="key")
        cmds.setAttr(key + ".translate", 6, 8, 6, type="double3")
        cmds.setAttr(key + ".rotate", -45, 45, 0, type="double3")
        cmds.setAttr(key + ".scale", 4, 4, 4, type="double3")
        cmds.setAttr(key + ".intensity", 8)
        cmds.setAttr(key + ".aiExposure", 4)
    else:
        # Maya Software: lights without decay.
        cmds.ambientLight(intensity=0.35, name="fill")
        key = cmds.directionalLight(intensity=1.1, name="key")
        cmds.setAttr(cmds.listRelatives(key, parent=True)[0] + ".rotate", -45, 45, 0, type="double3")
        cmds.setAttr(key + ".useDepthMapShadows", 1)

    cam = cmds.rename(cmds.camera()[0], "renderCam")
    cmds.setAttr(cam + ".translate", 7.5, 4.8, 7.5, type="double3")
    cmds.setAttr(cam + ".rotate", -22, 45, 0, type="double3")
    if shader_type == "aiStandardSurface":
        import mtoa.core
        mtoa.core.createOptions()
        cmds.setAttr("defaultRenderGlobals.currentRenderer", "arnold", type="string")
        cmds.setAttr("defaultArnoldRenderOptions.AASamples", 4)
        # Saved in the scene for renders that don't set them, such as the
        # Deadline 10 MayaBatch job: no .tx next to read-only textures, PNG
        # output, and a failed task rather than a watermarked image when
        # Arnold gets no license.
        cmds.setAttr("defaultArnoldRenderOptions.autotx", 0)
        cmds.setAttr("defaultArnoldRenderOptions.abortOnLicenseFail", 1)
        cmds.setAttr("defaultArnoldDriver.aiTranslator", "png", type="string")
    else:
        cmds.setAttr("defaultRenderGlobals.currentRenderer", "mayaSoftware", type="string")
        cmds.setAttr("defaultRenderQuality.edgeAntiAliasing", 0)  # highest quality preset

    cmds.file(rename=out_path)
    cmds.file(save=True, type="mayaAscii")
    print("Saved " + out_path)


if __name__ == "__main__":
    # make_teapot_scene.py OBJ PNG OUT.ma [aiStandardSurface|lambert]
    main(sys.argv[1], sys.argv[2], sys.argv[3], *sys.argv[4:5])
    maya.standalone.uninitialize()
