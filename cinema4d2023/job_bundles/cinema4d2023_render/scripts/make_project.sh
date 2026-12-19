#!/usr/bin/env bash
# Generates the sample project in a folder:
#   DIR/project/textures/checker.png   a checker texture (python3 only)
#   DIR/project/scene.c4d              a Cinema 4D 2023 scene that maps it on a sphere,
#                                      Standard renderer, PNG, frames 0-1
#
# Usage: make_project.sh DIR [OUTPUT_DIR] [CINEMA4D_IMAGE]
#
# The scene stores absolute paths (the texture, and the render output in
# OUTPUT_DIR, default DIR/output), as an artist's scenes do, so a farm render
# only finds the texture through path mapping. Regenerate the project on each
# machine you submit from.
#
# The scene is written by scripts/make_scene.py in c4dpy, run in the Cinema 4D
# image (default cinema4d2023:2023.1.3). c4dpy needs a Cinema 4D license even
# to save a scene: set g_licenseServerRLM to your RLM server (host:port).
# SKIP_SCENE=1 writes only the texture.
set -euo pipefail
DIR=$(mkdir -p "$1" && cd "$1" && pwd)
OUT=${2:-$DIR/output}
IMAGE=${3:-cinema4d2023:2023.1.3}
SCRIPTS=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
P=$DIR/project
python3 "$SCRIPTS/make_texture.py" "$P/textures/checker.png"
[[ ${SKIP_SCENE:-0} == 1 ]] && exit 0

env_args=()
[[ -n "${g_licenseServerRLM:-}" ]] && env_args+=(-e "g_licenseServerRLM=$g_licenseServerRLM")
docker run --rm --user "$(id -u):$(id -g)" ${env_args[@]+"${env_args[@]}"} \
    -v "$P:$P" -v "$SCRIPTS:/scripts:ro" "$IMAGE" \
    c4dpy /scripts/make_scene.py "$P/textures/checker.png" "$OUT" "$P/scene.c4d" < /dev/null 2>&1 | tail -n 5
[[ -s "$P/scene.c4d" ]]
