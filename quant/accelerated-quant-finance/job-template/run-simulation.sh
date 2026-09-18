#!/usr/bin/env bash
#
# Price Black-Scholes surfaces through Open Job Description: one task per
# volatility, each computing a full moneyness x maturity grid, then a dependent
# Plot step that draws the price, delta and gamma surfaces plus the swept
# volatility dimension.
#
# The job template carries no docker knowledge; local-docker-wrap-env.yaml
# supplies WRAP_ACTIONS hooks that re-run each action inside the quant/aqf image
# with ./sessions bind mounted, so the slice CSVs, the combined CSV and the PNG
# all land back on the host.
#
# Nothing is downloaded: the pricing driver is built into the image.
#
# Which implementation runs is the first argument:
#   ./run-simulation.sh            # rust (the default; see the note below)
#   ./run-simulation.sh rust       # openjd       (Rust)   from $RUST_BIN
#   ./run-simulation.sh python     # openjd-cli   (Python) from $VENV/bin
#   ./run-simulation.sh path       # whichever openjd is already on PATH
#
# NOTE: rust is the reference implementation here. This job uses a step-level
# `let`, which openjd-rs resolves correctly inside a WRAP_ACTIONS hook but
# openjd-cli 0.7.5 does not -- it fails every task with
#   let binding 'slice_csv': Undefined variable: 'results_dir'
# The python target is kept for when that is fixed upstream; it warns first.
#
# Environment overrides:
#   IMAGE=quant/aqf              container image to run
#   VOL_PCT_RANGE=15,25,40       volatilities to price, whole percent (the sweep)
#   MONEYNESS=0.7:1.3:61         moneyness axis, min:max:steps
#   MATURITY=0.02:2.0:48         maturity axis in years, min:max:steps
#   SPOT=100  RATE=0.02          model inputs
#   OPTION_TYPE=call             call or put
#   BINARY=bs_surface_cpu        bs_surface_cpu or bs_surface_gpu
#   PLOT_VOL_PCT=                which slice to draw surfaces for; empty = middle
#   DOCKER_USER=<uid>:<gid>      defaults to the invoking user
#   KEEP_SESSIONS=1              pass --preserve so session dirs survive (default 1)
#   VENV=...  RUST_BIN=...       where to find the python / rust openjd

set -u -o pipefail

TEMPLATE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

JOB_TEMPLATE="$TEMPLATE_DIR/blackscholes-sweep-job.yaml"
WRAP_ENV="$TEMPLATE_DIR/local-docker-wrap-env.yaml"

# Session root. Everything mutable lives under here, and this whole directory is
# what gets bind mounted into the container. Not checked into git.
SESSIONS_DIR="$TEMPLATE_DIR/sessions"
RESULTS_DIR="$SESSIONS_DIR/results"
OUTPUT_DIR="$SESSIONS_DIR/output"
LOG_DIR="$SESSIONS_DIR/logs"

IMAGE="${IMAGE:-quant/aqf}"
SESSION_DIR="${SESSION_DIR:-/mnt/session}"
VOL_PCT_RANGE="${VOL_PCT_RANGE:-15,25,40}"
MONEYNESS="${MONEYNESS:-0.7:1.3:61}"
MATURITY="${MATURITY:-0.02:2.0:48}"
SPOT="${SPOT:-100.0}"
RATE="${RATE:-0.02}"
OPTION_TYPE="${OPTION_TYPE:-call}"
BINARY="${BINARY:-bs_surface_cpu}"
PLOT_VOL_PCT="${PLOT_VOL_PCT:-}"
DOCKER_USER="${DOCKER_USER:-$(id -u):$(id -g)}"
KEEP_SESSIONS="${KEEP_SESSIONS:-1}"

VENV="${VENV:-$HOME/work/openjd/.venv}"
RUST_BIN="${RUST_BIN:-$HOME/work/openjd/openjd-rs/target/release}"

die() { echo "error: $*" >&2; exit 1; }
note() { echo "==> $*"; }

# ------------------------------------------------------- implementation pick --
# Resolve the openjd executable for one implementation, failing early and
# specifically rather than letting `openjd: command not found` surface from
# inside a session.
resolve_openjd() {
    local impl="$1" dir="" hint=""

    case "$impl" in
        rust)   dir="$RUST_BIN" ; hint="set RUST_BIN=<openjd-rs>/target/release, or build it with: cargo build --release" ;;
        python) dir="$VENV/bin" ; hint="set VENV=<path to the venv with openjd-cli installed>"
                echo "warning: openjd-cli 0.7.5 cannot resolve a step-level 'let' inside a" >&2
                echo "         WRAP_ACTIONS hook; expect every task to fail. Use 'rust'." >&2 ;;
        path)   dir=""          ; hint="install openjd-cli, or put the openjd-rs binary on PATH" ;;
        *)      die "resolve_openjd: unknown implementation '$impl'" ;;
    esac

    if [ -n "$dir" ]; then
        OPENJD_EXE="$dir/openjd"
        [ -x "$OPENJD_EXE" ] || die "no openjd executable at $OPENJD_EXE
    $hint
    or run ./run-simulation.sh path to use whichever openjd is on PATH"
    else
        OPENJD_EXE="$(command -v openjd 2>/dev/null || true)"
        [ -n "$OPENJD_EXE" ] || die "no openjd found on PATH
    $hint"
    fi

    OPENJD_DIR="$dir"

    # openjd-cli implements --version; the Rust CLI does not, so fall back to
    # naming the binary rather than reporting nothing.
    OPENJD_VERSION="$("$OPENJD_EXE" --version 2>/dev/null | head -1)"
    [ -n "$OPENJD_VERSION" ] || OPENJD_VERSION="(no --version flag; openjd-rs does not implement one)"
}

# ---------------------------------------------------------------- preflight --
preflight() {
    command -v docker >/dev/null 2>&1 || die "docker not found on PATH"
    docker info >/dev/null 2>&1 || die "the docker daemon is not reachable"

    docker image inspect "$IMAGE" >/dev/null 2>&1 \
        || die "image '$IMAGE' not found. Build it first, from the parent directory:
    cd $(cd "$TEMPLATE_DIR/.." && pwd)
    docker build -t $IMAGE ."

    # The pricing driver and the plotter are both added by the parent Dockerfile;
    # an older image would run every task and then fail at the plot, or not run at
    # all. Check both up front.
    for tool in "$BINARY" aqf-plot; do
        docker run --rm --entrypoint bash "$IMAGE" -c "command -v $tool >/dev/null" 2>/dev/null \
            || die "image '$IMAGE' has no $tool. Rebuild it:
    cd $(cd "$TEMPLATE_DIR/.." && pwd)
    docker build -t $IMAGE ."
    done

    [ -f "$JOB_TEMPLATE" ] || die "missing job template: $JOB_TEMPLATE"
    [ -f "$WRAP_ENV" ]     || die "missing wrap environment: $WRAP_ENV"

    mkdir -p "$RESULTS_DIR" "$OUTPUT_DIR" "$LOG_DIR"
}

# --------------------------------------------------------------------- sweep --
# $1 = impl label (rust|python|path)
sweep_with() {
    local impl="$1"
    local log="$LOG_DIR/sweep-$impl.log"

    resolve_openjd "$impl"
    local bindir="$OPENJD_DIR"

    # Note: bash 4.2 treats "${arr[@]}" on an empty array as unbound under
    # `set -u`, hence the ${arr[@]+...} guards below.
    local preserve=()
    [ "$KEEP_SESSIONS" = "1" ] && preserve=(--preserve)

    rm -f "$OUTPUT_DIR/$impl"-*
    rm -rf "$RESULTS_DIR/$impl"

    note "$impl: using $OPENJD_EXE"
    note "$impl: version $OPENJD_VERSION"
    note "$impl: pricing $OPTION_TYPE surfaces, sigma = ${VOL_PCT_RANGE}%"
    note "$impl: moneyness $MONEYNESS, maturity $MATURITY, spot $SPOT, rate $RATE  (log: $log)"

    {
        echo "implementation: $impl"
        echo "openjd:         $OPENJD_EXE"
        echo "version:        $OPENJD_VERSION"
        echo "sweep:          vol% $VOL_PCT_RANGE"
        echo "grid:           moneyness $MONEYNESS   maturity $MATURITY"
        echo "model:          spot $SPOT  rate $RATE  $OPTION_TYPE   driver: $BINARY"
        echo "image:          $IMAGE"
        echo "started:        $(date -Is)"
        echo "----------------------------------------------------------------"
    } > "$log"

    # Neither CLI exposes a session-directory flag; both derive the session root
    # from the system temp dir on POSIX, so TMPDIR is what puts session working
    # directories under ./sessions rather than in /tmp.
    local start end rc
    start=$(date +%s)
    (
        export TMPDIR="$SESSIONS_DIR"
        [ -n "$bindir" ] && PATH="$bindir:$PATH"
        [ -d "$VENV/bin" ] && PATH="$PATH:$VENV/bin"
        export PATH
        openjd run "$JOB_TEMPLATE" \
            --environment "$WRAP_ENV" \
            --step Plot --run-dependencies \
            -p "HostSessionsDir=$SESSIONS_DIR" \
            -p "SessionDir=$SESSION_DIR" \
            -p "Image=$IMAGE" \
            -p "DockerUser=$DOCKER_USER" \
            -p "VolPctRange=$VOL_PCT_RANGE" \
            -p "MoneynessRange=$MONEYNESS" \
            -p "MaturityRange=$MATURITY" \
            -p "Spot=$SPOT" \
            -p "Rate=$RATE" \
            -p "OptionType=$OPTION_TYPE" \
            -p "Binary=$BINARY" \
            -p "PlotVolPct=$PLOT_VOL_PCT" \
            -p "RunPrefix=$impl" \
            ${preserve[@]+"${preserve[@]}"} \
            --verbose
    ) >> "$log" 2>&1
    rc=$?
    end=$(date +%s)

    echo "EXIT:$rc SECONDS:$((end - start))" >> "$log"

    # A zero exit code is not proof the sweep happened — check the artifacts.
    # Every task must have left a slice, and the combined CSV and PNG must exist.
    local slices=0 pngs=0 points=0
    local csv="$OUTPUT_DIR/$impl-surfaces.csv" png="$OUTPUT_DIR/$impl-surfaces.png"
    [ -d "$RESULTS_DIR/$impl" ] && slices=$(find "$RESULTS_DIR/$impl" -name 'vol-*.csv' | wc -l)
    [ -s "$csv" ] && points=$(( $(wc -l < "$csv") - 1 ))
    # -size +1k so a truncated or empty PNG does not count.
    pngs=$(find "$OUTPUT_DIR" -maxdepth 1 -name "$impl-surfaces.png" -size +1k | wc -l)

    if [ "$rc" -eq 0 ] && [ -s "$csv" ] && [ "$slices" -gt 0 ] && [ "$pngs" -eq 1 ]; then
        note "$impl: OK  $((end - start))s  $slices vol slices, $points grid points"
        note "$impl: plot $png"
        [ -s "$OUTPUT_DIR/$impl-summary.txt" ] && sed 's/^/      /' "$OUTPUT_DIR/$impl-summary.txt"
        RESULTS+=("$impl|PASS|$((end - start))|$slices|$points|$log")
    else
        note "$impl: FAILED  rc=$rc  $((end - start))s  slices=$slices png=$pngs  see $log"
        RESULTS+=("$impl|FAIL|$((end - start))|$slices|$points|$log")
    fi
}

# ---------------------------------------------------------------------- main --
TARGET="${1:-rust}"

case "$TARGET" in
    python|rust|path) ;;
    both)
        die "'both' is not offered: openjd-cli 0.7.5 cannot run this job (step-level let).
    Use ./run-simulation.sh rust"
        ;;
    -h|--help)
        sed -n '2,40p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
        exit 0
        ;;
    *)
        die "unknown target '$TARGET' (expected rust, python, or path)"
        ;;
esac

preflight

RESULTS=()
sweep_with "$TARGET"

echo
printf '%-8s %-6s %8s %7s %9s  %s\n' IMPL RESULT SECONDS SLICES POINTS LOG
failures=0
for row in ${RESULTS[@]+"${RESULTS[@]}"}; do
    IFS='|' read -r impl status secs slices points log <<< "$row"
    printf '%-8s %-6s %8s %7s %9s  %s\n' "$impl" "$status" "$secs" "$slices" "$points" "$log"
    [ "$status" = PASS ] || failures=$((failures + 1))
done

exit $((failures > 0))
