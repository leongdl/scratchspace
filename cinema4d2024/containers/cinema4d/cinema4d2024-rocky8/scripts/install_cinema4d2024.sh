#!/usr/bin/env bash
# Installs Cinema 4D 2024.5.1 to /opt/maxon/cinema4dr2024.501, the folder
# Maxon's own post-install script uses, from the Makeself installer bind
# mounted at /installers. The installer is extracted without running that
# script (it copies from $PWD and needs a writable /opt/maxon), and this
# script does what it does: copy the tree and drop retargetbase.module.
set -euo pipefail
D=/opt/maxon/cinema4dr2024.501

sh_file=$(find /installers -maxdepth 2 -name 'Cinema4D_2024_2024.5.1_Linux.sh' | head -n 1)
[[ -n "$sh_file" ]] || { echo "No Cinema4D_2024_2024.5.1_Linux.sh in /installers" >&2; exit 1; }
mkdir -p /opt/maxon
sh "$sh_file" --noexec --nox11 --noprogress --nochown --target "$D"
rm -f "$D/bin/corelibs/retargetbase.module.xso64"

# The C++ SDK is not used by a render.
rm -f "$D/sdk.zip"
# Redshift (1.1 GB) is left out. On a 2 vCPU / 8 GiB worker its renderer
# fails to start (std::bad_alloc during renderer creation) and takes c4dpy
# and Commandline down with it, even for a Standard renderer scene. A GPU
# image would keep it and set redshift_LICENSE.
rm -rf "$D/bin/plugins/Redshift"
# On Linux, c4dpy is Commandline under another name: it runs as the Python
# interpreter when started as c4dpy (bin/resource/config.c4dpy.txt).
ln -s Commandline "$D/bin/c4dpy"
chmod -R a+rX "$D"
du -sh "$D"
