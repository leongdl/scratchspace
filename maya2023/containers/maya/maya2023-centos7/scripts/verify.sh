#!/usr/bin/env bash
# License-free build-time checks. Fails the build on a missing shared library,
# a missing launcher, or a mayapy that cannot load Maya and MtoA.
set -uo pipefail

failures=0
fail() { printf '[verify] FAIL: %s\n' "$*" >&2; failures=$((failures + 1)); }
pass() { printf '[verify] ok:   %s\n' "$*"; }

ARNOLD_ROOT=/usr/autodesk/arnold/maya2023

for cmd in maya mayapy Render kick; do
    command -v "$cmd" > /dev/null && pass "$cmd on PATH" || fail "$cmd not on PATH"
done
[[ -f /usr/autodesk/modules/maya/2023/mtoa.mod ]] && pass "mtoa.mod installed" || fail "mtoa.mod missing"
[[ -z "${ADSKFLEX_LICENSE_FILE:-}" ]] && pass "no license server baked in" || fail "ADSKFLEX_LICENSE_FILE set in image"

ld_path="$MAYA_LOCATION/lib:$ARNOLD_ROOT/bin"
for d in "$MAYA_LOCATION"/plug-ins/*/lib; do [[ -d "$d" ]] && ld_path+=":$d"; done
for target in "$MAYA_LOCATION/bin/maya.bin" "$MAYA_LOCATION/bin/python-bin" \
              "$ARNOLD_ROOT/plug-ins/mtoa.so" "$ARNOLD_ROOT/bin/kick"; do
    [[ -e "$target" ]] || { fail "$target missing"; continue; }
    missing=$(LD_LIBRARY_PATH=$ld_path ldd "$target" 2>&1 | grep 'not found' || true)
    [[ -z "$missing" ]] && pass "ldd $(basename "$target")" || fail "$target: $missing"
done

out=$(timeout 300 mayapy -c "
import maya.standalone
maya.standalone.initialize(name='python')
import maya.cmds as cmds
cmds.loadPlugin('mtoa')
print('MTOA_VERSION=' + cmds.pluginInfo('mtoa', q=True, version=True))
maya.standalone.uninitialize()
" 2>&1)
if grep -q 'MTOA_VERSION=' <<< "$out"; then
    pass "mayapy loads mtoa $(grep -o 'MTOA_VERSION=.*' <<< "$out" | cut -d= -f2)"
else
    fail "mayapy could not load mtoa:"; tail -n 20 <<< "$out" >&2
fi
timeout 60 kick -av 2>&1 | head -n 2 | sed 's/^/        /'; echo

# Arnold licensing against a server that does not exist: a checkout error is
# expected; "product key not found (44)" means the .pit lacks the Arnold key.
lic_dir=$(mktemp -d)
printf 'options { xres 8 yres 8 camera "cam" }\npersp_camera { name "cam" }\n' > "$lic_dir/s.ass"
lic=$(cd "$lic_dir" && ADSKFLEX_LICENSE_FILE=2702@127.0.0.1 ARNOLD_LICENSE_ORDER=network timeout 120 \
      kick -dw -dp -v 2 -nostdin -nokeypress "$lic_dir/s.ass" 2>&1 || true)
if grep -q 'product key not found' <<< "$lic"; then
    fail "Arnold CLM cannot find its product key:"; grep clm <<< "$lic" | head -n 4 >&2
else
    pass "Arnold CLM finds its product key:"; grep -E '\[clm' <<< "$lic" | head -n 3 | sed 's/^/        /'
fi
rm -rf "$lic_dir"

find "${MAYA_APP_DIR:-/var/tmp/maya-app-dir}" -mindepth 1 -delete 2> /dev/null || true
rm -rf /tmp/* 2> /dev/null || true

[[ $failures -eq 0 ]] || { printf '[verify] %d check(s) failed\n' "$failures" >&2; exit 1; }
echo "[verify] all checks passed"
