#!/usr/bin/env bash
# Installs Nuke 13.2v6 to /usr/local/Nuke13.2v6, the path the Deadline 10 Nuke
# plugin expects by default, from the archive bind mounted at /installers.
# The .run is extracted to /tmp and removed in the same layer.
set -euo pipefail

run=$(find /installers -maxdepth 2 -name 'Nuke13.2v6-linux-x86_64.run' | head -n 1)
if [[ -z "$run" ]]; then
    tgz=$(find /installers -maxdepth 2 -name 'Nuke13.2v6-linux-x86_64.tgz' | head -n 1)
    [[ -n "$tgz" ]] || { echo "No Nuke13.2v6-linux-x86_64.tgz or .run in /installers" >&2; exit 1; }
    mkdir -p /tmp/nuke-installer
    tar -xzf "$tgz" -C /tmp/nuke-installer
    run=/tmp/nuke-installer/Nuke13.2v6-linux-x86_64.run
fi

# The .run installer accepts the EULA non-interactively and creates
# /usr/local/Nuke13.2v6.
bash "$run" --prefix=/usr/local --accept-foundry-eula
rm -rf /tmp/nuke-installer

# The offline HTML docs (670 MB) are not used by a render.
rm -rf /usr/local/Nuke13.2v6/Documentation
chmod -R a+rX /usr/local/Nuke13.2v6
ls -d /usr/local/Nuke13.2v6
du -sh /usr/local/Nuke13.2v6
