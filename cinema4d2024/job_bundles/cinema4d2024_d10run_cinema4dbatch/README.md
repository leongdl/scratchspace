# Cinema 4D 2024 Deadline 10 Cinema4DBatch with d10run

Runs a stock Deadline 10 Cinema 4D Batch job (`d10/job_info.job` and
`d10/plugin_info.job`, with the keys the Deadline 10 Cinema 4D submitter
writes) on AWS Deadline Cloud. d10run, the Deadline 10 plugin runtime from the
BealineD10Runtime package, runs the Deadline 10 Cinema4DBatch plugin inside
the `cinema4d2024-d10run` image. See [../../README.md](../../README.md) for
building the image and running the job.

**Known issue: the job starts, loads the scene and maps its paths, then
hangs in the render and never writes an image** (a farm
job, canceled after 7 minutes). The cause
is Cinema 4D 2024.5.1 on Linux, not d10run; see below. For a working
Deadline 10 job use the non-batch Cinema4D plugin,
[`../cinema4d2024_d10run_cinema4d/`](../cinema4d2024_d10run_cinema4d/README.md).

Generate the project with the raw sample's generator (it needs a Cinema 4D
license). The plugin info's `FilePath` and `FilePrefix` name the image the
plugin sets in the scene's render settings, `OUTPUT_DIR/cinema4d2024_standard_`:

```bash
../cinema4d2024_render/scripts/make_project.sh "$PWD/work"
```

## What runs

The plugin starts `Commandline -nogui -noopengl -redshift-license-maxon-disable
-redshift-log-console Debug "-DeadlineConnect <port> <token> <file>"` with
`g_additionalModulePath` set to its own folder, so Commandline loads
`DeadlineConnect.pyp`, which connects back to the plugin's socket. On the farm
that worked, and the log shows each step:

```
d10run: ListeningSocket on port 46171 accepted a connection from 127.0.0.1:38736
INFO: Connected to Cinema 4D
STDOUT: Loading Scene: /sessions/.../work/project/scene.c4d
INFO: Loaded Scene
STDOUT: Running Path Mapping
STDOUT: Collected 1 filepath(s)
STDOUT: Mapping path: /home/.../project/textures/checker.png -> /sessions/.../work/project/textures/checker.png
INFO: Done Path Mapping
INFO: Rendering main output to network drive
STDOUT: Running Script: /tmp/d10run-7/thread0_temp/c4d_Batch_Script.py
```

Then nothing: the script the plugin generates starts `RenderDocument` in a
`C4DThread` and waits for it, and the render never starts. Commandline's
threads sit in `futex` waits, with no render threads. Two jobs were left
for 7 and 13 minutes (the 13-minute one on an earlier image and bundle) and canceled; the same frame renders in 1.2 s through
Commandline `-render`.

## Why

`DeadlineConnect.pyp` runs the plugin's commands, the render included, from
its `PluginMessage(C4DPL_COMMANDLINEARGS)` handler, which holds Cinema 4D's
main thread for the whole job. Diagnostic jobs on the same fleet and image
separated the parts:

| Run | Result |
|---|---|
| c4dpy script: `RenderDocument` in a `C4DThread`, `Wait(True)` (the plugin's code) | rendered in 1.2 s |
| Commandline with a 60-line `.pyp` doing the same from `C4DPL_COMMANDLINEARGS`, no d10run | hung until a 240 s timeout |
| the same `.pyp`, after a `subprocess` call as the path mapping step makes | hung until a 240 s timeout |

So a render started from `C4DPL_COMMANDLINEARGS` does not finish in
Commandline 2024.5.1 on Linux, with or without d10run. The plugin would need
to render outside that handler (for example from a timer or after start-up
finishes), which means changing `DeadlineConnect.pyp`.

## What a studio could do with Cinema 4D 2024 and d10run

| Option | What it gives a studio | Status |
|---|---|---|
| 1. Cinema4DBatch jobs | Existing job info and plugin info files run as they are | Starts, maps paths, hangs in the render (above) |
| 2. Cinema4D (non-batch) jobs | The plugin runs `Commandline -render <scene> -frame F F -oimage ...` per task | Works: `../cinema4d2024_d10run_cinema4d/`, with a c4dpy step for the paths inside the scene |
| 3. `d10run convert` / `submit` | Turns a Deadline 10 job into a job bundle and submits it | Its default bundle asks for a conda `cinema4d` package. Not run |
| 4. The Deadline 10 submitter inside Cinema 4D 2024 | Artists keep their submit dialog | Not tried |

## Configuration this image needs

- `C4D_2024_RenderExecutable` has no Linux default in the stock plugin
  (`.param` lists only Windows and macOS paths). The image writes
  `Cinema4DBatch.dlinit` with `/opt/maxon/cinema4dr2024.501/bin/Commandline`
  (and `Cinema4D.dlinit` the same, for the non-batch plugin).
- The plugin passes `cinema4d_LICENSE` as `g_licenseServerRLM=` only for
  versions 21 to 25; for `Version=2024` it passes nothing, and Cinema 4D reads
  `g_licenseServerRLM` from the environment, which the task forwards.
- `deadlinecommand`, which `DeadlineConnect.pyp` runs from `PATH` to map
  paths, is d10run under that name.

## Not tried

Region rendering, takes, multipass, `LocalRendering`, Arnold, V-Ray, Octane
and Redshift exports, script jobs, GPU.
