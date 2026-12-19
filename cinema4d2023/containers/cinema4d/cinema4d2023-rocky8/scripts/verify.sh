#!/usr/bin/env bash
# License-free build checks: every library Commandline and its modules link
# is found, and the installed build is 2023.1.3. Commandline and c4dpy
# themselves stop at the license prompt without a license server.
set -euo pipefail
D=/opt/maxon/cinema4dr2023.103
fail=0

# Not in this CPU image, and loaded only when used: the CUDA driver
# (Redshift GPU), Intel's libintlc (a Redshift math library), the Python
# modules for gdbm, curses panels, readline (libreadline.so.6) and tkinter
# (Tcl/Tk 8.5), which Rocky 8 has only in newer versions. Substance and
# CAD exchange load their own libraries from bin/resource/modules/*/libs,
# a folder ldd does not search.
optional='libcuda\.so|libintlc\.so|libgdbm\.so\.4|libpanelw\.so|libreadline\.so\.6|libtcl8\.5|libtk8\.5|libsubstance_linker\.so|libkernel_io\.so'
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
[[ $build == 2023.CL390584.* ]] || { echo "[verify] FAIL build"; fail=1; }
[[ -x $D/bin/Commandline && -L $D/bin/c4dpy ]] || { echo "[verify] FAIL Commandline/c4dpy"; fail=1; }
py=$(/usr/libexec/platform-python -c 'import sys; print(sys.version.split()[0])')
echo "[verify] platform-python (license-free steps): $py"

[[ $fail -eq 0 ]] && echo "[verify] all checks passed"
exit $fail
