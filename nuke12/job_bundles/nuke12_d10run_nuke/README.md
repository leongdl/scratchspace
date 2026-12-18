# Nuke 12.2 Deadline 10 Nuke with d10run

Runs a stock Deadline 10 Nuke job (`d10/job_info.job` and
`d10/plugin_info.job`, with the keys the Deadline 10 Nuke submitter writes)
unchanged on AWS Deadline Cloud. d10run, the Deadline 10 plugin runtime from
the BealineD10Runtime package, runs the Deadline 10 Nuke plugin inside the
`nuke12-d10run` image. See [../../README.md](../../README.md) for building the
image and running the job.

Generate the project with the raw sample's generator. The second argument is
the folder the Write node saves, and must be the OutputDir you submit with:

```bash
../nuke12_render/scripts/make_project.sh . "$PWD/output"
```

The plugin runs in batch mode (`BatchMode=True`, the submitter default): it
starts `Nuke12.2 -V 2 -t <script copy>` and sends `nuke.execute("Write1", F,
F, 1)` over standard input, which is why the task uses `docker exec -i`.
Before that it copies the script and rewrites every path in it with the
session's rules (`CheckPathMapping: Swapped " file /home/.../checker.png"
with " file /sessions/.../checker.png"` in the task log). Nuke checks out a
render license (`nuke 2021.0903 render only`, RLM feature `nuke_r`) from
`foundry_LICENSE`, which the task forwards from the worker.

## What a studio could do with Nuke 12.2 and d10run

| Option | What it gives a studio | Status |
|---|---|---|
| 1. Nuke jobs, batch mode | Existing job info and plugin info files run as they are | Done: this sample, rendered on the farm with a usage-based license |
| 2. Nuke jobs, `BatchMode=False` | The plugin runs `Nuke12.2 -x -F F-F` per task instead | Should only need `BatchMode=False` in the plugin info. Not run |
| 3. `d10run convert` / `submit` | Turns a Deadline 10 job into a job bundle and submits it | Its default bundle asks for a conda `nuke` package. Use a container bundle like this one instead. Not run |
| 4. The Deadline 10 Nuke submitter inside Nuke 12.2 | Artists keep their Deadline 10 submit dialog, and jobs go to Deadline Cloud | d10run answers as `deadlinecommand`, the command the submitter calls. Needs Nuke on a workstation with the stock submitter and `deadlinecommand.ini` naming the farm and queue. Not tried |

## What doesn't work, or wasn't tried, with Nuke 12.2

- **Output folder.** The plugin writes where the Write node points, after
  path mapping. A Write path outside every attached folder is not mapped, so
  Nuke writes to a worker path nothing uploads.
- **Paths that share no folder.** When the script, the project and the output
  directory share no folder below `/`, job attachments map `/` itself, and
  the plugin's text replace rewrites every absolute path in the script. Keep
  them under one folder.
- **Movies and `WriteNodesAsSeparateJobs`.** `BatchModeIsMovie=True` renders
  the whole frame range in one task; `WriteNodesAsSeparateJobs` changes what a
  frame number means. Neither was run.
- **NukeX, GPU, OFX plugins.** `NukeX=True` asks for a `nukex_r` license;
  not tried. The image has no GPU driver.
- **Performance Profiler.** Writes into the Deadline 10 jobs data folder,
  which d10run fakes under `/tmp`. Not tried.
