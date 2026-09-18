# microsoft/qlib -- AI-oriented quant investment platform (workload 1).
#
# Sweep this image over: feature lookback window (5..60d) x rebalance frequency
# (D/W/2W/M) x model complexity (LightGBM depth 3..10 | LSTM layers 1..4).
# Report target: Sharpe / Information Ratio surface.
#
#   docker build -t quant/qlib .
#   docker run --rm -it -v "$PWD/out:/out" quant/qlib bash
#
# Pins follow upstream's own Dockerfile: qlib's expression engine and its
# pandas usage break on numpy>=2 / pandas>=2, so these are not cosmetic.
# Python is 3.10 rather than upstream's EOL 3.8; the pinned wheels all have
# cp310 builds.

FROM continuumio/miniconda3:24.9.2-0

# Pinned to microsoft/qlib main @ 2026-09. Bump deliberately -- a sweep is only
# comparable against a fixed model implementation.
ARG QLIB_REF=be725493eb1a6bbb42bf11b37aa7669f59610ff1

# Set to "cn" or "us" to bake the dataset into the image (needs network at build
# time). Left empty so the image stays small; fetch at run time instead with:
#   python scripts/get_data.py qlib_data --name qlib_data_simple \
#       --target_dir /root/.qlib/qlib_data/cn_data --region cn
# Sizes, from the release assets qlib actually pulls (SunsetWolf/qlib_dataset):
#   qlib_data_simple  cn 1d   51 MB   <- CSI300 subset, enough for a first run
#   qlib_data         cn 1d  240 MB
#   qlib_data         us 1d  450 MB
#   qlib_data         cn 1min 1.4 GB / hs300 5min 2.1 GB
ARG QLIB_DATA_REGION=""
ARG QLIB_DATA_NAME=qlib_data_simple

ENV DEBIAN_FRONTEND=noninteractive \
    PATH=/opt/conda/envs/qlib_env/bin:$PATH \
    PYTHONUNBUFFERED=1

RUN apt-get update && \
    apt-get install -y --no-install-recommends build-essential git ca-certificates && \
    rm -rf /var/lib/apt/lists/*

RUN conda create --name qlib_env python=3.10 -y && \
    conda clean -afy

WORKDIR /qlib
RUN git clone --filter=blob:none https://github.com/microsoft/qlib.git . && \
    git checkout "$QLIB_REF"

# conda activate, not just PATH: a login shell re-runs conda init, which prepends
# the base env and shadows qlib_env. Without this `docker run ... bash -lc "..."`
# silently gets a python with no qlib in it.
#
# In /etc/profile.d as well as root's .bashrc, because ~/.bashrc only helps the
# user who owns it. Tasks run as `docker --user <uid>` with HOME=/tmp, where no
# .bashrc exists, and a login shell then loses PATH entirely -- the symptom is a
# bare "python: command not found".
RUN echo "conda activate qlib_env" >> ~/.bashrc && \
    printf '%s\n' \
        '# Put the qlib conda environment on any login shell, for any user.' \
        '. /opt/conda/etc/profile.d/conda.sh' \
        'conda activate qlib_env' \
        > /etc/profile.d/qlib-env.sh

# One pip invocation, deliberately: split across two, the second one's resolver
# quietly upgraded the numpy pinned by the first. numpy must stay <2 (qlib's own
# constraint) and pandas 1.5.3 is the tighter bound in practice. torch and
# lightgbm are the model-complexity axis of the sweep.
RUN python -m pip install --no-cache-dir --upgrade pip && \
    python -m pip install --no-cache-dir \
        --extra-index-url https://download.pytorch.org/whl/cpu \
        numpy==1.26.4 \
        pandas==1.5.3 \
        scikit-learn==1.3.2 \
        importlib-metadata==5.2.0 \
        "cloudpickle<3" \
        cython==3.0.11 \
        packaging \
        tables \
        matplotlib \
        statsmodels \
        pybind11 \
        cvxpy \
        lightgbm==4.5.0 \
        "torch==2.4.1+cpu"

RUN python -m pip install --no-cache-dir .

# --- sweep driver and plotting ------------------------------------------------
# ffmpeg is for stitching the sweep's plot frames into a movie; it is not a qlib
# dependency. From apt rather than conda to keep the solver out of it.
RUN apt-get update && \
    apt-get install -y --no-install-recommends ffmpeg && \
    rm -rf /var/lib/apt/lists/*

# One sweep point per invocation, and the plotter that turns the points into
# images plus the movie. Kept as scripts in the image (not OpenJD embeddedFiles)
# because an embedded file materialises at a host path the container cannot see.
COPY scripts/qlib_sweep.py /usr/local/bin/qlib-sweep
COPY scripts/qlib_plot.py /usr/local/bin/qlib-plot
RUN chmod +x /usr/local/bin/qlib-sweep /usr/local/bin/qlib-plot

# Agg needs a writable config dir, and tasks run as a uid with no home. Created
# world-writable because the build runs as root.
ENV MPLCONFIGDIR=/tmp/matplotlib
RUN mkdir -p /tmp/matplotlib && chmod 1777 /tmp/matplotlib

RUN if [ -n "$QLIB_DATA_REGION" ]; then \
        python scripts/get_data.py qlib_data \
            --name "$QLIB_DATA_NAME" \
            --target_dir "/root/.qlib/qlib_data/${QLIB_DATA_REGION}_data" \
            --region "$QLIB_DATA_REGION"; \
    fi

# Sweep results land here; mount it so runs survive the container.
VOLUME /out

# Single benchmark run. Drive the sweep from outside by overriding the config
# or by looping this command with different qlib workflow yaml files.
CMD ["qrun", "examples/benchmarks/LightGBM/workflow_config_lightgbm_Alpha158.yaml"]
