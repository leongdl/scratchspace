#!/usr/bin/env bash
# Installs Houdini 19.0.455 to /opt/hfs19.0.455 with the /opt/hfs19.0 symlink,
# the path the Deadline 10 Houdini plugin expects by default
# (/opt/hfs19.0/bin/hython), from the archive bind mounted at /installers.
# The archive is extracted to /tmp and removed in the same layer.
set -euo pipefail

tgz=$(find /installers -maxdepth 2 -name 'houdini-19.0.455-linux_x86_64_gcc9.3.tar.gz' | head -n 1)
[[ -n "$tgz" ]] || { echo "No houdini-19.0.455-linux_x86_64_gcc9.3.tar.gz in /installers" >&2; exit 1; }
mkdir -p /tmp/houdini-installer
tar -xzf "$tgz" -C /tmp/houdini-installer
cd /tmp/houdini-installer/houdini-19.0.455-linux_x86_64_gcc9.3

# --accept-EULA takes the date of the EULA this installer ships (LICENSE_DATE
# in houdini.install). Only Houdini itself: no license server (the farm
# provides one), no desktop menus, engines or SideFX Labs. HQueue is off by
# default.
./houdini.install --auto-install --accept-EULA 2021-10-13 --make-dir \
    --install-houdini --no-install-license --no-install-avahi --no-install-menus \
    --no-install-bin-symlink --install-hfs-symlink \
    --no-install-engine-maya --no-install-engine-unity --no-install-engine-unreal \
    --no-install-sidefxlabs \
    /opt/hfs19.0.455
cd /
rm -rf /tmp/houdini-installer

# The offline help (about 1 GB) is not used by a render.
rm -rf /opt/hfs19.0.455/houdini/help
chmod -R a+rX /opt/hfs19.0.455
ls -ld /opt/hfs19.0 /opt/hfs19.0.455
du -sh /opt/hfs19.0.455
