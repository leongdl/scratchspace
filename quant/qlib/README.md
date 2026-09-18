# Example: Docker with Microsoft Qlib

Upstream: [microsoft/qlib](https://github.com/microsoft/qlib), pinned at
`be72549`.

## What does this compute and demonstrate?

An end-to-end quant research pipeline: feature engineering (Alpha158), model
training, signal evaluation, and a daily-rebalance backtest with transaction
costs — driven by a single YAML config through the `qrun` command.

The demonstration value is that one config file defines the whole experiment, so
a parameter sweep is a set of YAML files rather than a code change. Qlib also
emits the diagnostics a write-up needs without extra work: IC and Rank IC
distributions, cumulative excess return, and drawdown.

Verified run (`workflow_config_lightgbm_Alpha158.yaml`, CSI300 daily, 871
backtest steps):

| metric | value |
|---|---|
| IC | 0.0475 |
| ICIR | 0.397 |
| Rank IC | 0.0496 |
| Rank ICIR | 0.423 |
| annualized excess return, no cost | 14.0% |
| information ratio, no cost | 1.63 |
| max drawdown, no cost | -8.4% |
| annualized excess return, with cost | 9.5% |
| information ratio, with cost | 1.11 |

Use that as the baseline point for the sweep over lookback window x rebalance
frequency x model complexity. Note the cost gap: IR drops from 1.63 to 1.11 once
transaction costs apply, which is exactly the effect that gets worse as you push
rebalancing from monthly toward daily.

## Technical details

**Size:** 3.14 GB with no dataset baked in. Datasets are downloaded at run time
(or at build time via `--build-arg QLIB_DATA_REGION`):

| dataset | size |
|---|---|
| `qlib_data_simple` cn 1d (CSI300 subset) | 51 MB |
| `qlib_data` cn 1d | 240 MB |
| `qlib_data` us 1d | 450 MB |
| `qlib_data` cn 1min | 1.4 GB |
| `qlib_data` hs300 5min | 2.1 GB |

**Hardware requirements:** CPU only. No GPU anywhere in this image — torch is the
`+cpu` wheel deliberately, since the sweep's model axis (LightGBM depth, LSTM
layers) is small enough that GPU adds nothing at this data scale. Verified on 16
vCPU / 62 GB. The 51 MB dataset needs well under 4 GB RSS; budget more for 1min
data, which expands substantially in memory.

**Software requirements:** Docker. Network at build time, and at run time unless
you baked the dataset in.

**Base image:** `continuumio/miniconda3:24.9.2-0`, with a `qlib_env` conda
environment on Python 3.10.21. Upstream uses Python 3.8; this uses 3.10 because
3.8 is end-of-life and every pinned wheel has a cp310 build.

**Installed software:**

| package | version | why pinned |
|---|---|---|
| qlib | 0.9.8.dev34 | built from the pinned source commit |
| numpy | 1.26.4 | must stay `<2`; qlib's expression engine breaks on numpy 2 |
| pandas | 1.5.3 | the tighter real constraint in practice |
| scikit-learn | 1.3.2 | upstream's pin |
| lightgbm | 4.5.0 | model-complexity axis (tree depth) |
| torch | 2.4.1+cpu | model-complexity axis (LSTM layers) |

Plus cython, tables, statsmodels, matplotlib, cvxpy, pybind11, and the mlflow /
jupyter stack that qlib pulls in for experiment tracking. Also `ffmpeg`, for
stitching sweep frames into a movie, and two tools of our own:

| tool | what it does |
|---|---|
| `qlib-sweep` | runs ONE sweep point through qlib's API and writes its metrics as JSON plus its daily backtest series as CSV |
| `qlib-plot` | turns a directory of those points into heatmaps, return curves, a risk/return scatter and an MP4 |

[`job-template/`](job-template/) drives them as an OpenJD sweep:
Prepare → Train (one task per configuration) → Plot.

Four build details worth preserving if you edit the Dockerfile:

- `conda activate qlib_env` goes in **`/etc/profile.d/qlib-env.sh`** as well as
  root's `~/.bashrc`. `ENV PATH` alone is not enough, because a login shell
  re-runs conda init and prepends the base environment. And `~/.bashrc` alone is
  not enough either: tasks run as `docker --user <uid>` with `HOME=/tmp`, where no
  `.bashrc` exists, and a login shell then loses `PATH` entirely — the symptom is a
  bare `python: command not found`.
- All pip packages install in **one** invocation. Split across two, the second
  resolver silently upgraded the numpy the first one pinned.
- **Do not run python from `/qlib`.** That is the image's WORKDIR and the source
  checkout, and it shadows the installed package: `/qlib/qlib` has no compiled
  Cython extensions, so `import qlib` there fails with `No module named
  'qlib.data._libs.rolling'`. `qrun` is unaffected (a console script does not put
  the CWD on `sys.path`) which makes this easy to miss.
- `MPLCONFIGDIR` is created world-writable, because the build runs as root and
  tasks do not.

## Build and run

```bash
docker build -t quant/qlib .

# fetch the 51 MB sample dataset and run the benchmark workflow
docker run --rm -it quant/qlib bash -lc "\
  python scripts/get_data.py qlib_data --name qlib_data_simple \
    --target_dir /root/.qlib/qlib_data/cn_data --region cn && \
  qrun examples/benchmarks/LightGBM/workflow_config_lightgbm_Alpha158.yaml"
```

Mount a host directory at `/out` (or persist `/root/.qlib`) so the dataset and
mlflow artifacts survive the container.

## Scaling

**Scales by vCPU (local parallelism).** Within one experiment, parallelism comes
from the model backend, not from qlib: LightGBM uses every core by default
(`num_threads`), and torch respects `OMP_NUM_THREADS` / `torch.set_num_threads`.
The rest of a `qrun` — data loading, the Alpha158 handler, and the backtest loop —
is largely single-threaded. The measured backtest loop ran 871 steps at about 65
steps/sec (13 s), and that segment does not get faster with more cores.

Practical consequence: a single `qrun` does not saturate a large box. On a
16-core machine you are better off running several `qrun` processes concurrently,
each with a modest thread budget, than one with all 16.

**Scales in the cloud (sweep segments across machines).** This is the cleanest
fan-out of the four examples. Each point in the 3D sweep — lookback window (5-60
days) x rebalance frequency (daily/weekly/biweekly/monthly) x model complexity
(LightGBM depth 3-10, or LSTM 1-4 layers) — is one independent `qrun` against one
YAML config. Nothing is shared between points except the read-only dataset.

Segment by generating the config files and distributing them:

- One container per config, or a batch of configs per container to amortize the
  ~51 MB dataset fetch and interpreter startup.
- Ship the dataset into the image (`--build-arg QLIB_DATA_REGION=cn`) if task
  launches outnumber hosts; otherwise mount it from shared storage so N tasks on
  a host share one copy.
- Collect results by pointing `mlflow` at shared storage, or just copy each run's
  `port_analysis_1day.pkl` and metrics dict out of `/out` and aggregate at the
  end. The sweep needs no cross-task communication, so there is no reduction step
  to coordinate.

Grid size is worth checking before you launch: 12 lookback values x 4 frequencies
x 8 depths is 384 runs. At a few minutes each that is a modest fan-out, but the
full-history CN dataset instead of the CSI300 subset changes that arithmetic.
