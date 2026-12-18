"""Apply Open Job Description path mapping rules inside Houdini.

When a job runs on a worker, the paths saved in a Houdini scene (texture
maps, file SOPs, ROP outputs) point at the submitting workstation. Deadline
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

Houdini has two places to apply them, and the sample uses both:

- ``houdini_pathmap(rules)`` returns the rules as the JSON dictionary
  Houdini reads from the ``HOUDINI_PATHMAP`` environment variable when it
  starts (``{"/home/artist/project": "/sessions/.../assetroot-abcd"}``).
  Houdini and Mantra then map every file they open, including paths built
  by expressions. Set it before hython starts
  (``apply_path_mapping.py pathmap RULES`` prints it).
- ``apply_to_scene(rules)`` rewrites every file parameter of the loaded
  scene (``hou.fileReferences()``) in place, so the paths are already mapped
  in what the ROP hands to the renderer, and prints each one with whether the
  mapped file exists. Requires hou.
- ``map_path(path, rules)`` maps one path you handle yourself.
- ``check_hip(rules, scene.hip)`` lists the absolute paths saved in a .hip
  file with their mapped paths and whether they exist, without Houdini (no
  license).

Works with the Python 2.7 Houdini 18.5 ships (this build) and with Python 3.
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
        print("[path-mapping] no rules file ({0}); paths are used as saved".format(rules_file))
        return []
    with open(rules_file) as f:
        data = json.load(f)
    if not data.get("path_mapping_rules"):
        print("[path-mapping] no rules in {0}; paths are used as saved".format(rules_file))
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
            # absolute path, Houdini's own install included, so refuse it.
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
    Windows sources match case-insensitively and with either slash. Frame
    variables ($F4) and the rest of the path are kept.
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


def houdini_pathmap(rules):
    """The rules as the JSON dictionary HOUDINI_PATHMAP takes, or "" when there are none.

    HOUDINI_PATHMAP matches by plain prefix, so a rule for /proj would also
    rewrite /project; a trailing slash on both sides keeps it to whole
    components.
    """
    if not rules:
        return ""
    return json.dumps(dict((s + "/", d + "/") for s, d, _ in rules))


def _frame_regex(path):
    """Turns a frame-numbered path ($F, $F4, ####, %04d) into a regex for one existing frame."""
    pattern = re.escape(path)
    pattern = re.sub(r"\\\$F\d*", r"[0-9]+", pattern)
    pattern = re.sub(r"(\\#)+", r"[0-9]+", pattern)
    pattern = re.sub(r"%0?\d*d", r"[0-9]+", pattern)
    return pattern


def _exists(path):
    if os.path.exists(path):
        return True
    if "$F" in path or "#" in path or "%" in path:
        folder = os.path.dirname(path)
        if os.path.isdir(folder):
            rx = re.compile(_frame_regex(os.path.basename(path)) + "$")
            return any(rx.match(f) for f in os.listdir(folder))
    return False


def apply_to_scene(rules):
    """Rewrites every file parameter of the loaded scene with the rules. Requires hou.

    Returns the number of inputs that are missing after mapping. Output
    parameters (ROP images) are mapped and listed but not counted.
    """
    import hou

    missing = 0
    for parm, _ in hou.fileReferences():
        if parm is None or parm.isLocked():
            continue
        node = parm.node()
        if node.isInsideLockedHDA() and not node.isEditableInsideLockedHDA():
            continue
        try:
            raw = parm.rawValue()
        except hou.OperationFailed:
            continue
        if not raw or parm.isDisabled():
            continue
        mapped = map_path(raw, rules)
        if mapped != raw:
            parm.set(mapped)
        is_output = node.type().category() == hou.ropNodeTypeCategory() or parm.name() in _OUTPUT_PARMS
        resolved = parm.evalAsString()
        if not resolved.startswith("/") and resolved[1:3] not in (":/", ":\\"):
            # op: and temp: references and relative names are not files to find.
            print("[path-mapping] {0}: {1} -> {2} (not a file path)".format(parm.path(), raw, resolved))
            continue
        found = _exists(resolved)
        if not is_output and not found:
            missing += 1
        state = "output" if is_output else ("found" if found else "MISSING")
        print("[path-mapping] {0}: {1} -> {2} ({3})".format(parm.path(), raw, resolved, state))
    sys.stdout.flush()
    return missing


# A saved .hip is a cpio archive of text files; a string parameter is saved
# as  name<TAB>[ 0<TAB>locks=0 ]<TAB>(<TAB>value<TAB>), the value in double
# quotes only when it has spaces.  Parameters that name a ROP's output:
_OUTPUT_PARMS = ("vm_picture", "picture", "outputimage", "sopoutput", "lopoutput", "ar_picture",
                 "RS_outputFileNamePrefix")
_PARM_RE = re.compile(
    r'^(\w+)\t\[[^\]\n]*\]\t\(\t(?:"((?:/|[A-Za-z]:[/\\])[^"\n]*)"|((?:/|[A-Za-z]:[/\\])[^\t\n]*))\t\)', re.M)


def hip_paths(hip_file):
    """Yields (parameter name, path) for each absolute path saved in a .hip file.

    A plain-text scan: enough for scenes with literal paths. Paths built by
    expressions or variables ($HIP, $JOB) need Houdini.
    """
    with open(hip_file, "rb") as f:
        text = f.read().decode("utf-8", "replace")
    for m in _PARM_RE.finditer(text):
        path = m.group(2) or m.group(3)
        # Node paths (/obj/cam1, /mat/checker) look the same; a file has an extension.
        if re.search(r"\.\w+$", path.replace("\\", "/").rsplit("/", 1)[-1]):
            yield m.group(1), path


def check_hip(rules, hip_file):
    """Prints each absolute path saved in a .hip file mapped, and whether it exists.

    Returns the number of inputs that are missing after mapping. ROP outputs
    are listed but not counted, since their files don't exist yet.
    """
    missing = 0
    for name, path in hip_paths(hip_file):
        mapped = map_path(path, rules)
        is_output = name in _OUTPUT_PARMS
        found = _exists(mapped)
        if not is_output and not found:
            missing += 1
        state = "output" if is_output else ("found" if found else "MISSING")
        print("[path-mapping] {0}: {1} -> {2} ({3})".format(name, path, mapped, state))
    return missing


def main(argv):
    """Command line: apply_path_mapping.py check RULES_FILE SCENE.hip
                     apply_path_mapping.py map RULES_FILE PATH
                     apply_path_mapping.py pathmap RULES_FILE   (prints HOUDINI_PATHMAP)"""
    if len(argv) == 4 and argv[1] == "check":
        return 1 if check_hip(load_rules(argv[2]), argv[3]) else 0
    if len(argv) == 4 and argv[1] == "map":
        print(map_path(argv[3], load_rules(argv[2])))
        return 0
    if len(argv) == 3 and argv[1] == "pathmap":
        # Only the JSON goes to stdout, so a caller can capture it; the log
        # lines go to stderr.
        saved = sys.stdout
        sys.stdout = sys.stderr
        try:
            rules = load_rules(argv[2])
        finally:
            sys.stdout = saved
        print(houdini_pathmap(rules))
        return 0
    print(main.__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
