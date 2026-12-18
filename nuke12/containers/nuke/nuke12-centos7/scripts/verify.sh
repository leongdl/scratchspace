#!/usr/bin/env bash
# License-free build checks: every library Nuke and its core plugins link is
# found, and the binary starts far enough to print its version.
set -euo pipefail
N=/usr/local/Nuke12.2v9
fail=0

# libcuda, libOpenCL and libprman come from a GPU driver and RenderMan, which
# this CPU image doesn't have; plugins that need them are simply not loaded.
# The ARRIRAW SDK ships in plugins/arri/{CPUonly,GPU}; Nuke picks one at run time.
optional='libcuda\.so|libOpenCL\.so|libprman\.so|libnvidia|libnvcuvid'
missing=$( { export LD_LIBRARY_PATH=$N:$N/lib:$N/plugins:$N/plugins/arri/CPUonly; ldd "$N/Nuke12.2"; for f in "$N"/plugins/*.so "$N"/lib*.so*; do ldd "$f" 2>/dev/null; done; } \
    | grep 'not found' | grep -v -E "$optional" | sort -u || true)
if [[ -n "$missing" ]]; then
    echo "[verify] FAIL missing libraries:"; echo "$missing"; fail=1
else
    echo "[verify] ldd: no missing system libraries"
fi

version=$("$N/Nuke12.2" --version 2>&1 | head -n 3 || true)
echo "[verify] Nuke12.2 --version: $version"
grep -q '12\.2v9' <<< "$version" || { echo "[verify] FAIL version"; fail=1; }

[[ $fail -eq 0 ]] && echo "[verify] all checks passed"
exit $fail
