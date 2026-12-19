#!/usr/bin/env bash
# License-free build checks: every library Commandline and its modules link
# is found, and the installed build is 2024.5.1. Commandline and c4dpy
# themselves stop at the license prompt without a license server.
set -euo pipefail
D=/opt/maxon/cinema4dr2024.501
fail=0

# Not in this CPU image, and loaded only when used: the CUDA driver
# (Redshift GPU), Intel's libintlc (a Redshift math library),
# Substance's Vulkan baker (needs glibc 2.29 and a Vulkan GPU),
# and the Python modules for gdbm and curses panels.
optional='libcuda\.so|libintlc\.so|libgdbm\.so\.4|libpanelw\.so|libsubstance_vk'
missing=$(find "$D/bin" "$D/lib64" -type f \( -name '*.so*' -o -name '*.xso64' -o -name Commandline \) \
        -exec sh -c 'ldd "$1" 2>/dev/null | grep "not found" | sed "s|\$| ($1)|"' _ {} \; \
    | grep -v -E "$optional" | sort -u || true)
if [[ -n "$missing" ]]; then
    echo "[verify] FAIL missing libraries:"; echo "$missing"; fail=1
else
    echo "[verify] ldd: no missing system libraries"
fi

build=$(cat "$D/bin/resource/build.txt")
echo "[verify] build: $build"
[[ $build == 2024_5_* ]] || { echo "[verify] FAIL build"; fail=1; }
[[ -x $D/bin/Commandline && -L $D/bin/c4dpy ]] || { echo "[verify] FAIL Commandline/c4dpy"; fail=1; }
py=$(/usr/libexec/platform-python -c 'import sys; print(sys.version.split()[0])')
echo "[verify] platform-python (license-free steps): $py"

[[ $fail -eq 0 ]] && echo "[verify] all checks passed"
exit $fail
