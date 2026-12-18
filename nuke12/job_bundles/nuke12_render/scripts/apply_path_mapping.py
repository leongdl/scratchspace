"""Apply Open Job Description path mapping rules inside Nuke.

When a job runs on a worker, the paths saved in a Nuke script (Read, Write,
ReadGeo and other file knobs) point at the submitting workstation. Deadline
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

- ``install_filename_filter(rules)`` registers a Nuke filename filter
  (``nuke.addFilenameFilter``), which Nuke calls on every file path it reads
  or writes. ``nuke_startup/init.py`` calls it when Nuke starts, so the mapping
  is in place before the script loads.
- ``map_path(path, rules)`` maps one path you handle yourself.
- ``check_nk(rules, nk_file)`` lists the file knobs of a ``.nk`` script with
  their mapped paths and whether they exist, without Nuke (no license).

Works with the Python 2.7 Nuke 12 ships (and runs the pre-render check with),
and with Python 3.
"""
from __future__ import print_function

import json
import os
import re
import sys


def _native(text):
    """Python 2 json gives unicode; Nuke 12's Python 2 API takes byte strings."""
    if sys.version_info[0] < 3 and not isinstance(text, str):
        return text.encode("utf-8")
    return text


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
        source = _native(rule["source_path"])
        if is_windows:
            source = source.replace("\\", "/")
        source = source.rstrip("/")
        if not source or (is_windows and len(source) == 2 and source[1] == ":"):
            # Job attachments make "/" (or a drive) the root when the job's paths
            # share no folder below it. Mapping the root would rewrite every
            # absolute path, Nuke's own install included, so refuse it.
            raise ValueError(
                "Path mapping rule {0!r} -> {1!r} maps the file system root. Keep the "
                "script, the project and the output directory under one folder so job "
                "attachments map that folder instead.".format(rule["source_path"], rule["destination_path"]))
        rules.append((source, _native(rule["destination_path"]).rstrip("/"), is_windows))
    rules.sort(key=lambda r: len(r[0]), reverse=True)
    return rules


def map_path(path, rules):
    """Maps one path with the first matching rule. Unmatched paths are returned unchanged.

    A rule matches whole path components only: /proj does not match /project.
    Windows sources match case-insensitively and with either slash. Frame
    tokens (####, %04d) and the rest of the path are kept.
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


def install_filename_filter(rules):
    """Registers a Nuke filename filter that maps every path with the rules. Requires nuke."""
    import nuke

    if not rules:
        return
    seen = set()

    def _filter(filename):
        mapped = map_path(filename, rules)
        if mapped != filename and filename not in seen:
            seen.add(filename)
            print("[path-mapping] {0} -> {1}".format(filename, mapped))
            sys.stdout.flush()
        return mapped

    nuke.addFilenameFilter(_filter)
    for source, destination, _ in rules:
        print("[path-mapping] rule {0} -> {1}".format(source, destination))


def _frame_glob(path):
    """Turns a frame-numbered path (####, %04d) into a regex for one existing frame."""
    pattern = re.escape(path)
    pattern = re.sub(r"(\\#)+", r"[0-9]+", pattern)
    pattern = re.sub(r"%0?\d*d", r"[0-9]+", pattern)
    return pattern


def _exists(path):
    if os.path.exists(path):
        return True
    if "#" in path or "%" in path:
        folder = os.path.dirname(path)
        if os.path.isdir(folder):
            rx = re.compile(_frame_glob(os.path.basename(path)) + "$")
            return any(rx.match(f) for f in os.listdir(folder))
    return False


_NODE_RE = re.compile(r"^(\w+) \{\s*$")
_FILE_RE = re.compile(r"^\s*file\s+(.+?)\s*$")


def nk_file_knobs(nk_file):
    """Yields (node class, path) for each file knob in a .nk script.

    A plain-text scan: enough for scripts with literal paths. Paths that use
    TCL expressions ([value root.name], [file dirname ...]) need Nuke.
    """
    node = None
    with open(nk_file) as f:
        for line in f:
            m = _NODE_RE.match(line)
            if m:
                node = m.group(1)
                continue
            m = _FILE_RE.match(line)
            if m and node:
                value = m.group(1)
                if value[:1] in "\"{" and value[-1:] in "\"}":
                    value = value[1:-1]
                yield node, value


def check_nk(rules, nk_file):
    """Prints each Read-type file knob of a .nk script mapped, and whether it exists.

    Returns the number of inputs that are missing after mapping. Write nodes
    are listed but not counted, since their files don't exist yet.
    """
    missing = 0
    for node, path in nk_file_knobs(nk_file):
        mapped = map_path(path, rules)
        is_output = node.startswith("Write")
        found = _exists(mapped)
        if not is_output and not found:
            missing += 1
        state = "output" if is_output else ("found" if found else "MISSING")
        print("[path-mapping] {0}: {1} -> {2} ({3})".format(node, path, mapped, state))
    return missing


def main(argv):
    """Command line: apply_path_mapping.py check RULES_FILE SCRIPT.nk
                     apply_path_mapping.py map RULES_FILE PATH"""
    if len(argv) == 4 and argv[1] == "check":
        return 1 if check_nk(load_rules(argv[2]), argv[3]) else 0
    if len(argv) == 4 and argv[1] == "map":
        print(map_path(argv[3], load_rules(argv[2])))
        return 0
    print(main.__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
