#!/usr/bin/env bash
# Installs Maya 2019 and the MtoA 3.1 release (Arnold 5.2) bundled in the Maya
# archive. Runs as root inside docker build with the installers context at
# /installers.
set -euo pipefail

log() { printf '[install_maya2019] %s\n' "$*"; }
die() { printf '[install_maya2019] ERROR: %s\n' "$*" >&2; exit 1; }

MAYA_LOCATION=/usr/autodesk/maya2019
ARNOLD_ROOT=/usr/autodesk/arnold/maya2019
MODULES_DIR=/usr/autodesk/modules/maya/2019
PIT_DIR=/var/opt/Autodesk/Adlm/Maya2019

shopt -s nullglob
archives=(/installers/Autodesk_Maya_2019*_Linux_64bit.tgz /installers/*/Autodesk_Maya_2019*_Linux_64bit.tgz)
shopt -u nullglob
[[ ${#archives[@]} -gt 0 ]] || die "No Autodesk_Maya_2019*_Linux_64bit.tgz under /installers"
archive=${archives[-1]}
log "Installing from $archive"

work=$(mktemp -d /tmp/maya2019.XXXXXX)
trap 'rm -rf "$work"' EXIT

# --- 1. Extract only the pieces a render node needs --------------------------
# The 2019 archive is flat (no Packages/ folder). Bifrost, Substance, the
# FlexNet license server RPM and the setup GUI are left out. The adlm RPMs
# carry the FlexNet client that network licensing uses.
tar -xzf "$archive" -C "$work" --wildcards \
    'Maya2019_64-2019.0-*.x86_64.rpm' \
    'adlmapps14-*.x86_64.rpm' \
    'adlmflexnetclient-*.x86_64.rpm' \
    'package.zip'

# --- 2. RPMs -----------------------------------------------------------------
# --nodeps: the Maya RPM requires a few CentOS 6-era package names that CentOS 7
# provides under other names; verify.sh checks the real shared-library deps.
log "Installing the adlm RPMs"
rpm -Uvh --nodeps --force "$work"/adlm*.rpm || log "adlm %post warnings (expected)"
log "Installing the Maya RPM (without Examples and docs)"
rpm -Uvh --nodeps --force \
    --excludepath "$MAYA_LOCATION/Examples" \
    --excludepath "$MAYA_LOCATION/docs" \
    "$work"/Maya2019_64-*.rpm || log "Maya %post warnings (expected)"
rpm -q Maya2019_64 > /dev/null || die "Maya2019_64 is not installed"
[[ -x "$MAYA_LOCATION/bin/maya.bin" ]] || die "$MAYA_LOCATION/bin/maya.bin is missing"
rm -f "$work"/*.rpm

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

# --- 4. Network licensing -----------------------------------------------------
# A render node reads the license server from ADSKFLEX_LICENSE_FILE at run time.
# The 2019 archive has no MayaConfig.pit and the adlm RPMs no adlmreg; neither
# is needed, since maya -batch and mayapy ask for no Maya license. The
# thin-client XML tells AdLM where MtoA's product information file is.
mkdir -p "$PIT_DIR" /var/flexlm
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

# --- 5. MtoA 3.1 (Arnold 5.2) --------------------------------------------------
# Same result as the archive's unix_installer.py in silent mode, but into the
# same folder layout as the other Maya images rather than /opt/solidangle.
# Maya 2019 ships its own rendererDesc/arnoldRenderer.xml, so (like the
# installer) it is not copied.
log "Installing MtoA into $ARNOLD_ROOT"
mkdir -p "$ARNOLD_ROOT" "$MODULES_DIR"
unzip -q "$work/package.zip" -d "$ARNOLD_ROOT"
rm -f "$work/package.zip"
[[ -f "$ARNOLD_ROOT/plug-ins/mtoa.so" ]] || die "plug-ins/mtoa.so missing from the MtoA payload"
rm -rf "$ARNOLD_ROOT/docs"
for t in kick maketx noice oslc oslinfo lmutil rlmutil license/pitreg; do
    [[ -f "$ARNOLD_ROOT/bin/$t" ]] && chmod +x "$ARNOLD_ROOT/bin/$t"
    [[ -f "$ARNOLD_ROOT/$t" ]] && chmod +x "$ARNOLD_ROOT/$t"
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
# the Arnold product key for CLM network licensing.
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
launcher maya "$MAYA_LOCATION/bin/maya"
launcher mayapy "$MAYA_LOCATION/bin/mayapy"
launcher Render "$MAYA_LOCATION/bin/Render"
launcher kick "$ARNOLD_ROOT/bin/kick"

log "Done: Maya $(du -sh "$MAYA_LOCATION" | cut -f1), MtoA $(du -sh "$ARNOLD_ROOT" | cut -f1)"
