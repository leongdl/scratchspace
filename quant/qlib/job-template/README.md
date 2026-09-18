# qlib Alpha158 parameter sweep, as an Open Job Description job

An [Open Job Description](https://github.com/OpenJobDescription) job that trains a LightGBM Alpha158
signal in the [`quant/qlib`](../) image across a grid of configurations, backtests each one, and
plots the metric surfaces plus a stitched movie. It uses the `WRAP_ACTIONS` and `EXPR` extensions so
the job template contains no container knowledge.

Same shape as the sibling [`accelerated-quant-finance/job-template`](../../accelerated-quant-finance/job-template/),
extended to three steps.

![Information ratio over model complexity and portfolio breadth](examples/ir-heatmap.png)

## The sweep is the quant's dimensions

| Axis | What it controls | Parameter |
|---|---|---|
| `max_depth` | model complexity — how much structure the signal model can fit | `DepthRange` |
| `topk` | portfolio breadth — how many names the strategy holds | `TopkRange` |
| `n_drop` | turnover — names swapped per rebalance, so trading cost | `NDropRange` |

The task space is the **cartesian product** of all three, so every `(depth, topk, n_drop)` triple
gets its own task. Outputs are the metrics a quant reads: IC and Rank IC for signal quality, then
annualized excess return, information ratio and max drawdown, both gross and net of cost.

## Three steps, wired with dependencies

```
Prepare (1 task)   ->   Train (N tasks)        ->   Plot (1 task)
fetch the dataset       one point per config        images + movie
into data/              into results/               into output/
```

Each step is separately observable, retryable and re-runnable: `--step Plot` re-draws from metrics
already on disk, and `--step Train` re-trains without re-downloading. `Prepare` skips the fetch if
`data/calendars` already exists, so a rerun does not re-download 51 MB.

`FreshResults` is a `stepEnvironments` entry scoped to `Train`, not a job environment: the job
environment is entered again before `Plot`, so clearing results there would delete the points `Train`
had just written.

## Prerequisites

* Docker, and the image built from the parent directory:

  ```console
  cd .. && docker build -t quant/qlib .
  ```

  It must contain `qlib-sweep`, `qlib-plot` and `ffmpeg`; `run-simulation.sh` checks all three up
  front, because an older image would train every point and then fail at the plot.

* **A current [openjd-rs](https://github.com/OpenJobDescription/openjd-rs)**. This job uses a
  step-level `let`, which openjd-rs resolves correctly inside a `WRAP_ACTIONS` hook.
  `openjd-cli` 0.7.5 does **not** — it fails every task with
  `Undefined variable: 'results_dir'`.

## Quick start

```console
./run-simulation.sh              # rust, the default
DEPTH_RANGE=4,6,8 TOPK_RANGE=20,35,50 NDROP_RANGE=5,10 ./run-simulation.sh rust
```

Everything lands under `sessions/`:

```
sessions/data/                            the fetched dataset, shared by every task
sessions/results/<impl>/metrics-<tag>.json  one point's parameters and metrics
sessions/results/<impl>/report-<tag>.csv    that point's daily backtest series
sessions/output/<impl>-ir-heatmap.png     headline: IR over the two heatmap axes
sessions/output/<impl>-metrics-grid.png   IC, Rank IC, return, drawdown
sessions/output/<impl>-return-curves.png  cumulative excess return, one line per point
sessions/output/<impl>-risk-return.png    return against drawdown, every point
sessions/output/<impl>-surface.mp4        the movie
sessions/output/<impl>-summary.txt        the metric table, as printed to the log
sessions/logs/sweep-<impl>.log            the session log
```

Copies of a real run's output are in [`examples/`](examples/).

## Parameters

| Parameter | Default (local) | Notes |
|---|---|---|
| `DepthRange` | `4,6,8` | Integer range expression: `4,6,8`, `3-10`. |
| `TopkRange` | `10,30,50` | Portfolio breadth. |
| `NDropRange` | `5` | Turnover. **2+ values switches the movie to frames over it.** |
| `TrainSpan` / `ValidSpan` / `TestSpan` | `2012→2015` / `2016` / `2017→2018` | Shorter than qlib's published benchmark, deliberately — see below. |
| `DatasetName` | `qlib_data_simple` | 51 MB CSI300 daily subset; or `qlib_data` at 240 MB. |
| `NumLeaves` / `LearningRate` / `NumBoostRound` | `210` / `0.2` / `1000` | Held fixed across the sweep. |
| `Market` / `Benchmark` | `csi300` / `SH000300` | |
| `PlotMetric` | `1day.excess_return_with_cost.information_ratio` | Any key qlib records. |
| `PlotXParam` / `PlotYParam` / `PlotFrameParam` | `topk` / `max_depth` / `n_drop` | Which axis goes where. |
| `MovieFps` | `12` | |
| `SessionDir` | `/mnt/session` | Root of the shared tree **inside the container**, and every action's CWD. |

The default is 3 × 3 × 1 = 9 points, about 6 minutes. Each point is a full train plus backtest,
roughly 40 seconds. For the cloud:

```console
DEPTH_RANGE=3-10 TOPK_RANGE=10-100:10 NDROP_RANGE=1,3,5,10 ./run-simulation.sh rust
```

**The default date span is shorter than qlib's published benchmark** (2008→2014 train, test to
2020-08), because it cuts a point from 65 s to 40 s and a local smoke test is dominated by task
count. The numbers are therefore not comparable to the published Alpha158 result. Widen the three
span parameters for that.

## Yes, multiple dimensions stitch into a movie

The third axis is the movie's frame axis, so the animation shows the metric surface **deforming as
that parameter moves** — not a slideshow of unrelated charts:

| Sweep shape | Movie |
|---|---|
| `NDropRange` has 2+ values | one heatmap frame per value, colour scale **held constant** across frames |
| `NDropRange` is a single value | a rotating 3D surface of the metric over the two swept axes |

Holding the colour scale matters: renormalising per frame animates the colormap rather than the
data. Each frame is held for `--hold-seconds` (1.25 s) and the sequence ping-pongs back through the
middle, because a 2-value sweep at 12 fps would otherwise be a 0.17 s movie.

The committed [`examples/turnover-surface.mp4`](examples/turnover-surface.mp4) is the frames-over-
`n_drop` form: 2 frames, 2.5 s, h264 1008×756.

## Verified run

16-core x86_64 host, `quant/qlib`, openjd-rs `158eb0e`. **18 points in 786 s** (3 depths × 3 topk ×
2 turnover), 4 images and the movie. Best IR: `max_depth=6, topk=50, n_drop=5` → **1.740**.

Three findings the pictures make, which is the point of plotting a sweep rather than tabulating it:

**IC and Rank IC are horizontal bands.** In `metrics-grid.png` the signal-quality panels are constant
along `topk` and vary only with `max_depth`, because IC measures the *signal* and `topk`/`n_drop` are
*portfolio construction*. The bottom row varies in both axes. That separation is exactly what you
would want a sweep to demonstrate, and it is a useful sanity check: if IC varied with `topk`,
something would be wired wrong.

**Concentration is the dominant axis, not model complexity.** `topk=20` collapses to IR 0.42–0.73
with drawdowns of 13–15%, while `topk=35`/`50` reach 1.2–1.74 at 5–8%. In `risk-return.png` the
`topk=20` points sit alone in the bottom right. Depth moves IR by ~0.3; breadth moves it by ~1.0.

**Turnover costs more than it gains.** At almost every cell, `n_drop=10` scores below `n_drop=5` —
visible directly as the movie's surface sagging between frames.

![The four-panel metric grid](examples/metrics-grid.png)

## Notes and gotchas

**Never run qlib from `/qlib`.** The image's WORKDIR is the source checkout, which shadows the
installed package: `/qlib/qlib` has no compiled Cython extensions, so `import qlib` there dies with
`No module named 'qlib.data._libs.rolling'`. The wrap environment passes `-w {{ Param.SessionDir }}`
so every action runs from the session directory instead. This bit during development — `qrun` was
unaffected because a console script does not put the CWD on `sys.path`, but `python -c` was.

**A heatmap cell holds one number.** With the frame axis varying, the static heatmaps filter to one
slice and name it in the title (`[n_drop = 5]`). The first version let whichever file was read last
win per cell, which produced a picture that looked fine and meant nothing — the worst kind of plot
bug.

**`command: docker` with separate argv entries, not a composed shell string**, and `bash -c` named
explicitly rather than `-lc`. Same reasoning as the sibling sweep: an extra host-side shell mangles
`repr_sh()` quoting, and a login shell can rewrite `PATH`.

**`SessionDir` is not `{{ Session.WorkingDirectory }}`.** That is per-session scratch, removed after
the session, on a per-step basis on a farm, and its value is a host path that does not resolve inside
the container. Cross-step artifacts need shared storage or job attachments.

**Tasks check their own preconditions.** `Train` refuses to start without a dataset, rejects
`n_drop > topk` with a clear message rather than a qlib traceback, and `qlib-sweep` exits non-zero if
qlib recorded no metrics — so an empty grid cell cannot silently reach the plot.
