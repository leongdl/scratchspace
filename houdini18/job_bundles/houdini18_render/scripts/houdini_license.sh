#!/usr/bin/env bash
# Points Houdini's license client (hserver) at the license server in
# SESI_LMHOST and prints what it reports. Run inside the container before
# hython. SESI_LMHOST holds one or more "host:port" (or "http://host:port")
# entries separated by ";" or ","; on a service-managed fleet the worker sets
# it for usage-based licensing.
#
# Without SESI_LMHOST this does nothing, and hserver falls back to its saved
# settings (~/.sesi_licenses.pref) or a server on the local network.
set -uo pipefail

if [[ -z "${SESI_LMHOST:-}" ]]; then
    echo "[license] SESI_LMHOST is not set; hserver uses its own settings"
    exit 0
fi
servers=""
IFS=';,' read -r -a entries <<< "$SESI_LMHOST"
for e in "${entries[@]}"; do
    e=${e// /}
    [[ -n "$e" ]] || continue
    [[ "$e" == *://* ]] || e="http://$e"
    servers+="$e;"
done
# Houdini 18.5's `hserver -S` needs a running hserver ("No hserver found
# running at http://127.0.0.1:1714"), so start the daemon first; it reads
# SESI_LMHOST itself, and does nothing when one is already running.
hserver
for _ in $(seq 20); do hserver -l > /dev/null 2>&1 && break; sleep 0.5; done
echo "[license] hserver -S \"$servers\""
hserver -S "$servers"
# hserver answers its own status; this is what Houdini sees.
hserver -l 2>&1 | sed 's/^/[license] /'
exit 0
