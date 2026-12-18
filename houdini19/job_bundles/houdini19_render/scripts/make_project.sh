#!/usr/bin/env bash
# Generates the sample project in a folder:
#   DIR/project/textures/checker.png   a checker texture (python3 only)
#   DIR/project/scene.hip              a Houdini 19.0 scene that maps it on a sphere,
#                                      with Mantra and Karma ROPs, frames 1-2
#
# Usage: make_project.sh DIR [OUTPUT_DIR] [HOUDINI_IMAGE]
#
# The scene stores absolute paths (the texture, and the ROP images in
# OUTPUT_DIR, default DIR/output), as an artist's scenes do, so a farm render
# only finds the texture through path mapping. Regenerate the project on each
# machine you submit from.
#
# The scene is written by scripts/make_scene.py in hython, run in the Houdini
# image (default houdini19:19.0.455). hython needs a Houdini license: set
# SESI_LMHOST to your license server (host:port), or leave it unset for a
# server on the local network. SKIP_SCENE=1 writes only the texture.
set -euo pipefail
DIR=$(mkdir -p "$1" && cd "$1" && pwd)
OUT=${2:-$DIR/output}
IMAGE=${3:-houdini19:19.0.455}
SCRIPTS=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
P=$DIR/project
python3 "$SCRIPTS/make_texture.py" "$P/textures/checker.png"
[[ ${SKIP_SCENE:-0} == 1 ]] && exit 0

env_args=()
[[ -n "${SESI_LMHOST:-}" ]] && env_args+=(-e "SESI_LMHOST=$SESI_LMHOST")
docker run --rm --user "$(id -u):$(id -g)" ${env_args[@]+"${env_args[@]}"} \
    -v "$P:$P" -v "$SCRIPTS:/scripts:ro" "$IMAGE" bash -c \
    'bash /scripts/houdini_license.sh > /dev/null && hython /scripts/make_scene.py "$@"' _ \
    "$P/textures/checker.png" "$OUT" "$P/scene.hip" 2>&1 | tail -n 3
[[ -s "$P/scene.hip" ]]
