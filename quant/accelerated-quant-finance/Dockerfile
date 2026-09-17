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

ENV PATH=/work:$PATH

# Sweep driver goes here: loop the binary over the grid and tee the timings.
# Left as the CPU binary so `docker run` works without a GPU; pass a binary name
# to pick another variant.
CMD ["BlackScholes_cpu"]
