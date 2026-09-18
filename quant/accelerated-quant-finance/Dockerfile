# NVIDIA/accelerated-quant-finance -- Black-Scholes / Greeks via C++ stdpar
# (workload 3).
#
# Needs no input data: BlackScholes_main.cpp builds its own 3D option grid from
# a fixed seed (srand(5347)), 40 vol x 3650 maturity x 60 moneyness = 8,760,000
# options. The grid is compile-time constants at the top of that file, so
# resizing the sweep means editing them and rebuilding, not passing arguments.
#
# Shipped grid: moneyness -0.40..+0.19 of S0=100, maturity 0.5..10.5y, vol
# 0.10..0.49 flat. Note this is Black-Scholes only -- there is no Heston model
# and no vol-of-vol parameter in this sample, so the third axis is plain
# volatility. pnl.cpp is the path-simulation half (PNL surface over horizons).
# Report target: price/greeks surfaces plus CPU-vs-GPU timings.
#
#   docker build -t quant/aqf .
#   docker run --gpus all --rm -it quant/aqf BlackScholes_gpu
#   docker run --rm -it quant/aqf BlackScholes_cpu    # no GPU needed
#
# make builds four binaries: BlackScholes_{gpu,cpu} and pnl_{gpu,cpu}. The _gpu
# pair needs --gpus all; the _cpu pair is -stdpar=multicore and honours
# OMP_NUM_THREADS, which makes the two directly comparable on the same source.
# That pairing is the point of the sample.
#
# nvhpc is what supplies nvc++; a plain nvidia/cuda image cannot build this,
# because it has no stdpar GPU offload.

# Upstream's Dockerfile pins 23.11 (CUDA 11.8 + 12.3), whose newest target is
# cc90 -- that build cannot run on Blackwell at all. This defaults to 26.5
# (CUDA 12.9 + 13.2), which supports cc35 through cc121.
ARG NVHPC_TAG=26.5-devel-cuda_multi-ubuntu22.04
FROM nvcr.io/nvidia/nvhpc:${NVHPC_TAG}

# Pinned to NVIDIA/accelerated-quant-finance main @ 2026-09.
ARG AQF_REF=119e4f2d5560ba77797435b7f13ebe6fffe0526e

# Explicit arch list rather than the Makefile's -gpu=ccall. Two reasons: ccall on
# 26.5 means 18 architectures including deprecated cc35/cc50, which is a long
# compile for archs nobody runs; and nvc++ embeds no PTX, so the set below is
# exactly the set of GPUs the binaries can run on -- there is no JIT fallback.
#
#   cc80  A100                     cc90  H100/H200 (Hopper)
#   cc86  A10/A10G (Ampere)        cc100 B200 (datacenter Blackwell)
#   cc89  L4/L40S (Ada)            cc120 RTX PRO 6000 Blackwell (EC2 G7e)
#
# Minor versions are covered upward within a major: cc86 also runs sm_87/88,
# cc120 also runs sm_121. Trim this list to shorten builds if you know your
# target, or widen it if you add older hardware (cc70 Volta, cc75 Turing).
ARG GPU_ARCHS=cc80,cc86,cc89,cc90,cc100,cc120

# Pin device compilation to the older of the two CUDA toolkits 26.5 bundles.
# CUDA 13 removed the 4-argument cudaMemPrefetchAsync(ptr, bytes, device, stream)
# that BlackScholes_main.cpp calls -- it now takes a cudaMemLocation struct -- so
# the default 13.2 fails with 5 errors. CUDA 12.9 still has the old signature and
# still supports cc100/cc120, so Blackwell coverage is unaffected. Cheaper and
# less invasive than patching the upstream prefetch calls.
ARG GPU_CUDA=cuda12.9

RUN apt-get update && \
    apt-get install -y --no-install-recommends git ca-certificates && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /work
RUN git clone --filter=blob:none https://github.com/NVIDIA/accelerated-quant-finance.git . && \
    git checkout "$AQF_REF"

# The sample includes <experimental/mdspan> and aliases std::experimental, which
# nvhpc shipped through 25.x. From 26.x the same Kokkos implementation is
# reachable as <mdspan> in namespace std instead, so the upstream source no
# longer compiles as-is. Probe for the old header and rewrite only if it is gone,
# which keeps this Dockerfile working across both SDK generations.
RUN printf '#include <experimental/mdspan>\nint main(){}\n' > /tmp/probe.cpp && \
    if nvc++ -std=c++20 -c /tmp/probe.cpp -o /dev/null 2>/dev/null; then \
        echo "nvhpc provides <experimental/mdspan>; building upstream source unmodified"; \
    else \
        echo "nvhpc has no <experimental/mdspan>; rewriting to <mdspan> in namespace std"; \
        grep -rl '<experimental/mdspan>' . | xargs sed -i 's|<experimental/mdspan>|<mdspan>|g' && \
        grep -rl 'namespace stdex = std::experimental;' . | \
            xargs sed -i 's|namespace stdex = std::experimental;|namespace stdex = std;|g'; \
    fi && \
    rm -f /tmp/probe.cpp

# Command-line assignment overrides the Makefile's own STDPARFLAGS_GPU.
RUN make clean all STDPARFLAGS_GPU="-mp -stdpar=gpu -gpu=${GPU_ARCHS},${GPU_CUDA}"

# --- parameterized surface driver ---------------------------------------------
# The upstream binaries are benchmarks: fixed compile-time grid, timings only, no
# values. bs_surface reuses the sample's own BSM.hpp over a grid whose bounds come
# from argv and writes the prices and greeks as CSV, which is what a sweep over
# moneyness / maturity / volatility actually needs. Built both ways from one
# source, same as the sample's own binaries.
COPY scripts/bs_surface.cpp /work/bs_surface.cpp
RUN cd /work && \
    nvc++ -fast -std=c++20 -I. -stdpar=multicore -o bs_surface_cpu bs_surface.cpp && \
    nvc++ -fast -std=c++20 -I. -stdpar=gpu -gpu=${GPU_ARCHS},${GPU_CUDA} \
        -o bs_surface_gpu bs_surface.cpp

# Fail the build rather than the user: price a small grid and check the CSV shape
# and a known-sign value. A deep in-the-money call must be worth at least its
# intrinsic value, which catches a broken build or a mis-indexed grid.
RUN cd /tmp && \
    /work/bs_surface_cpu --spot 100 --rate 0.02 --vol 0.2 \
        --moneyness 0.5:1.5:5 --maturity 0.25:1.0:4 --out /tmp/probe.csv && \
    lines="$(wc -l < /tmp/probe.csv)" && \
    if [ "$lines" -ne 21 ]; then \
        echo "build check: expected 21 CSV lines (5x4 grid + header), got $lines" >&2; exit 1; \
    fi && \
    awk -F, -v tol=1e-6 'NR>1 && $1<1.0 && $5 < (100-$2) - tol { \
        printf "build check: ITM call %.6f below intrinsic %.6f at strike %.2f\n", \
               $5, 100-$2, $2 > "/dev/stderr"; exit 1 }' \
        /tmp/probe.csv && \
    echo "build check: bs_surface priced a 5x4 grid, ITM calls above intrinsic" && \
    rm -f /tmp/probe.csv

ENV PATH=/work:$PATH

# --- plotting -----------------------------------------------------------------
# The sample prints timings and nothing else, so a sweep needs something that
# turns rows into a picture. Same approach as the OpenFOAM sample's foam-plot:
# matplotlib's Agg backend, no OpenGL context, no X server.
#
# The nvhpc image ships no python3 at all, so it comes from apt; matplotlib goes
# in a venv because Ubuntu 24.04-era pip refuses to touch an externally managed
# Python. About 250 MB on a 33.9 GB image.
#
# These layers are deliberately LAST: everything above them, including the
# multi-architecture `make`, stays cached when only the plotting changes.
ARG MATPLOTLIB_VERSION=3.10.7
RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 python3-venv && \
    python3 -m venv /opt/aqfplot && \
    /opt/aqfplot/bin/pip install --no-cache-dir --disable-pip-version-check \
        "matplotlib==${MATPLOTLIB_VERSION}" && \
    rm -rf /var/lib/apt/lists/*

# The script's shebang points at /opt/aqfplot/bin/python3, so it must agree with
# the venv path above.
COPY scripts/aqf_plot.py /usr/local/bin/aqf-plot
RUN chmod +x /usr/local/bin/aqf-plot

# Agg still wants a writable config dir; a uid with no home would otherwise emit
# a warning on every plot. The job also passes -e HOME=/tmp.
ENV MPLCONFIGDIR=/tmp/matplotlib

# Fail the build rather than the user: price two small volatility slices with the
# real driver, plot them, and assert the PNG is a plausible size. This exercises
# the whole chain -- bs_surface, the CSV concatenation, and the pivot in the
# plotter -- rather than just importing matplotlib.
RUN cd /tmp && \
    /work/bs_surface_cpu --vol 0.20 --moneyness 0.7:1.3:9 --maturity 0.25:1.0:5 \
        --out /tmp/v20.csv && \
    /work/bs_surface_cpu --vol 0.40 --moneyness 0.7:1.3:9 --maturity 0.25:1.0:5 \
        --out /tmp/v40.csv && \
    { head -1 /tmp/v20.csv; tail -n +2 /tmp/v20.csv; tail -n +2 /tmp/v40.csv; } \
        > /tmp/probe.csv && \
    aqf-plot /tmp/probe.csv /tmp/probe.png --title "build check" && \
    bytes="$(stat -c %s /tmp/probe.png)" && \
    if [ "$bytes" -lt 20000 ]; then \
        echo "build check: aqf-plot produced a suspiciously small PNG (${bytes} bytes)" >&2; \
        exit 1; \
    fi && \
    echo "build check: plotted two real vol slices (${bytes} byte PNG)" && \
    rm -f /tmp/probe.csv /tmp/probe.png /tmp/v20.csv /tmp/v40.csv && \
    chmod 1777 "$MPLCONFIGDIR"

# The build check above ran as root and left MPLCONFIGDIR mode 700, root-owned.
# Tasks run under `docker --user <uid>`, so without the chmod every plot warns
# "/tmp/matplotlib is not a writable directory" and falls back to a fresh cache
# dir, which also costs an import each time.

# Left as the CPU binary so `docker run` works without a GPU; pass a binary name
# to pick another variant. The sweep is driven by job-template/ instead.
CMD ["BlackScholes_cpu"]
