# NVIDIA/fsi-samples -- RAPIDS/cuDF/Dask financial services reference workflows
# (workload 2).
#
# Sweep this image over: data scale (1e5..1e8 rows) x worker topology
# (1..32 CPU threads vs 1 GPU vs multi-GPU Dask).
# Report target: log-log throughput (rows/sec) and CPU-vs-GPU speedup curves.
#
#   docker build -t quant/fsi-samples .
#   docker run --gpus all --rm -it -p 8888:8888 -p 8787:8787 quant/fsi-samples
#
# GPU is mandatory: the base image ships cuDF/cuML/cuPy built against CUDA 12
# and the notebooks import them at the top. A --gpus-less run will fail on the
# first import, not silently fall back to pandas.
#
# Upstream's own docker/Dockerfile pins rapidsai 0.18 / CUDA 11.0 / numpy<1.19
# (GTC 2021). That stack no longer resolves, so this uses the current RAPIDS
# release instead -- expect to touch notebook-level cuDF API calls that moved.

FROM rapidsai/notebooks:26.08-cuda12-py3.12

# Pinned to NVIDIA/fsi-samples main @ 2026-09.
ARG FSI_REF=6f22a5f3aacbe46a178b265dafff7fbd8d3ce9a1

USER root
RUN apt-get update && \
    apt-get install -y --no-install-recommends git ca-certificates && \
    rm -rf /var/lib/apt/lists/*
USER rapids

WORKDIR /home/rapids/fsi-samples
RUN git clone --filter=blob:none https://github.com/NVIDIA/fsi-samples.git . && \
    git checkout "$FSI_REF"

# dask-cuda drives the multi-GPU axis; the rest is notebook plumbing. RAPIDS
# packages come from the base image -- do not reinstall them over conda here.
RUN pip install --no-cache-dir \
        dask-cuda==26.8.* \
        jupyterlab-nvdashboard==0.13.0 \
        xgboost==2.1.* \
        matplotlib==3.9.*

# 8888 JupyterLab, 8787 Dask dashboard (worker-scaling evidence for the blog).
EXPOSE 8888 8787

# NOTE: empty token = no authentication, matching upstream's Dockerfile. Only
# safe because the port is meant to be published to localhost. Do not run this
# on a host with 8888 reachable from the network; drop `--ServerApp.token=` and
# use the generated token instead.
WORKDIR /home/rapids
CMD ["jupyter", "lab", "--ip=0.0.0.0", "--port=8888", "--no-browser", \
     "--ServerApp.token=", "--ServerApp.root_dir=/home/rapids"]
