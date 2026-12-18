#!/usr/bin/env bash
# Generates the sample project in a job bundle directory:
#   project/assets/teapot.obj            the Utah teapot (downloaded)
#   project/assets/textures/checker.png  a checker texture
#   project/scenes/teapot.ma             aiStandardSurface + Arnold lights (Arnold)
#   project/scenes/teapot_sw.ma          lambert + Maya lights (Maya Software)
#
# Usage: make_project.sh BUNDLE_DIR [MAYA_IMAGE]
#
# The scenes store absolute texture paths, as an artist's scenes do, so a farm
# render only finds the texture through path mapping. Regenerate the project
# on each machine you submit from.
set -euo pipefail
BUNDLE=$(cd "$1" && pwd)
IMAGE=${2:-maya2019-mtoa:2019}
SCRIPTS=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
P=$BUNDLE/project
mkdir -p "$P/assets/textures" "$P/scenes"

OBJ_URL=https://raw.githubusercontent.com/alecjacobson/common-3d-test-models/master/data/teapot.obj
[[ -s "$P/assets/teapot.obj" ]] || curl -fsSL -o "$P/assets/teapot.obj" "$OBJ_URL"

for variant in "teapot.ma aiStandardSurface" "teapot_sw.ma lambert"; do
    set -- $variant
    docker run --rm --user "$(id -u):$(id -g)" -v "$P:$P" -v "$SCRIPTS:/scripts:ro" "$IMAGE" \
        mayapy /scripts/make_teapot_scene.py \
        "$P/assets/teapot.obj" "$P/assets/textures/checker.png" "$P/scenes/$1" "$2" 2>&1 | tail -n 1
done
