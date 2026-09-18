#!/usr/bin/env bash
#
# Run the qlib Alpha158 parameter sweep through Open Job Description:
# Prepare (fetch the dataset) -> Train (one task per configuration) -> Plot
# (images plus a stitched movie).
#
# The job template carries no docker knowledge; local-docker-wrap-env.yaml supplies
# WRAP_ACTIONS hooks that re-run each action inside the quant/qlib image with
# ./sessions bind mounted, so the dataset, the per-point metrics and the images all
# land back on the host.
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
#   let binding 'tag': Undefined variable: 'results_dir'
# The python target is kept for when that is fixed upstream; it warns first.
#
# Environment overrides:
#   IMAGE=quant/qlib             container image to run
#   DEPTH_RANGE=4,6,8            LightGBM max_depth values (model complexity)
#   TOPK_RANGE=10,30,50          portfolio breadth values
#   NDROP_RANGE=5                turnover values; 2+ makes the movie frame over it
#   TRAIN_SPAN / VALID_SPAN / TEST_SPAN    date segments as START:END
#   DATASET=qlib_data_simple     qlib_data_simple (51 MB) or qlib_data (240 MB)
#   PLOT_METRIC=...              metric for the headline heatmap and the movie
#   MOVIE_FPS=12                 movie frame rate
#   DOCKER_USER=<uid>:<gid>      defaults to the invoking user
#   KEEP_SESSIONS=1              pass --preserve so session dirs survive (default 1)
#   VENV=...  RUST_BIN=...       where to find the python / rust openjd

set -u -o pipefail

TEMPLATE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

JOB_TEMPLATE="$TEMPLATE_DIR/qlib-sweep-job.yaml"
WRAP_ENV="$TEMPLATE_DIR/local-docker-wrap-env.yaml"

# Session root. Everything mutable lives under here, and this whole directory is
# what gets bind mounted into the container. Not checked into git.
SESSIONS_DIR="$TEMPLATE_DIR/sessions"
DATA_DIR="$SESSIONS_DIR/data"
RESULTS_DIR="$SESSIONS_DIR/results"
OUTPUT_DIR="$SESSIONS_DIR/output"
LOG_DIR="$SESSIONS_DIR/logs"

IMAGE="${IMAGE:-quant/qlib}"
SESSION_DIR="${SESSION_DIR:-/mnt/session}"
DEPTH_RANGE="${DEPTH_RANGE:-4,6,8}"
TOPK_RANGE="${TOPK_RANGE:-10,30,50}"
NDROP_RANGE="${NDROP_RANGE:-5}"
TRAIN_SPAN="${TRAIN_SPAN:-2012-01-01:2015-12-31}"
VALID_SPAN="${VALID_SPAN:-2016-01-01:2016-12-31}"
TEST_SPAN="${TEST_SPAN:-2017-01-01:2018-12-31}"
DATASET="${DATASET:-qlib_data_simple}"
PLOT_METRIC="${PLOT_METRIC:-1day.excess_return_with_cost.information_ratio}"
MOVIE_FPS="${MOVIE_FPS:-12}"
DOCKER_USER="${DOCKER_USER:-$(id -u):$(id -g)}"
KEEP_SESSIONS="${KEEP_SESSIONS:-1}"

VENV="${VENV:-$HOME/work/openjd/.venv}"
RUST_BIN="${RUST_BIN:-$HOME/work/openjd/openjd-rs/target/release}"

die() { echo "error: $*" >&2; exit 1; }
note() { echo "==> $*"; }

# ------------------------------------------------------- implementation pick --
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

    # qlib-sweep and qlib-plot are added by the parent Dockerfile, and ffmpeg is
    # what stitches the movie. An older image would train every point and then fail
    # at the plot, so check all three up front.
    for tool in qlib-sweep qlib-plot ffmpeg; do
        docker run --rm --entrypoint bash "$IMAGE" -c "command -v $tool >/dev/null" 2>/dev/null \
            || die "image '$IMAGE' has no $tool. Rebuild it:
    cd $(cd "$TEMPLATE_DIR/.." && pwd)
    docker build -t $IMAGE ."
    done

    [ -f "$JOB_TEMPLATE" ] || die "missing job template: $JOB_TEMPLATE"
    [ -f "$WRAP_ENV" ]     || die "missing wrap environment: $WRAP_ENV"

    mkdir -p "$DATA_DIR" "$RESULTS_DIR" "$OUTPUT_DIR" "$LOG_DIR"
}

# --------------------------------------------------------------------- sweep --
sweep_with() {
    local impl="$1"
    local log="$LOG_DIR/sweep-$impl.log"

    resolve_openjd "$impl"
    local bindir="$OPENJD_DIR"

    local preserve=()
    [ "$KEEP_SESSIONS" = "1" ] && preserve=(--preserve)

    # The dataset under data/ is deliberately NOT cleared: it is shared, immutable
    # and takes a download to replace. Only this run's own outputs go.
    rm -f "$OUTPUT_DIR/$impl"-*
    rm -rf "$RESULTS_DIR/$impl"

    note "$impl: using $OPENJD_EXE"
    note "$impl: version $OPENJD_VERSION"
    note "$impl: sweeping depth=$DEPTH_RANGE x topk=$TOPK_RANGE x n_drop=$NDROP_RANGE"
    note "$impl: train $TRAIN_SPAN  valid $VALID_SPAN  test $TEST_SPAN  (log: $log)"

    {
        echo "implementation: $impl"
        echo "openjd:         $OPENJD_EXE"
        echo "version:        $OPENJD_VERSION"
        echo "sweep:          depth $DEPTH_RANGE  topk $TOPK_RANGE  n_drop $NDROP_RANGE"
        echo "spans:          train $TRAIN_SPAN  valid $VALID_SPAN  test $TEST_SPAN"
        echo "dataset:        $DATASET   metric: $PLOT_METRIC"
        echo "image:          $IMAGE"
        echo "started:        $(date -Is)"
        echo "----------------------------------------------------------------"
    } > "$log"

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
            -p "DepthRange=$DEPTH_RANGE" \
            -p "TopkRange=$TOPK_RANGE" \
            -p "NDropRange=$NDROP_RANGE" \
            -p "TrainSpan=$TRAIN_SPAN" \
            -p "ValidSpan=$VALID_SPAN" \
            -p "TestSpan=$TEST_SPAN" \
            -p "DatasetName=$DATASET" \
            -p "PlotMetric=$PLOT_METRIC" \
            -p "MovieFps=$MOVIE_FPS" \
            -p "RunPrefix=$impl" \
            ${preserve[@]+"${preserve[@]}"} \
            --verbose
    ) >> "$log" 2>&1
    rc=$?
    end=$(date +%s)

    echo "EXIT:$rc SECONDS:$((end - start))" >> "$log"

    # A zero exit code is not proof the sweep happened — check the artifacts. Every
    # task must have left a metrics file, and the images must exist.
    local points=0 images=0 movie=0
    [ -d "$RESULTS_DIR/$impl" ] && points=$(find "$RESULTS_DIR/$impl" -name 'metrics-*.json' | wc -l)
    # -size +1k so a truncated or empty PNG does not count.
    images=$(find "$OUTPUT_DIR" -maxdepth 1 -name "$impl-*.png" -size +1k | wc -l)
    [ -s "$OUTPUT_DIR/$impl-surface.mp4" ] && movie=1

    if [ "$rc" -eq 0 ] && [ "$points" -gt 0 ] && [ "$images" -ge 3 ]; then
        note "$impl: OK  $((end - start))s  $points points, $images images, movie=$movie"
        find "$OUTPUT_DIR" -maxdepth 1 -name "$impl-*" \( -name '*.png' -o -name '*.mp4' \) \
            -printf '      %f  %s bytes\n' | sort
        [ -s "$OUTPUT_DIR/$impl-summary.txt" ] && sed -n '/max_depth/,$p' "$OUTPUT_DIR/$impl-summary.txt" | sed 's/^/      /'
        RESULTS+=("$impl|PASS|$((end - start))|$points|$images|$movie|$log")
    else
        note "$impl: FAILED  rc=$rc  $((end - start))s  points=$points images=$images  see $log"
        RESULTS+=("$impl|FAIL|$((end - start))|$points|$images|$movie|$log")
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
printf '%-8s %-6s %8s %7s %7s %6s  %s\n' IMPL RESULT SECONDS POINTS IMAGES MOVIE LOG
failures=0
for row in ${RESULTS[@]+"${RESULTS[@]}"}; do
    IFS='|' read -r impl status secs points images movie log <<< "$row"
    printf '%-8s %-6s %8s %7s %7s %6s  %s\n' "$impl" "$status" "$secs" "$points" "$images" "$movie" "$log"
    [ "$status" = PASS ] || failures=$((failures + 1))
done

exit $((failures > 0))
