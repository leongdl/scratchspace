#!/usr/bin/env bash
# Installs Houdini 18.5.408 to /opt/hfs18.5.408 with the /opt/hfs18.5 symlink,
# the path the Deadline 10 Houdini plugin expects by default
# (/opt/hfs18.5/bin/hython), from the archive bind mounted at /installers.
# The archive is extracted to /tmp and removed in the same layer.
set -euo pipefail

tgz=$(find /installers -maxdepth 2 -name 'houdini-18.5.408-linux_x86_64_gcc6.3.tar.gz' | head -n 1)
[[ -n "$tgz" ]] || { echo "No houdini-18.5.408-linux_x86_64_gcc6.3.tar.gz in /installers" >&2; exit 1; }
mkdir -p /tmp/houdini-installer
tar -xzf "$tgz" -C /tmp/houdini-installer
cd /tmp/houdini-installer/houdini-18.5.408-linux_x86_64_gcc6.3

# --accept-EULA takes the date of the EULA this installer ships (LICENSE_DATE
# in houdini.install). Only Houdini itself: no license server (the farm
# provides one), no desktop menus, engines or SideFX Labs. HQueue is off by
# default. 18.5's installer has no avahi or Unreal options.
./houdini.install --auto-install --accept-EULA 2020-05-05 --make-dir \
    --install-houdini --no-install-license --no-install-menus \
    --no-install-bin-symlink --install-hfs-symlink \
    --no-install-engine-maya --no-install-engine-unity \
    --no-install-sidefxlabs \
    /opt/hfs18.5.408
cd /
rm -rf /tmp/houdini-installer

# The offline help (about 1 GB) is not used by a render.
rm -rf /opt/hfs18.5.408/houdini/help
chmod -R a+rX /opt/hfs18.5.408
ls -ld /opt/hfs18.5 /opt/hfs18.5.408
du -sh /opt/hfs18.5.408
