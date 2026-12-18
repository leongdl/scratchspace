"""Apply Open Job Description path mapping rules inside Maya.

When a job runs on a worker, the paths saved in a scene (textures, caches,
references) point at the submitting workstation. Deadline Cloud writes the
rules for translating them to a JSON file and passes its location to the job
as ``{{Session.PathMappingRulesFile}}``:

    {
      "version": "pathmapping-1.0",
      "path_mapping_rules": [
        {"source_path_format": "POSIX",
         "source_path": "/home/artist/project",
         "destination_path": "/sessions/session-1234/assetroot-abcd"}
      ]
    }

This module turns those rules into Maya directory mappings (``dirmap``), which
Maya applies to every path it resolves while loading a scene, and offers
``map_path`` for paths you handle yourself (an output directory, a cache path
in a custom attribute). Call ``apply_dirmap`` BEFORE opening the scene.

Works in Python 2.7 and Python 3 (Maya 2023 runs Python 3.9).
"""
from __future__ import print_function

import json
import os


def load_rules(rules_file):
    """Returns the rules as (source, destination, is_windows) tuples, longest source first.

    Longest first, so a rule for /proj/shots wins over one for /proj.
    """
    if not rules_file or not os.path.isfile(rules_file):
        print("[path-mapping] no rules file ({0}); paths are used as saved".format(rules_file))
        return []
    with open(rules_file) as f:
        data = json.load(f)
    # A session with no rules gets "{}" (no version, no rules).
    if not data.get("path_mapping_rules"):
        print("[path-mapping] no rules in {0}; paths are used as saved".format(rules_file))
        return []
    version = data.get("version")
    if version != "pathmapping-1.0":
        raise ValueError("Unsupported path mapping rules version: {0}".format(version))
    rules = []
    for rule in data.get("path_mapping_rules", []):
        is_windows = rule.get("source_path_format", "POSIX").upper() == "WINDOWS"
        source = rule["source_path"]
        if is_windows:
            source = source.replace("\\", "/")
        source = source.rstrip("/")
        if not source or (is_windows and len(source) == 2 and source[1] == ":"):
            # Job attachments make "/" (or a drive) the root when the job's paths
            # share no folder below it. dirmap can't map the root, so refuse it
            # with a reason instead of failing inside Maya.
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
            matches = candidate.lower() == source.lower() or candidate.lower().startswith(source.lower() + "/")
        else:
            matches = candidate == source or candidate.startswith(source + "/")
        if matches:
            return destination + candidate[len(source):]
    return path


def apply_dirmap(rules):
    """Registers every rule with Maya's dirmap and enables it. Requires maya.cmds."""
    import maya.cmds as cmds

    for source, destination, is_windows in rules:
        cmds.dirmap(mapDirectory=(source, destination))
        if is_windows:
            # dirmap compares strings; also register the backslash spelling a
            # Windows-saved scene may contain.
            cmds.dirmap(mapDirectory=(source.replace("/", "\\"), destination))
        print("[path-mapping] {0} -> {1}".format(source, destination))
    cmds.dirmap(enable=bool(rules))


def write_arnold_pathmap(rules, out_file):
    """Writes the rules as an Arnold path map and returns its path.

    Point ARNOLD_PATHMAP at the file and kick remaps every file path it
    reads (textures, procedurals, includes) the way dirmap does in Maya.
    Format: {"linux": {"<source>": "<destination>"}}.
    """
    mapping = {"linux": {}}
    for source, destination, is_windows in rules:
        mapping["linux"][source] = destination
        if is_windows:
            mapping["linux"][source.replace("/", "\\")] = destination
    with open(out_file, "w") as f:
        json.dump(mapping, f, indent=2)
    print("[path-mapping] wrote Arnold path map {0}: {1}".format(out_file, json.dumps(mapping)))
    return out_file


def main(argv):
    """Command line: apply_path_mapping.py arnold-pathmap RULES_FILE OUT_JSON
                     apply_path_mapping.py map RULES_FILE PATH"""
    if len(argv) == 4 and argv[1] == "arnold-pathmap":
        write_arnold_pathmap(load_rules(argv[2]), argv[3])
    elif len(argv) == 4 and argv[1] == "map":
        print(map_path(argv[3], load_rules(argv[2])))
    else:
        print(main.__doc__)
        return 2
    return 0



def report_file_paths():
    """Prints every file texture path as Maya resolved it, and whether it exists."""
    import maya.cmds as cmds

    missing = 0
    for node in cmds.ls(type="file") or []:
        path = cmds.getAttr(node + ".fileTextureName")
        resolved = cmds.workspace(expandName=path) if path else path
        exists = bool(resolved) and os.path.exists(resolved)
        missing += 0 if exists else 1
        print("[path-mapping] {0}: {1} ({2})".format(node, resolved, "found" if exists else "MISSING"))
    return missing


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv))
