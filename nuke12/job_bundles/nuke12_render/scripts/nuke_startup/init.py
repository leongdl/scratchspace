# Nuke runs every init.py on NUKE_PATH at startup, before it loads a script.
# This one installs the OpenJD path mapping rules in PATH_MAPPING_RULES as a
# Nuke filename filter, so every Read and Write resolves on the worker.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import apply_path_mapping  # noqa: E402

apply_path_mapping.install_filename_filter(
    apply_path_mapping.load_rules(os.environ.get("PATH_MAPPING_RULES", "")))
