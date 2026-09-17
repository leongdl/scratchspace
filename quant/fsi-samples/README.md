# Example: Docker with NVIDIA RAPIDS (fsi-samples)

Upstream: [NVIDIA/fsi-samples](https://github.com/NVIDIA/fsi-samples), pinned at
`6f22a5f`.

## What does this compute and demonstrate?

GPU-accelerated financial analytics pipelines on RAPIDS: dataframe operations in
cuDF instead of pandas, models in cuML/XGBoost, and multi-GPU scale-out with
dask-cuda. The upstream repo is a collection of notebook workflows — credit
default risk, equity backtesting, statistical arbitrage autoencoders, credit
fraud detection, plus the greenflow/gQuant dataflow framework.

What it demonstrates for a write-up is throughput scaling: the same dataframe
logic run over growing row counts and growing worker topology, producing CPU
versus GPU speedup curves.

Be aware of what the samples do and do not give you:

- Each sample brings its own dataset, and they are not uniform.
  `credit_default_risk` downloads a mortgage tarball from a RAPIDS S3 endpoint
  (still reachable). `backtesting_equity_investment_strats` pulls NYSE/NASDAQ
  quarterly prices via an R script. `credit_fraud_detection` is README and images
  only — there is no code to run.
- For a pure throughput sweep (rows x workers), **generate synthetic data
  instead**. The X axis of the sweep *is* row count, so you want to set it
  exactly rather than inherit whatever a mortgage tarball happens to contain, and
  the speedup curve does not care whether the bytes are real.

Upstream's own Dockerfile pins RAPIDS 0.18 / CUDA 11.0 / numpy<1.19 from GTC
2021. That stack no longer resolves, so this image uses the current RAPIDS
release. Expect notebook-level cuDF API calls that have moved since 0.18.

## Technical details

**Size:** 12.7 GB, almost entirely the RAPIDS base. No datasets included.

**Hardware requirements:**
- **An NVIDIA GPU is mandatory**, with `--gpus all` and nvidia-container-toolkit
  on the host. cuDF/cuML are built against CUDA 12.
- **Any current GPU generation works, including Blackwell.** Verified with
  `cuobjdump` on `libcudf.so`: SASS for sm_70, 75, 80, 86, 90a, 100, 120 and 120a,
  plus PTX for compute_120 as a JIT fallback. Ada sm_89 is covered by same-major
  compatibility with sm_86. No rebuild needed for any architecture.
- **linux/amd64 or arm64.** The RAPIDS base is multi-arch, unlike the nvhpc-based
  example in this repo.
- Multiple GPUs are useful but not required — dask-cuda drives the multi-GPU axis
  of the sweep, one worker per device. On **vGPU** a VM typically gets a single
  vGPU, so the multi-GPU axis may not be available at all; check what the guest
  actually sees before planning that half of the sweep.
- GPU memory bounds your data-scale axis: cuDF materializes columns in device
  memory, so the top of a 10^8-row sweep needs a large-memory card or spilling
  enabled.

A caution on smoke-testing this image: **`import cudf` succeeds without a GPU.**
RAPIDS 26.08 defers device initialization, so an import-only check passes
misleadingly. The failure appears on the first real operation. Verified on this
GPU-less build host:

```
import cudf                -> OK, 26.08.00
cudf.DataFrame(...).sum()  -> CUDARuntimeError: cudaErrorInsufficientDriver
from dask_cuda import ...  -> OK
LocalCUDACluster(...)      -> NVMLError_LibraryNotFound
```

So test with an actual operation, not an import.

**Software requirements:** Docker, NVIDIA driver, nvidia-container-toolkit.
Network at build time.

**Base image:** `rapidsai/notebooks:26.08-cuda12-py3.12`. Runs as user `rapids`.

**Installed software:**

| package | version |
|---|---|
| cudf / cudf-polars / cudf-kafka / cudf-streaming | 26.8.0 |
| cuml | 26.8.0 |
| dask-cudf / dask-cuda | 26.8.0 |
| dask | 2026.7.1 |
| dask-ml / dask-glm | 2025.1.0 / 0.3.2 |
| cupy | 14.1.1 |
| xgboost | 2.1.4 |
| numpy | 2.4.6 |
| jupyterlab | 4.6.2 |
| jupyterlab-nvdashboard | 0.13.0 |
| matplotlib | 3.9.x |

RAPIDS packages come from the base image's conda environment — do not reinstall
them over it with pip.

## Build and run

```bash
docker build -t quant/fsi-samples .
docker run --gpus all --rm -it -p 8888:8888 -p 8787:8787 quant/fsi-samples
```

8888 is JupyterLab, 8787 the Dask dashboard — the latter is where worker-scaling
evidence for a write-up comes from.

**Security note:** the CMD starts JupyterLab with an empty token, matching
upstream, so there is **no authentication**. That is only acceptable when the port
is published to localhost. Before running this anywhere with 8888 reachable from
the network, drop `--ServerApp.token=` and use the generated token.

Status: built and dependency-verified. Not run end-to-end — the build host has no
NVIDIA driver.

## Scaling

**Scales by vCPU (local parallelism).** Only on the comparison baseline, and this
is worth stating plainly: the CPU side of the sweep (pandas / scikit-learn, or
`dask` with a thread or process pool) is what scales with vCPU, and it exists to
be the thing GPU is measured against. The GPU path does not get faster with more
host cores — beyond one core feeding the device, host threads mostly stop
mattering. For the 1-to-32-thread axis of the sweep, use pandas or Dask CPU
workers and hold the GPU path fixed.

**Scales in the cloud (sweep segments across machines).** Two different axes, and
they distribute differently:

- **Data scale (10^5 to 10^8 rows) is fan-out.** Each row count is an independent
  measurement, one container per point, no coordination. Generate the synthetic
  frame inside the task from a seed so nothing large has to be shipped or shared.
- **Worker topology is scale-up, then scale-out.** Single GPU and multi-GPU on one
  host are `LocalCUDACluster` with `n_workers` set to the device count. Going
  beyond one host means a real Dask cluster: one `dask-scheduler`, then
  `dask-cuda-worker` processes on each GPU host pointed at it. That is a
  connected cluster, not independent tasks, so it needs network reachability
  between nodes and a scheduler address plumbed into each worker.

Practical sequencing for a sweep: treat each (rows, topology) cell as one job, run
the single-node cells as plain fan-out, and stand up the multi-node Dask cluster
only for the handful of cells that actually need more GPUs than one host has.
Pull the 12.7 GB image once per host and cache it — at 10^5 rows the image pull
would otherwise dwarf the measurement.
