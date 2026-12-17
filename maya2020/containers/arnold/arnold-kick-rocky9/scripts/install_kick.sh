#!/usr/bin/env bash
# Installs the Arnold core (kick, libai, core plug-ins) from an MtoA Makeself
# installer. The Maya plug-in, its scripts and the Autodesk CLM licensing
# installer are left out.
set -euo pipefail
log() { printf '[install_kick] %s\n' "$*"; }
die() { printf '[install_kick] ERROR: %s\n' "$*" >&2; exit 1; }

ROOT=/opt/arnold
shopt -s nullglob
runs=(/installers/MtoA-*-linux-*.run /installers/*/MtoA-*-linux-*.run)
shopt -u nullglob
[[ ${#runs[@]} -gt 0 ]] || die "No MtoA-*-linux-*.run under /installers"
run=$(printf '%s\n' "${runs[@]}" | sort -V | tail -n 1)
log "Using $run"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
sh "$run" --noexec --target "$work/mtoa" > /dev/null
mkdir -p "$ROOT"
tar -xzf "$work/mtoa/package.tgz" -C "$ROOT" bin plugins ocio
[[ -f "$ROOT/ocio/configs/arnold/config.ocio" ]] || die "ocio/configs/arnold/config.ocio missing from the payload"
[[ -x "$ROOT/bin/kick" ]] || die "bin/kick missing from the payload"
[[ -f "$ROOT/bin/ProductInformation.pit" ]] || die "bin/ProductInformation.pit missing from the payload"

# Not needed for batch rendering: GUI, Qt, analytics consent UI, DLSS.
rm -rf "$ROOT/bin/Qt" "$ROOT/bin/CER" "$ROOT/bin/hdri" "$ROOT/bin/AdpSDKUI.so" \
       "$ROOT"/bin/libnvidia-ngx-* "$ROOT"/bin/libflow_render_gui.so "$ROOT/bin/ArnoldLicenseManager"

cat > "$ROOT/AdlmThinClientCustomEnv.xml" <<EOF
<?xml version="1.0" encoding="utf-8"?>
<ADLMCUSTOMENV VERSION="1.0.0.0">
   <PLATFORM OS="Linux">
       <KEY ID="ADLM_PIT_FILE_LOCATION">
       <STRING>$ROOT/bin</STRING>
       </KEY>
   </PLATFORM>
</ADLMCUSTOMENV>
EOF
mkdir -p /var/flexlm && chmod 1777 /var/flexlm
log "Installed $("$ROOT/bin/kick" -av 2>&1 | head -n 1) in $ROOT ($(du -sh "$ROOT" | cut -f1))"
