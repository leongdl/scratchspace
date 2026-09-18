# Black-Scholes surface sweep, as an Open Job Description job

An [Open Job Description](https://github.com/OpenJobDescription) job that prices Black-Scholes
call or put surfaces inside the [`quant/aqf`](../) image — one task per volatility, each computing a
full moneyness × maturity grid — then draws the price, delta and gamma surfaces in a dependent
step. It uses the `WRAP_ACTIONS` and `EXPR` extensions so the job template contains no container
knowledge.

Modelled on the OpenFOAM sample in `deadline-cloud-samples/containers/openfoam/templates/` for the
wrap environment, and on `job_bundles/mujoco_sim_to_policy/` for the step-dependency shape.

![The price, delta and gamma surfaces plus the swept volatility dimension](example-surfaces.png)

*The committed plot above is the output of the verified run below. `sessions/` is gitignored, so
this is a copy of `sessions/output/rust-surfaces.png`.*

## The sweep is the quant's dimensions

Three axes, from the workload notes in [`../../background.md`](../../background.md):

| Axis | Where it appears | Parameter |
|---|---|---|
| moneyness `K/S₀` | x axis of every surface | `MoneynessRange` |
| maturity `T` | y axis of every surface | `MaturityRange` |
| volatility `σ` | **one task per slice** | `VolPctRange` |

The outputs are values, not timings: `price, delta, gamma, vega, theta, vanna, volga` at every grid
point, from the sample's own `BSM.hpp`. Compute time is still recorded per slice and totalled, but
it is a footnote in the summary rather than the subject of the plot.

This needs `bs_surface`, the driver built into the image from
[`../scripts/bs_surface.cpp`](../scripts/bs_surface.cpp). The upstream binaries
(`BlackScholes_cpu` and friends) are benchmarks — fixed compile-time grid, timings only, no values —
so they cannot answer a question about the shape of a surface.

## Files

| File | Purpose |
|---|---|
| `blackscholes-sweep-job.yaml` | The job. `EXPR` only — no mention of docker. |
| `local-docker-wrap-env.yaml` | `WRAP_ACTIONS` hooks that run each action in a container on this workstation. |
| `run-simulation.sh` | Runs the job, then checks the artifacts rather than trusting the exit code. |
| `.gitignore` | Keeps `sessions/` out of git. |

## Prerequisites

* Docker, and the image built from the parent directory:

  ```console
  cd .. && docker build -t quant/aqf .
  ```

  It must contain `bs_surface_cpu` and `aqf-plot`; `run-simulation.sh` checks for both up front,
  because an older image would otherwise run every task and then fail at the plot.

* **A current [openjd-rs](https://github.com/OpenJobDescription/openjd-rs).** This job uses a
  step-level `let`, which openjd-rs resolves correctly inside a `WRAP_ACTIONS` hook.
  `openjd-cli` 0.7.5 does **not** — it fails every task with
  `let binding 'slice_csv': Undefined variable: 'results_dir'`. Verified with an isolated probe
  against both. Build it with:

  ```console
  cd ~/work/openjd/openjd-rs && cargo build --release
  ```

Nothing else. No data to download: the pricing driver generates the grid.

## Quick start

```console
./run-simulation.sh            # rust, the default
./run-simulation.sh path       # whichever openjd is on PATH
./run-simulation.sh python     # warns first; expected to fail on openjd-cli 0.7.5
```

Everything lands under `sessions/`:

```
sessions/results/<impl>/vol-<pct>.csv     one grid slice per task
sessions/results/<impl>/vol-<pct>.timing  that slice's point count and compute time
sessions/output/<impl>-surfaces.csv       every slice concatenated
sessions/output/<impl>-surfaces.png       the plot
sessions/output/<impl>-summary.txt        the ATM table, as printed to the log
sessions/output/<impl>-env.txt            SDK, model inputs, grid — provenance
sessions/logs/sweep-<impl>.log            the session log
```

## Parameters

Every knob is a job parameter, so scaling up never means editing a template.

| Parameter | Default (local) | Notes |
|---|---|---|
| `VolPctRange` | `15,25,40` | **The sweep.** Whole percent, OpenJD integer range expression: `15,25,40`, `10-80:5`. One task per value. |
| `MoneynessRange` | `0.7:1.3:61` | `min:max:steps`. 30% ITM to 30% OTM in 1% steps. |
| `MaturityRange` | `0.02:2.0:48` | `min:max:steps`, years. About a week out to two years. |
| `Spot` / `Rate` | `100.0` / `0.02` | Strikes are moneyness × `Spot`. |
| `OptionType` | `call` | Or `put`; greeks follow the same side. |
| `Binary` | `bs_surface_cpu` | Or `bs_surface_gpu`, which needs `--gpus` the local wrap env does not pass. |
| `PlotVolPct` | *(empty)* | Which slice the three surfaces are drawn for. Empty means the middle one. |
| `PlotTitle` | `Black-Scholes price and greek surfaces` | Drawn on the plot. |
| `SessionDir` | `/mnt/session` | Root of the shared tree **as seen inside the container**. |
| `ResultsSubdir` / `OutputSubdir` | `results` / `output` | Relative to `SessionDir`. |
| `RunPrefix` | `local` | Names the results dir and output files. |

The default is deliberately small — 3 slices, 8,784 points, under 10 seconds. For the cloud:

```console
VOL_PCT_RANGE=5-80:1 MONEYNESS=0.5:1.5:601 MATURITY=0.02:5.0:480 ./run-simulation.sh rust
```

That is 76 tasks of 288,480 points each.

## Two steps, wired with a dependency

```
Price (N tasks, one per volatility)  ->  Plot (1 task)
└─ writes results/<prefix>/vol-NN.csv    └─ concatenates them, draws the PNG
```

The plot is a **Step**, not the job environment's `onExit`. As a step it is observable (its own log,
its own success or failure), retryable on its own, and re-runnable without re-pricing — `--step Plot`
alone re-draws from CSVs already on disk, which is what you want while iterating on a chart. An
`onExit` hook is none of those things.

Mapped onto the three `WRAP_ACTIONS` hooks:

| Job action | Wrap hook | What runs in the container |
|---|---|---|
| `Surfaces` `onEnter` | `onWrapEnvEnter` | make dirs, record provenance |
| `FreshResults` `onEnter` | `onWrapEnvEnter` | clear stale slices — **`Price` only** |
| `Price` `onRun` (×N) | `onWrapTaskRun` | price one volatility slice |
| `Plot` `onRun` | `onWrapTaskRun` | concatenate slices, draw the PNG |

`FreshResults` is a `stepEnvironments` entry scoped to `Price` rather than a job environment. The job
environment is entered again before `Plot`, so clearing results there would delete the slices `Price`
had just written. Verified in the log: `FreshResults` exits before the `Plot` task starts.

## Verified run

16-core x86_64 Linux host, docker 25.0, `quant/aqf` on nvhpc 26.5, openjd-rs `158eb0e`. **9 seconds**
for 3 slices and 8,784 option prices, of which 27 ms is pricing — the rest is four container starts
and matplotlib's import.

```
    vol         grid   ATM price  ATM delta   ATM gamma   max gamma
 15.00%        61x48     10.3881     0.6159    0.018008    0.187982
 25.00%        61x48     15.8041     0.6141    0.010819    0.112791
 40.00%        61x48     23.8473     0.6382    0.006625    0.070480
```

The numbers behave the way the model requires, which is the real check that the wiring is right: ATM
price rises with volatility, ATM gamma falls as volatility spreads the distribution, and the 2-year
ATM call delta sits just above 0.5 because of the 2% drift. On the plot, gamma spikes at ATM and
short maturity, delta saturates toward 1 deep ITM and 0 deep OTM, and higher volatility flattens the
delta transition.

## Notes and gotchas

**`command: docker` with separate argv entries, not a composed shell string.** Wrapping the
`docker run` line in a host-side `bash -c` puts an extra shell between `repr_sh()` and the container,
and that shell mangles the forwarded script — it arrives with literal backslash-quote sequences and
dies with ``unexpected EOF while looking for matching `'``. Hit while writing this; the OpenFOAM
sample's shape avoids it.

**`bash -c` is named explicitly, and it is `-c` not `-lc`.** The OpenFOAM image's `ENTRYPOINT` is
`bash -lc`, so a composed string alone suffices there. The nvhpc base image's entrypoint just execs
its argv, so the shell has to be named. A *login* shell would re-run `/etc/profile`, which can
rewrite `PATH` — and `PATH` is where `/work` and the nvhpc runtime libraries live.

**`SessionDir` is not `{{ Session.WorkingDirectory }}` / `$OPENJD_SESSION_WORKING_DIR`.** OpenJD
provides those, but they are the wrong mechanism for a sweep's artifacts: the session working
directory is documented as temporary scratch for one Session and is removed afterwards; each step
gets its own session on a farm, so `Plot` would not see `Price`'s slices (locally the CLI happens to
run both steps in one session, so it would appear to work and then break on scale-out); and its
value is a host path that does not resolve inside the container — verified unset in there, since
`docker run` does not inherit host env. Cross-step artifacts want job attachments or shared storage,
which is what `mujoco_sim_to_policy` uses a `dataFlow: INOUT` `PATH` parameter for.

**Embedded files do not work here.** OpenJD's `embeddedFiles` resolve to a *host* path under the
session working directory, which is not valid inside the container. Hence inline `bash -c` scripts.

**Tasks check the finance, not just the plumbing.** Each slice must have exactly
`moneyness_steps × maturity_steps + 1` lines, and **delta must be monotonic in strike along each
fixed maturity**. That second check caught a real bug while it was being written: the first version
compared adjacent CSV rows, but `bs_surface` emits rows moneyness-major, so consecutive lines share a
moneyness and step through maturity. It now sorts by maturity then moneyness first.

**The image also self-checks at build time.** It prices a small grid and asserts ITM calls exceed
intrinsic, then plots two real volatility slices and asserts the PNG is a plausible size — so a
broken pricing or plotting chain fails the build rather than the user.
