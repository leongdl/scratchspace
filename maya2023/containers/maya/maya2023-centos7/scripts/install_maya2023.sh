#!/usr/bin/env bash
# Installs Maya 2023 and the MtoA 5.1 (Arnold 7.1) release bundled in the Maya
# archive. Runs as root inside docker build with the installers context at
# /installers.
set -euo pipefail

log() { printf '[install_maya2023] %s\n' "$*"; }
die() { printf '[install_maya2023] ERROR: %s\n' "$*" >&2; exit 1; }

MAYA_LOCATION=/usr/autodesk/maya2023
ARNOLD_ROOT=/usr/autodesk/arnold/maya2023
MODULES_DIR=/usr/autodesk/modules/maya/2023

shopt -s nullglob
archives=(/installers/Autodesk_Maya_2023*_Linux_64bit.tgz /installers/*/Autodesk_Maya_2023*_Linux_64bit.tgz)
shopt -u nullglob
[[ ${#archives[@]} -gt 0 ]] || die "No Autodesk_Maya_2023*_Linux_64bit.tgz under /installers"
archive=${archives[-1]}
log "Installing from $archive"

work=$(mktemp -d /tmp/maya2023.XXXXXX)
trap 'rm -rf "$work"' EXIT

# --- 1. Extract only the pieces a render node needs --------------------------
# Bifrost, MayaUSD, Substance, PyMEL, the FlexNet license server and the
# desktop licensing service (adsklicensing) are left out. adlmapps25 and
# adskflexnetclient (Maya 2022 called it adlmflexnetclient) carry the FlexNet
# client that Arnold's thin-client network licensing uses.
tar -xzf "$archive" -C "$work" --wildcards \
    'Packages/Maya2023_64-*.x86_64.rpm' \
    'Packages/adlmapps25-*.x86_64.rpm' \
    'Packages/adskflexnetclient-*.x86_64.rpm' \
    'Packages/package.zip' \
    'MayaConfig.pit'

# --- 2. RPMs -----------------------------------------------------------------
# --nodeps: verify.sh checks the real shared-library deps instead. The Maya
# %post registers the product with the desktop licensing helper, which is not
# installed, so its warning is expected; the result is checked below.
log "Installing the adlm and FlexNet client RPMs"
rpm -Uvh --nodeps --force "$work"/Packages/adlmapps25-*.rpm "$work"/Packages/adskflexnetclient-*.rpm || log "adlm %post warnings (expected)"
log "Installing the Maya RPM (without Examples and docs)"
rpm -Uvh --nodeps --force \
    --excludepath "$MAYA_LOCATION/Examples" \
    --excludepath "$MAYA_LOCATION/docs" \
    "$work"/Packages/Maya2023_64-*.rpm || log "Maya %post warnings (expected)"
rpm -q Maya2023_64 > /dev/null || die "Maya2023_64 is not installed"
[[ -x "$MAYA_LOCATION/bin/maya.bin" ]] || die "$MAYA_LOCATION/bin/maya.bin is missing"
# The Deadline 10 MayaBatch plugin looks for bin/maya, which %post links.
[[ -e "$MAYA_LOCATION/bin/maya" ]] || ln -s maya2023 "$MAYA_LOCATION/bin/maya"
rm -f "$work"/Packages/*.rpm

# --- 3. Strip debug information ------------------------------------------------
# Leaves the Autodesk licensing libraries untouched: their loaders check the
# file contents and refuse a modified copy.
log "Stripping debug information"
before=$(du -sm "$MAYA_LOCATION" | cut -f1)
find "$MAYA_LOCATION" -type f -size +1M \( -name '*.so*' -o -perm -u+x \) -print0 |
while IFS= read -r -d '' f; do
    case "$(basename "$f" | tr '[:upper:]' '[:lower:]')" in
        *adlm*|*clm*|*adsk*|*adp*) continue ;;
    esac
    file -b "$f" | grep -q 'with debug_info' && strip --strip-debug "$f" 2> /dev/null || true
done
log "Maya: ${before} MB -> $(du -sm "$MAYA_LOCATION" | cut -f1) MB"

# --- 4. Network (thin-client) licensing -----------------------------------------
# A render node reads the license server from ADSKFLEX_LICENSE_FILE at run time.
# The thin-client XML tells AdLM where the product information file is, so no
# licensing service or registration step is needed.
mkdir -p /var/opt/Autodesk/Adlm/Maya2023 /var/flexlm
cp "$work/MayaConfig.pit" /var/opt/Autodesk/Adlm/Maya2023/MayaConfig.pit
chmod 1777 /var/flexlm
cat > "$MAYA_LOCATION/AdlmThinClientCustomEnv.xml" <<EOF
<?xml version="1.0" encoding="utf-8"?>
<ADLMCUSTOMENV VERSION="1.0.0.0">
   <PLATFORM OS="Linux">
       <KEY ID="ADLM_PIT_FILE_LOCATION">
       <STRING>$MAYA_LOCATION/lib</STRING>
       </KEY>
   </PLATFORM>
</ADLMCUSTOMENV>
EOF

# --- 5. MtoA 5.1 (Arnold 7.1) ---------------------------------------------------
# Same result as Autodesk's unix_installer.py in silent mode, minus the Arnold
# CLM licensing installer, which a thin-client render node does not use.
log "Installing MtoA into $ARNOLD_ROOT"
mkdir -p "$ARNOLD_ROOT" "$MODULES_DIR"
unzip -q "$work/Packages/package.zip" -d "$ARNOLD_ROOT"
rm -f "$work/Packages/package.zip"
[[ -f "$ARNOLD_ROOT/plug-ins/mtoa.so" ]] || die "plug-ins/mtoa.so missing from the MtoA payload"
rm -rf "$ARNOLD_ROOT/docs" "$ARNOLD_ROOT/license/installer"
find "$ARNOLD_ROOT/license" -maxdepth 1 -name 'ArnoldLicensing-*.run' -delete 2> /dev/null || true
for t in kick maketx noice oslc oslinfo lmutil rlmutil ArnoldLicenseManager; do
    [[ -f "$ARNOLD_ROOT/bin/$t" ]] && chmod +x "$ARNOLD_ROOT/bin/$t"
done
cat > "$ARNOLD_ROOT/mtoa.mod" <<EOF
+ mtoa any $ARNOLD_ROOT
PATH +:= bin
MAYA_CUSTOM_TEMPLATE_PATH +:= scripts/mtoa/ui/templates
MAYA_SCRIPT_PATH +:= scripts/mtoa/mel
MAYA_RENDER_DESC_PATH += $ARNOLD_ROOT
EOF
cp "$ARNOLD_ROOT/mtoa.mod" "$MODULES_DIR/mtoa.mod"

# Thin-client product information: MtoA's bin/ProductInformation.pit carries
# the Arnold product key. Without it CLM fails with "product key not found
# (44)" and Arnold renders with a watermark even when a license server answers.
[[ -f "$ARNOLD_ROOT/bin/ProductInformation.pit" ]] || die "bin/ProductInformation.pit missing from the MtoA payload"
cp "$ARNOLD_ROOT/bin/ProductInformation.pit" "$MAYA_LOCATION/lib/ProductInformation.pit"

# --- 6. Launchers ---------------------------------------------------------------
# Wrappers rather than symlinks: Maya's launchers derive the install root from
# the path they were invoked through. The RPM's %post symlinks are replaced.
launcher() {
    rm -f "/usr/local/bin/$1"
    printf '#!/bin/sh\nexec "%s" "$@"\n' "$2" > "/usr/local/bin/$1"
    chmod 755 "/usr/local/bin/$1"
}
launcher maya "$MAYA_LOCATION/bin/maya2023"
launcher Render "$MAYA_LOCATION/bin/Render"
launcher kick "$ARNOLD_ROOT/bin/kick"
# mayapy is an ELF binary, not a launcher script, so nothing puts Maya's lib/
# on LD_LIBRARY_PATH as bin/maya2023 does. MtoA 5.1's libai_renderview.so
# needs libQt5Sql.so.5 from there and has no RPATH, so loadPlugin('mtoa')
# fails in mayapy without it.
rm -f /usr/local/bin/mayapy
printf '#!/bin/sh\nexport LD_LIBRARY_PATH="%s/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"\nexec "%s/bin/mayapy" "$@"\n' \
    "$MAYA_LOCATION" "$MAYA_LOCATION" > /usr/local/bin/mayapy
chmod 755 /usr/local/bin/mayapy

log "Done: Maya $(du -sh "$MAYA_LOCATION" | cut -f1), MtoA $(du -sh "$ARNOLD_ROOT" | cut -f1)"
