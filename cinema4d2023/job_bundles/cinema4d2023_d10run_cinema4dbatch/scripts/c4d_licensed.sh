#!/usr/bin/env bash
# Runs a Cinema 4D 2023 command (Commandline, c4dpy, or d10run starting them)
# inside the container, retrying when the RLM license checkout fails.
#
#   c4d_licensed.sh CMD [ARGS...]
#
# Cinema 4D 2023 does not hand g_licenseServerRLM to its RLM client the way
# 2024 does: it only finds the server in RLM_LICENSE (port@host), which this
# script sets from g_licenseServerRLM (host:port). Even then the checkout
# from the usage-based license server fails on some starts with "No
# available licenses to choose." followed by an interactive "Enter RLM
# Settings" prompt. The command runs under a pseudo-terminal, so Cinema 4D
# prints that prompt at once instead of buffering it; the attempt is then
# killed and started again, up to C4D_LICENSE_TRIES times (default 40). An
# attempt that prints nothing for C4D_LICENSE_STALL seconds (default 120)
# before it is past the license check is treated the same way: some starts
# hang there with no prompt.
# Exit status: the command's, or 75 when no attempt got a license.
set -uo pipefail
[[ $# -ge 1 ]] || { echo "usage: $0 CMD [ARGS...]" >&2; exit 2; }

if [[ -z ${RLM_LICENSE:-} && ${g_licenseServerRLM:-} == *:* ]]; then
    export RLM_LICENSE="${g_licenseServerRLM##*:}@${g_licenseServerRLM%:*}"
fi
export RLM_CONNECT_TIMEOUT=${RLM_CONNECT_TIMEOUT:-30}

cmd=$(printf '%q ' "$@")
tries=${C4D_LICENSE_TRIES:-40}
stall=${C4D_LICENSE_STALL:-120}
fifo=$(mktemp -u /tmp/c4d_licensed.XXXXXX)
for ((i = 1; i <= tries; i++)); do
    mkfifo "$fifo"
    # Its own session, so the whole attempt (and what it started) can be killed.
    setsid script -q -e -c "$cmd" /dev/null < /dev/null > "$fifo" 2>&1 &
    pid=$!
    prompted=0
    started=0
    while :; do
        IFS= read -r -t "$stall" line
        rs=$?
        if [[ $rs -ne 0 ]]; then
            # Timed out (status > 128) or end of output.
            if [[ $rs -gt 128 && $started == 0 ]]; then
                prompted=3
                break
            fi
            [[ $rs -gt 128 && -e /proc/$pid ]] && continue
            break
        fi
        line=${line%$'\r'}
        printf '%s\n' "$line"
        case $line in
        *"Enter RLM Settings"*)
            prompted=1
            break
            ;;
        *"Enter the license method"*)
            # No license server at all: retrying cannot help.
            prompted=2
            break
            ;;
        *"Loading Project"* | *"[path-mapping]"* | *"[license] version"* | *"[make_scene]"* | *"Connected to Cinema 4D"* | *"C4D END"*)
            # Past the license check: from here a quiet stretch is work, not a stall.
            started=1
            ;;
        esac
    done < "$fifo"
    if [[ $prompted != 0 ]]; then
        kill -TERM -- "-$pid" 2> /dev/null
        sleep 2
        kill -KILL -- "-$pid" 2> /dev/null
        pkill -KILL -x Commandline 2> /dev/null
        pkill -KILL -x c4dpy 2> /dev/null
        wait "$pid" 2> /dev/null
        rm -f "$fifo"
        case $prompted in
        2)
            echo "[license] FAILED: no license server (set g_licenseServerRLM=host:port)"
            exit 75
            ;;
        3) echo "[license] attempt $i of $tries: no output for $stall s during start-up (license check stalled)" ;;
        *) echo "[license] attempt $i of $tries: no license from ${RLM_LICENSE:-?}; Cinema 4D stopped at its license prompt" ;;
        esac
        sleep 5
        continue
    fi
    wait "$pid"
    rc=$?
    rm -f "$fifo"
    [[ $i -gt 1 ]] && echo "[license] licensed on attempt $i of $tries"
    exit $rc
done
echo "[license] FAILED: no license after $tries attempts"
exit 75
