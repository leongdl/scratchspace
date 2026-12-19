"""Apply Open Job Description path mapping rules to a Cinema 4D scene.

When a job runs on a worker, the paths saved in a Cinema 4D scene (bitmap
textures, caches, references) point at the submitting workstation. Deadline
Cloud writes the rules for translating them to a JSON file and passes its
location to the job as ``{{Session.PathMappingRulesFile}}``:

    {
      "version": "pathmapping-1.0",
      "path_mapping_rules": [
        {"source_path_format": "POSIX",
         "source_path": "/home/artist/project",
         "destination_path": "/sessions/session-1234/assetroot-abcd"}
      ]
    }

A session with no rules gets ``{}``.

Commandline has no option that rewrites a scene's paths, so the sample does
it in c4dpy before the render:

- ``apply_to_document(doc, rules)`` rewrites every asset path of a loaded
  document (``c4d.documents.GetAllAssetsNew``: bitmap shaders, caches,
  references) with the rules and prints each one with whether the mapped
  file exists. Requires c4d (c4dpy).
- ``rewrite(rules, scene, out)`` (command line ``c4dpy apply_path_mapping.py
  rewrite RULES SCENE.c4d OUT.c4d``) loads a scene, maps it and saves the
  mapped copy that Commandline then renders. Fails on a missing input.
- ``map_path(path, rules)`` maps one path you handle yourself.
- ``check_c4d(rules, scene)`` (command line ``python3 apply_path_mapping.py
  check RULES SCENE.c4d``) lists the absolute file paths saved in a .c4d with
  their mapped paths and whether they exist, without Cinema 4D (no license).

Works with c4dpy's Python 3.9 and with any Python 3.6 or later.
"""
from __future__ import print_function

import json
import os
import re
import sys


def load_rules(rules_file):
    """Returns the rules as (source, destination, is_windows) tuples, longest source first.

    Longest first, so a rule for /proj/shots wins over one for /proj.
    """
    if not rules_file or not os.path.isfile(rules_file):
        _say("[path-mapping] no rules file ({0}); paths are used as saved".format(rules_file))
        return []
    with open(rules_file) as f:
        data = json.load(f)
    if not data.get("path_mapping_rules"):
        _say("[path-mapping] no rules in {0}; paths are used as saved".format(rules_file))
        return []
    version = data.get("version")
    if version != "pathmapping-1.0":
        raise ValueError("Unsupported path mapping rules version: {0}".format(version))
    rules = []
    for rule in data["path_mapping_rules"]:
        is_windows = rule.get("source_path_format", "POSIX").upper() == "WINDOWS"
        source = rule["source_path"]
        if is_windows:
            source = source.replace("\\", "/")
        source = source.rstrip("/")
        if not source or (is_windows and len(source) == 2 and source[1] == ":"):
            # Job attachments make "/" (or a drive) the root when the job's paths
            # share no folder below it. Mapping the root would rewrite every
            # absolute path, Cinema 4D's own install included, so refuse it.
            raise ValueError(
                "Path mapping rule {0!r} -> {1!r} maps the file system root. Keep the "
                "scene, the project and the output directory under one folder so job "
                "attachments map that folder instead.".format(rule["source_path"], rule["destination_path"]))
        rules.append((source, rule["destination_path"].rstrip("/"), is_windows))
    rules.sort(key=lambda r: len(r[0]), reverse=True)
    return rules


def map_path(path, rules):
    """Maps one path with the first matching rule. Unmatched paths are returned unchanged.

    A rule matches whole path components only: /proj does not match /project.
    Windows sources match case-insensitively and with either slash.
    """
    if not path:
        return path
    for source, destination, is_windows in rules:
        candidate = path.replace("\\", "/") if is_windows else path
        if is_windows:
            low = candidate.lower()
            matches = low == source.lower() or low.startswith(source.lower() + "/")
        else:
            matches = candidate == source or candidate.startswith(source + "/")
        if matches:
            return destination + candidate[len(source):]
    return path


def _is_absolute(path):
    return path.startswith("/") or path[1:3] in (":/", ":\\") or path.startswith("\\\\")


def apply_to_document(doc, rules, scene_dir=None):
    """Rewrites every asset path of a loaded document with the rules. Requires c4d.

    Relative paths are made absolute against scene_dir (the folder of the
    scene as loaded) when the file is there, so a copy saved elsewhere still
    finds them. Returns the number of inputs that are missing after mapping.
    """
    import c4d

    assets = []
    c4d.documents.GetAllAssetsNew(doc, False, "", c4d.ASSETDATA_FLAG_NONE, assets)
    missing = 0
    for a in assets:
        raw = a.get("filename") or ""
        owner, param = a.get("owner"), a.get("paramId", -1)
        if not raw:
            continue
        if raw.startswith("asset:") or raw.startswith("ramdisk:"):
            _say("[path-mapping] {0}: {1} (Cinema 4D asset, not a file path)".format(_owner_name(owner), raw))
            continue
        mapped = map_path(raw, rules)
        if not _is_absolute(mapped) and scene_dir and os.path.exists(os.path.join(scene_dir, mapped)):
            mapped = os.path.join(scene_dir, mapped)
        if mapped != raw:
            if owner is None or param in (None, -1):
                _say("[path-mapping] {0}: {1} -> {2} (NOT SET: no parameter to write)".format(
                    _owner_name(owner), raw, mapped))
            else:
                owner[param] = mapped
        found = os.path.exists(mapped)
        if not found:
            missing += 1
        _say("[path-mapping] {0}: {1} -> {2} ({3})".format(
            _owner_name(owner), raw, mapped, "found" if found else "MISSING"))
    if not assets:
        _say("[path-mapping] the scene names no assets")
    sys.stdout.flush()
    return missing


def _owner_name(owner):
    if owner is None:
        return "document"
    try:
        return "{0} '{1}'".format(owner.GetTypeName(), owner.GetName())
    except Exception:
        return "?"


def rewrite(rules, scene, out):
    """Loads scene, maps its asset paths and saves the mapped copy to out. Requires c4d.

    Returns the number of missing inputs; out is written either way.
    """
    import c4d

    doc = c4d.documents.LoadDocument(scene, c4d.SCENEFILTER_OBJECTS | c4d.SCENEFILTER_MATERIALS, None)
    if doc is None:
        raise RuntimeError("Cinema 4D could not load {0}".format(scene))
    try:
        rd = doc.GetActiveRenderData()
        _say("[path-mapping] loaded {0}: render data {1!r}, {2}x{3}".format(
            scene, rd.GetName(), int(rd[c4d.RDATA_XRES]), int(rd[c4d.RDATA_YRES])))
        missing = apply_to_document(doc, rules, os.path.dirname(os.path.abspath(scene)))
        folder = os.path.dirname(os.path.abspath(out))
        if not os.path.isdir(folder):
            os.makedirs(folder)
        if not c4d.documents.SaveDocument(doc, out, c4d.SAVEDOCUMENTFLAGS_DONTADDTORECENTLIST, c4d.FORMAT_C4DEXPORT):
            raise RuntimeError("Cinema 4D could not save {0}".format(out))
        _say("[path-mapping] wrote {0}".format(out))
    finally:
        # A loaded document left alive keeps c4dpy from quitting at the end.
        c4d.documents.KillDocument(doc)
    return missing


# Cinema 4D 2023 saves a file name parameter as UTF-16, big-endian (seen in
# the sample scene); the scan also takes little-endian and 8-bit text, so it
# finds absolute paths with a file extension in any of the three.
_PATH8 = re.compile(rb"(?:/|[A-Za-z]:[/\\])[\x20-\x7e]{1,1024}?\.[A-Za-z0-9]{2,5}(?![A-Za-z0-9])")
_PATH16BE = re.compile(rb"(?:\x00/|\x00[A-Za-z]\x00:\x00[/\\])(?:\x00[\x20-\x7e]){1,1024}?\x00\.(?:\x00[A-Za-z0-9]){2,5}(?!\x00[A-Za-z0-9])")
_PATH16LE = re.compile(rb"(?:/\x00|[A-Za-z]\x00:\x00[/\\]\x00)(?:[\x20-\x7e]\x00){1,1024}?\.\x00(?:[A-Za-z0-9]\x00){2,5}(?![A-Za-z0-9]\x00)")
_TEXTURE_EXT = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".exr", ".hdr", ".tga", ".psd", ".bmp", ".tx")


def c4d_paths(scene):
    """The absolute texture paths saved in a .c4d file, each once.

    A byte scan: enough for scenes that name their textures with absolute
    paths. Relative names and asset database references need Cinema 4D.
    """
    with open(scene, "rb") as f:
        data = f.read()
    seen = []
    for rx, encoding in ((_PATH16BE, "utf-16-be"), (_PATH16LE, "utf-16-le"), (_PATH8, "ascii")):
        for m in rx.finditer(data):
            p = m.group(0).decode(encoding)
            if p not in seen:
                seen.append(p)
    # A UTF-16 string read one byte off in the other byte order yields its own
    # tail from the next "/" on; drop paths that are the tail of another.
    seen = [p for p in seen if not any(q != p and q.endswith(p) for q in seen)]
    return [p for p in seen if p.lower().endswith(_TEXTURE_EXT)]


def check_c4d(rules, scene):
    """Prints each absolute texture path saved in a .c4d mapped, and whether it exists.

    Returns the number of missing inputs.
    """
    missing = 0
    paths = c4d_paths(scene)
    for path in paths:
        mapped = map_path(path, rules)
        found = os.path.exists(mapped)
        if not found:
            missing += 1
        _say("[path-mapping] saved path: {0} -> {1} ({2})".format(path, mapped, "found" if found else "MISSING"))
    if not paths:
        _say("[path-mapping] no absolute texture paths found in {0}".format(scene))
    return missing


def main(argv):
    """Command line: apply_path_mapping.py check RULES_FILE SCENE.c4d          (any Python 3)
                     apply_path_mapping.py count RULES_FILE                    (prints the number of rules)
                     apply_path_mapping.py map RULES_FILE PATH                 (any Python 3)
                     c4dpy apply_path_mapping.py rewrite RULES_FILE SCENE.c4d OUT.c4d"""
    if len(argv) == 4 and argv[1] == "check":
        return 1 if check_c4d(load_rules(argv[2]), argv[3]) else 0
    if len(argv) == 4 and argv[1] == "map":
        _say(map_path(argv[3], load_rules(argv[2])))
        return 0
    if len(argv) == 3 and argv[1] == "count":
        # Only the number goes to stdout, so a caller can capture it.
        _OUT_FD[0] = 2
        try:
            rules = load_rules(argv[2])
        finally:
            _OUT_FD[0] = 1
        _say(len(rules))
        return 0
    if len(argv) == 5 and argv[1] == "rewrite":
        # c4dpy's exit status does not carry sys.exit's, so success is a file:
        # OUT.c4d.ok, written only when every input was found.
        ok_file = argv[4] + ".ok"
        if os.path.exists(ok_file):
            os.remove(ok_file)
        missing = rewrite(load_rules(argv[2]), argv[3], argv[4])
        if missing:
            _say("[path-mapping] {0} input(s) missing after mapping".format(missing))
            return 1
        with open(ok_file, "w") as f:
            f.write("ok\n")
        return 0
    _say(main.__doc__)
    return 2


def _say(*parts):
    """Writes a line to file descriptor 1 (or 2): c4dpy does not show print() output."""
    os.write(_OUT_FD[0], (" ".join(str(p) for p in parts) + "\n").encode("utf-8"))


_OUT_FD = [1]


if __name__ == "__main__":
    _code = main(sys.argv)
    if "c4d" in sys.modules:
        # c4dpy 2024.5 on Linux does not quit after a script that loaded a
        # document; 2023.1.3 does. Either way the mapped scene and its .ok
        # file are written by now, so a c4dpy still running 15 s later is ended.
        import threading
        import time

        def _end():
            time.sleep(15)
            _say("[path-mapping] c4dpy did not quit within 15 s of the script; exiting")
            os._exit(_code)

        threading.Thread(target=_end, daemon=True).start()
    sys.exit(_code)
