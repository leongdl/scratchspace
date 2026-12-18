#!/usr/bin/env bash
# Installs Nuke 12.2v9 to /usr/local/Nuke12.2v9 (the Deadline 10 Nuke plugin
# expects 12.2v3; Dockerfile.d10run links that path), from the archive bind
# mounted at /installers.
# The .run is extracted to /tmp and removed in the same layer.
set -euo pipefail

run=$(find /installers -maxdepth 2 -name 'Nuke12.2v9-linux-x86_64.run' | head -n 1)
if [[ -z "$run" ]]; then
    tgz=$(find /installers -maxdepth 2 -name 'Nuke12.2v9-linux-x86_64.tgz' | head -n 1)
    [[ -n "$tgz" ]] || { echo "No Nuke12.2v9-linux-x86_64.tgz or .run in /installers" >&2; exit 1; }
    mkdir -p /tmp/nuke-installer
    tar -xzf "$tgz" -C /tmp/nuke-installer
    run=/tmp/nuke-installer/Nuke12.2v9-linux-x86_64.run
fi

# The .run installer accepts the EULA non-interactively and creates
# /usr/local/Nuke12.2v9.
bash "$run" --prefix=/usr/local --accept-foundry-eula
rm -rf /tmp/nuke-installer

# The offline HTML docs, if the installer has them, are not used by a render.
rm -rf /usr/local/Nuke12.2v9/Documentation
chmod -R a+rX /usr/local/Nuke12.2v9
ls -d /usr/local/Nuke12.2v9
du -sh /usr/local/Nuke12.2v9
