#!/usr/bin/env bash
# Fills HOME with what Cinema 4D builds on its first start: the description
# caches under Maxon/bin_*/ and the index of Maxon's online asset database
# (about 90 MB, from assets.maxon.net) under Maxon/_assetcache/. Both happen
# before the license check, so no license is needed. Without them every
# container downloads the index at start-up, a render waits on it for
# minutes, and a render started from a Python plugin (the Deadline 10
# Cinema4DBatch plugin) never finishes. Needs network access during the
# build. Commandline is stopped once the cache stops growing.
set -uo pipefail
mkdir -p "$HOME"
Commandline < /dev/null > /tmp/warm.log 2>&1 &
pid=$!
last=-1 same=0
for _ in $(seq 1 60); do
    sleep 5
    size=$(du -sb "$HOME/Maxon" 2> /dev/null | cut -f1)
    size=${size:-0}
    if [[ $size -eq $last && -n $(find "$HOME/Maxon/_assetcache" -name index 2> /dev/null) ]]; then
        same=$((same + 1))
        [[ $same -ge 4 ]] && break
    else
        same=0
    fi
    last=$size
done
kill "$pid" 2> /dev/null; sleep 2; kill -9 "$pid" 2> /dev/null
wait "$pid" 2> /dev/null
grep -h -E 'asset database|Error running authentication' /tmp/warm.log | head -n 3
rm -f /tmp/warm.log
du -sh "$HOME/Maxon"
[[ -n $(find "$HOME/Maxon/_assetcache" -name index) ]] || { echo "[warm] FAIL no asset database index"; exit 1; }
chmod -R a+rwX "$HOME"
echo "[warm] cached $(find "$HOME/Maxon" -type f | wc -l) files"
