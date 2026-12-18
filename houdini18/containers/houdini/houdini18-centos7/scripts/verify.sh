#!/usr/bin/env bash
# License-free build checks: every library Houdini's binaries and DSOs link is
# found, and hython's Python starts far enough to print its version.
set -euo pipefail
H=/opt/hfs18.5
fail=0

# RenderMan (libprman, libpxrcore) and the GPU driver, OpenCL and CUDA
# libraries are not in this CPU image; Houdini loads them only when RenderMan
# or a GPU is present.
optional='libprman\.so|libpxrcore\.so|libcuda\.so|libOpenCL\.so|libnvidia|libnvcuvid|libnvrtc|libcudart|liboptix|libOptiX'
missing=$( { export LD_LIBRARY_PATH=$H/dsolib:$H/python/lib; for f in "$H"/bin/* "$H"/dsolib/*.so*; do
        [[ -f "$f" ]] && file -L "$f" | grep -q ELF && ldd "$f" 2>/dev/null; done; } \
    | grep 'not found' | grep -v -E "$optional" | sort -u || true)
if [[ -n "$missing" ]]; then
    echo "[verify] FAIL missing libraries:"; echo "$missing"; fail=1
else
    echo "[verify] ldd: no missing system libraries"
fi

# hython itself needs a license to start; its bundled Python 2.7 does not.
py=$("$H/python/bin/python2.7" -c 'import sys; print(sys.version.split()[0])' 2>&1 || true)
echo "[verify] Houdini python: $py"
[[ $py == 2.7.* ]] || { echo "[verify] FAIL python"; fail=1; }
version=$(set +u; cd "$H" && source ./houdini_setup_bash > /dev/null && echo "$HOUDINI_VERSION")
echo "[verify] HOUDINI_VERSION: $version"
[[ $version == 18.5.408 ]] || { echo "[verify] FAIL version"; fail=1; }

[[ $fail -eq 0 ]] && echo "[verify] all checks passed"
exit $fail
