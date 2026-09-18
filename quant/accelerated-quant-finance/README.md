# Example: Docker with NVIDIA accelerated-quant-finance (C++ stdpar)

Upstream: [NVIDIA/accelerated-quant-finance](https://github.com/NVIDIA/accelerated-quant-finance),
pinned at `119e4f2`.

## What does this compute and demonstrate?

Black-Scholes valuation and Greeks over a large synthetic option universe, plus a
PNL surface from path simulation. It computes **17,520,000 option prices** (calls
and puts over 8,760,000 contracts) built from an equally spaced 3D grid: 40
volatility steps x 3650 maturities x 60 moneyness levels, seeded with
`srand(5347)`.

What it demonstrates is the *portability* claim, not just the speed: the same
`std::for_each` source compiles to a multicore CPU binary and a GPU binary by
changing one compiler flag (`-stdpar=multicore` vs `-stdpar=gpu`). `make`
produces four binaries so you can compare them directly:

| binary | flag | needs GPU |
|---|---|---|
| `BlackScholes_cpu` | `-stdpar=multicore` | no |
| `BlackScholes_gpu` | `-stdpar=gpu -gpu=ccall` | yes |
| `pnl_cpu` | `-stdpar=multicore` | no |
| `pnl_gpu` | `-stdpar=gpu -gpu=ccall` | yes |

No input data, no network at run time. It self-generates the grid, then verifies
GPU/stdpar output against the reference path (`L1 norm` and max absolute error
must be 0).

Two things to know before quoting numbers from it:

- **This is Black-Scholes only.** There is no Heston model and no vol-of-vol
  parameter. The third grid axis is plain flat volatility, 0.10 to 0.49.
- **The printed `Speed-up` figure is not parallel speedup.** It compares stdpar
  against the reference implementation, and the reference is *also* OpenMP
  parallel (`CXXFLAGS = -fast -mp` applies to it too). Both paths use every core,
  so that number sits near 1.0x and tells you nothing about scaling. Use wall
  time against thread count instead — see Scaling below.

The upstream binaries' grid dimensions are compile-time `const int`s at the top of
`BlackScholes_main.cpp`, so resizing *their* grid means editing them and
rebuilding. They also print only timings — no prices, no greeks — so they cannot
answer a question about the shape of a surface.

**`bs_surface` is the way around both.** Built into this image from
[`scripts/bs_surface.cpp`](scripts/bs_surface.cpp), it reuses the sample's own
`BSM.hpp` over a grid whose bounds come from `argv`, and writes the values as CSV:

```console
docker run --rm -v "$PWD/out:/out" quant/aqf \
    bs_surface_cpu --spot 100 --rate 0.02 --vol 0.25 --cp call \
                   --moneyness 0.7:1.3:61 --maturity 0.02:2.0:48 --out /out/slice.csv
```

Columns: `moneyness,strike,maturity,vol,price,delta,gamma,vega,theta,vanna,volga`.
It keeps the sample's point intact — the grid is evaluated with
`std::for_each(std::execution::par_unseq, ...)`, so `bs_surface_cpu` and
`bs_surface_gpu` come from one source, exactly like the upstream pair.
[`job-template/`](job-template/) drives it as an OpenJD sweep.

## Technical details

**Size:** 33.9 GB. Nearly all of it is the base image, which bundles two CUDA
toolkits (12.9 and 13.2) — that is what `cuda_multi` means in the tag. The built
binaries and objects add a few MB. Building on upstream's older 23.11 tag instead
gives a 20.8 GB image, but that one cannot run on Blackwell.

**Hardware requirements:**
- CPU-only is enough for `BlackScholes_cpu` and `pnl_cpu`. Verified on 16 vCPU.
- The `_gpu` binaries need an NVIDIA GPU at run time with `--gpus all` and the
  container toolkit installed.
- **GPU architecture is a hard constraint here, because nvc++ embeds no PTX.**
  There is no JIT fallback to an architecture that was not compiled in, so the
  built arch list is exactly the set of GPUs these binaries run on. Verified with
  `cuobjdump --list-elf` on both `BlackScholes_gpu` and `pnl_gpu`:
  **sm_80, sm_86, sm_89, sm_90, sm_100, sm_120**.

  | GPU generation | example | compute cap | works? |
  |---|---|---|---|
  | Ampere | A10G (g5), A100 (p4d) | 8.0 / 8.6 | yes |
  | Ada | L4, L40S (g6, g6e) | 8.9 | yes |
  | Hopper | H100, H200 (p5) | 9.0 | yes |
  | Blackwell datacenter | B200 | 10.0 | yes |
  | Blackwell RTX PRO 6000 | **g7e** | 12.0 | yes |

  Minor versions are covered upward within a major, so sm_86 also covers sm_87
  and sm_88, and sm_120 also covers sm_121. Older hardware is *not* built by
  default — add `cc70` (Volta) or `cc75` (Turing) to `GPU_ARCHS` if you need it.

  Upstream's own base tag (nvhpc 23.11) tops out at cc90 and emits no PTX, so a
  build from it fails on Blackwell with `no kernel image is available for
  execution on the device`. That is why this Dockerfile defaults to 26.5 instead.
- **On fractional vGPU profiles the GPU path additionally depends on Unified
  Memory.** `-stdpar` enables CUDA Unified Memory — that is how host
  `std::vector` data becomes device-accessible — and NVIDIA restricts UVM on vGPU
  to 1:1 time-sliced and MIG compute profiles that own the entire framebuffer;
  [fractional time-sliced vGPUs do not support
  UVM](https://docs.nvidia.com/ai-enterprise/release-8/latest/infra-software/vgpu/features/uvm.html).
  This is a concern for on-prem VDI-style deployments, not for EC2: G and P
  instances hand the guest whole GPUs, so a GRID driver there still gets UVM. On a
  genuinely fractional profile the `_gpu` binaries will not work regardless of
  nvhpc version; the `_cpu` binaries are unaffected.
- **linux/amd64 only.** The base image has no arm64 variant, so this will not run
  on Graviton GPU instances (g5g).
- Peak RSS is dominated by seven `std::vector<double>` of 8.76M elements, roughly
  500 MB. Not memory-bound.

**Software requirements:** Docker with BuildKit. A GPU driver only for the `_gpu`
binaries. Network at build time (clones the upstream repo).

**Base image:** `nvcr.io/nvidia/nvhpc:26.5-devel-cuda_multi-ubuntu22.04`
(overridable via `--build-arg NVHPC_TAG=`). Upstream's Dockerfile uses 23.11;
this is newer so that Blackwell can be targeted at all. It must be nvhpc: `nvc++`
is what provides stdpar GPU offload, and a plain `nvidia/cuda` image cannot build
this sample.

**Installed software:**
- NVIDIA HPC SDK 26.5 (`nvc++`), bundling CUDA 12.9 and 13.2
- gcc 11.4.0 (Ubuntu 22.04 host toolchain)
- git, ca-certificates
- the sample, built to `/work` and on `PATH`

### Upstream source does not build on CUDA 13

The sample was written against CUDA 12 and has not been updated. Building it on a
modern SDK hits two breakages, both handled in the Dockerfile so that the pinned
upstream commit still compiles.

**1. `cudaMemPrefetchAsync` changed signature in CUDA 13.** This is the one that
requires pinning the CUDA version. The sample calls the 4-argument form:

```cpp
// BlackScholes_main.cpp:148-152, and pnl.cpp:336-340, 372
checkCudaErrors(cudaMemPrefetchAsync(&Strikes[0], OPT_SZ, 0, 0));
//                                                        ^  ^
//                                            int device  ┘  └ cudaStream_t
```

CUDA 13 replaced the `int device` parameter with a `cudaMemLocation` struct. From
`cuda_runtime_api.h` in each bundled toolkit:

```c
/* CUDA 12.9 — old form still present, new shape available under a _v2 name */
cudaError_t cudaMemPrefetchAsync(const void *devPtr, size_t count,
                                 int dstDevice, cudaStream_t stream __dv(0));
cudaError_t cudaMemPrefetchAsync_v2(const void *devPtr, size_t count,
                                    struct cudaMemLocation location,
                                    unsigned int flags, cudaStream_t stream);

/* CUDA 13.2 — the _v2 shape took over the plain name; the old form is gone */
cudaError_t cudaMemPrefetchAsync(const void *devPtr, size_t count,
                                 struct cudaMemLocation location,
                                 unsigned int flags, cudaStream_t stream);
```

So all 11 call sites fail:

```
"BlackScholes_main.cpp", line 148: error: no suitable constructor exists to
      convert from "int" to "cudaMemLocation"
    checkCudaErrors(cudaMemPrefetchAsync(&Strikes[0],          OPT_SZ,0,0));
    ^
```

Rather than patch 11 call sites and hand-build `cudaMemLocation` values, the
Dockerfile pins device compilation to the older toolkit the image already bundles,
via `ARG GPU_CUDA=cuda12.9` appended to the `-gpu=` list. CUDA 12.9 still has the
old signature **and** still supports `cc100`/`cc120`, so Blackwell coverage is
unaffected. Verified: `-gpu=cc120,cuda12.9` compiles clean, `-gpu=cc120,cuda13.2`
produces the errors above.

If you want CUDA 13 proper, the fix is to rewrite each call as:

```cpp
cudaMemLocation loc{};
loc.type = cudaMemLocationTypeDevice;
loc.id   = 0;
checkCudaErrors(cudaMemPrefetchAsync(&Strikes[0], OPT_SZ, loc, 0, 0));
```

Note the CUDA 13 form takes five arguments — a `flags` parameter sits between the
location and the stream, and `stream` has no default. Code that must build on both
needs a version guard: `cudaMemPrefetchAsync_v2` exists only on 12.x, and the
5-argument plain name only on 13.x.

**2. `<experimental/mdspan>` moved in nvhpc 26.x.** Not a CUDA 13 issue, but it
surfaces on the same upgrade. `BlackScholes_stdpar.hpp` does:

```cpp
#include <experimental/mdspan>
namespace stdex = std::experimental;
```

nvhpc 26.x ships the same Kokkos reference implementation as `<mdspan>` in
namespace `std` instead, so the old include is a `catastrophic error: cannot open
source file`. The Dockerfile probe-compiles the old header and rewrites the
include and the namespace alias only when it is absent, which keeps one Dockerfile
working on both 25.x and 26.x.

## Build and run

```bash
docker build -t quant/aqf .
docker run --rm -it quant/aqf BlackScholes_cpu          # no GPU needed
docker run --gpus all --rm -it quant/aqf BlackScholes_gpu
docker run --rm -it -e OMP_NUM_THREADS=8 quant/aqf pnl_cpu
```

Verified: `BlackScholes_cpu` completes with `L1 norm: 0.000000E+00` and
`Test passed`. The `_gpu` binaries are built but unverified here — no GPU on the
build host.

## Scaling

**Scales by vCPU (local parallelism).** `-stdpar=multicore` maps
`std::for_each(std::execution::par, ...)` onto OpenMP threads, so
`OMP_NUM_THREADS` is the knob. Measured on 16 vCPU, 17.52M options, 100
iterations:

| `OMP_NUM_THREADS` | wall time | speedup vs 1 thread | parallel efficiency |
|---|---|---|---|
| 1 | 84.81 s | 1.00x | — |
| 4 | 21.78 s | 3.89x | 97% |
| 16 | 9.24 s | 9.18x | 57% |

Near-linear to 4 threads, tailing to 57% efficiency at 16. The grid is
perfectly parallel, so the falloff is memory bandwidth and thread overhead on
the `-fast` vectorized inner loop, not dependency stalls. Sizing guidance: past
about 8 cores per container you get more total throughput from more containers
than more threads.

**Scales in the cloud (sweep segments across machines).** The option grid is
embarrassingly parallel with no cross-option dependency, so any partition of the
(volatility, maturity, moneyness) cube is a valid work segment and results
concatenate with no reduction step.

`bs_surface` takes its grid bounds from `argv`, so this is pure fan-out: one
container per segment, parameters on the command line, no rebuild.
[`job-template/`](job-template/) implements exactly that as an OpenJD job — one
task per volatility slice, then a dependent Plot step — and every axis is a job
parameter, so scaling from a 3-slice local smoke test to a 76-slice cloud sweep is
a parameter change:

```console
VOL_PCT_RANGE=5-80:1 MONEYNESS=0.5:1.5:601 MATURITY=0.02:5.0:480 \
    ./run-simulation.sh rust
```

The image is the thing to worry about distributing, not the compute: pricing
8,784 points takes about 27 ms, so a 33.9 GB pull per task launch would dominate
the measurement by orders of magnitude. Pull once per host and cache it, and give
each task enough slices to be worth the container start.
