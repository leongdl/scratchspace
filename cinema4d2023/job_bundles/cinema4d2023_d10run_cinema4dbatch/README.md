# Cinema 4D 2023 Deadline 10 Cinema4DBatch with d10run

Runs a stock Deadline 10 Cinema 4D Batch job (`d10/job_info.job` and
`d10/plugin_info.job`, with the keys the Deadline 10 Cinema 4D submitter
writes) on AWS Deadline Cloud. d10run, the Deadline 10 plugin runtime from the
BealineD10Runtime package, runs the Deadline 10 Cinema4DBatch plugin inside
the `cinema4d2023-d10run` image. See [../../README.md](../../README.md) for
building the image and running the job.

**Known issue: on a 4 GiB worker the job fails before the render**, in the
plugin's path-mapping step (a farm job). The cause is the worker's
strict memory overcommit and Cinema 4D 2023's Python 3.9, not d10run; see
below. Whether a render started this way hangs, as it does with Cinema 4D
2024.5.1, could not be tested on this fleet. For a working Deadline 10 job
use the non-batch Cinema4D plugin,
[`../cinema4d2023_d10run_cinema4d/`](../cinema4d2023_d10run_cinema4d/README.md).

Generate the project with the raw sample's generator (it needs a Cinema 4D
license). The plugin info's `FilePath` and `FilePrefix` name the image the
plugin sets in the scene's render settings, `OUTPUT_DIR/cinema4d2023_standard_`:

```bash
../cinema4d2023_render/scripts/make_project.sh "$PWD/work"
```

## What runs

The plugin starts `Commandline -nogui -noopengl -redshift-license-maxon-disable
-redshift-log-console Debug "-DeadlineConnect <port> <token> <file>"` with
`g_additionalModulePath` set to its own folder, so Commandline loads
`DeadlineConnect.pyp`, which connects back to the plugin's socket. The task
runs d10run under `../cinema4d2023_render/scripts/c4d_licensed.sh` (a copy is
in `scripts/`), which retries Cinema 4D 2023's flaky license checkout. On the
farm the plugin connected, loaded the scene and collected its texture, then
failed:

```
INFO: Connected to Cinema 4D
INFO: Loaded Scene
STDOUT: Collected 1 filepath(s)
STDOUT:   File ".../Cinema4DBatch/DeadlineConnect.pyp", line 335, in runPathMapping
STDOUT:     CallDeadlineCommand(["-CheckPathMappingInFile", pathMapFilename, pathMapFilename])
STDOUT:   File ".../python3.9/subprocess.py", line 1752, in _execute_child
STDOUT:     self.pid = _posixsubprocess.fork_exec(
STDOUT: OSError: [Errno 12] Cannot allocate memory
Error: Error: RenderTask: Unexpected exception (Failed to Run Script)
```

## Why

`DeadlineConnect.pyp` maps the scene's paths by running `deadlinecommand`
with `subprocess.Popen`, from inside Commandline. Python 3.9 (Cinema 4D
2023's) starts a child with `fork()`, which needs the kernel to commit a copy
of Commandline's whole writable address space. The worker has strict
overcommit and no swap, so the fork is refused. A diagnostic job on the same
fleet and image:

| Check | Result |
|---|---|
| `/proc/sys/vm/overcommit_memory` (host and container) | `2` (strict), `overcommit_ratio` 100 |
| `/proc/meminfo` | `MemTotal` 3940168 kB, `SwapTotal` 0, `CommitLimit` 3940168 kB |
| c4dpy: `subprocess.run(["/bin/echo", ...])` | `OSError(12, 'Cannot allocate memory')` |
| c4dpy: `os.posix_spawn("/bin/echo", ...)` | runs |

Cinema 4D 2024's Python 3.11 uses `vfork()`, which commits nothing, so the
same plugin got past this step with 2024. A fix needs one of: a worker with
more memory (the fleet allows 8 GiB; this one had 4), a fleet host
configuration with `vm.overcommit_memory` 0 or 1, or `DeadlineConnect.pyp`
starting `deadlinecommand` with `posix_spawn`.

## What a studio could do with Cinema 4D 2023 and d10run

| Option | What it gives a studio | Status |
|---|---|---|
| 1. Cinema4DBatch jobs | Existing job info and plugin info files run as they are | Fails before the render on a 4 GiB worker (above); not tested on a larger one |
| 2. Cinema4D (non-batch) jobs | The plugin runs `Commandline -render <scene> -frame F F -oimage ...` per task | Works: `../cinema4d2023_d10run_cinema4d/`, with a c4dpy step for the paths inside the scene |
| 3. `d10run convert` / `submit` | Turns a Deadline 10 job into a job bundle and submits it | Not run |
| 4. The Deadline 10 submitter inside Cinema 4D 2023 | Artists keep their submit dialog | Not tried |

## Configuration this image needs

- `C4D_2023_RenderExecutable` has no Linux default in the stock plugin
  (`.param` lists only Windows and macOS paths). The image writes
  `Cinema4DBatch.dlinit` with `/opt/maxon/cinema4dr2023.103/bin/Commandline`
  (and `Cinema4D.dlinit` the same, for the non-batch plugin).
- The plugin passes `cinema4d_LICENSE` as `g_licenseServerRLM=` only for
  versions 21 to 25; for `Version=2023` it passes nothing, and Cinema 4D reads
  `g_licenseServerRLM` and `RLM_LICENSE` from the environment, which the task
  forwards and `c4d_licensed.sh` sets.
- `deadlinecommand`, which `DeadlineConnect.pyp` runs from `PATH` to map
  paths, is d10run under that name.

## Not tried

Region rendering, takes, multipass, `LocalRendering`, Arnold, V-Ray, Octane
and Redshift exports, script jobs, GPU, a worker with more than 4 GiB.
