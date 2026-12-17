#!/usr/bin/env bash
# License-free checks: shared libraries resolve, kick runs, CLM finds the
# Arnold product key (a checkout error against 127.0.0.1 is the expected result).
set -uo pipefail
failures=0
fail() { printf '[verify] FAIL: %s\n' "$*" >&2; failures=$((failures + 1)); }
pass() { printf '[verify] ok:   %s\n' "$*"; }

for t in "$ARNOLD_ROOT/bin/kick" "$ARNOLD_ROOT/bin/libai.so"; do
    m=$(LD_LIBRARY_PATH=$ARNOLD_ROOT/bin ldd "$t" 2>&1 | grep -E 'not found|version .* not found' || true)
    [[ -z "$m" ]] && pass "ldd $(basename "$t")" || fail "$t: $m"
done
v=$(kick -av 2>&1 | head -n 1)
[[ -n "$v" ]] && pass "kick -av: $v" || fail "kick -av printed nothing"
[[ -z "${ADSKFLEX_LICENSE_FILE:-}" ]] && pass "no license server baked in" || fail "ADSKFLEX_LICENSE_FILE set in image"

d=$(mktemp -d)
printf 'options { xres 8 yres 8 camera "cam" }\npersp_camera { name "cam" }\n' > "$d/s.ass"
out=$(cd "$d" && TMPDIR=$d ADSKFLEX_LICENSE_FILE=2702@127.0.0.1 timeout 120 \
      kick -dw -dp -v 2 -nostdin -nokeypress s.ass 2>&1 || true)
if grep -q -E 'product key not found|failed to load ADLM|error loading a library' <<< "$out"; then
    fail "Arnold licensing is not set up:"; grep -E 'clm|ADLM' <<< "$out" | head -n 5 >&2
else
    pass "CLM loads and finds its product key:"; grep -E '\[clm' <<< "$out" | head -n 2 | sed 's/^/        /'
fi
rm -rf "$d" /tmp/* 2> /dev/null || true
[[ $failures -eq 0 ]] || { echo "[verify] $failures check(s) failed" >&2; exit 1; }
echo "[verify] all checks passed"
