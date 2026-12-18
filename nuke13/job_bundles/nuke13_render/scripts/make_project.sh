#!/usr/bin/env bash
# Generates the sample project for a job bundle (or any folder):
#   DIR/project/textures/checker.png   a checker texture
#   DIR/project/comp.nk                a Nuke 13 script that reads it, frames 1-2
#
# Usage: make_project.sh DIR [OUTPUT_DIR]
#
# The script stores absolute paths (the texture, and the Write's OUTPUT_DIR,
# default DIR/output), as an artist's scripts do, so a farm render only finds
# the texture through path mapping. Regenerate the project on each machine
# you submit from. Needs python3 only, no Nuke.
set -euo pipefail
DIR=$(mkdir -p "$1" && cd "$1" && pwd)
OUT=${2:-$DIR/output}
SCRIPTS=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
python3 "$SCRIPTS/make_comp_nk.py" "$DIR/project" "$OUT"
