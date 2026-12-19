#!/usr/bin/env bash
# Installs Cinema 4D 2023.1.3 to /opt/maxon/cinema4dr2023.103, the folder
# Maxon's own post-install script uses, from the Makeself installer bind
# mounted at /installers. The installer is extracted without running that
# script (it copies from $PWD and needs a writable /opt/maxon), and this
# script does what it does: copy the tree (2023's script removes nothing).
set -euo pipefail
D=/opt/maxon/cinema4dr2023.103

sh_file=$(find /installers -maxdepth 2 -name 'Cinema4D_2023_2023.1.3_Linux.sh' | head -n 1)
[[ -n "$sh_file" ]] || { echo "No Cinema4D_2023_2023.1.3_Linux.sh in /installers" >&2; exit 1; }
mkdir -p /opt/maxon
sh "$sh_file" --noexec --nox11 --noprogress --nochown --target "$D"

# The C++ SDK is not used by a render.
rm -f "$D/sdk.zip"
# Redshift (873 MB) is left out. On a 2 vCPU / 8 GiB worker the 2024 build's
# Redshift failed to start (std::bad_alloc during renderer creation) and took
# c4dpy and Commandline down with it, even for a Standard renderer scene. A
# GPU image would keep it and set redshift_LICENSE.
rm -rf "$D/bin/plugins/Redshift"
# On Linux, c4dpy is Commandline under another name: it runs as the Python
# interpreter when started as c4dpy (bin/resource/config.c4dpy.txt).
ln -s Commandline "$D/bin/c4dpy"
chmod -R a+rX "$D"
du -sh "$D"
