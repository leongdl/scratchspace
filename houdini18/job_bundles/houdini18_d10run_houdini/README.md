# Houdini 18.5 Deadline 10 Houdini with d10run

Runs a stock Deadline 10 Houdini job (`d10/job_info.job` and
`d10/plugin_info.job`, with the keys the Deadline 10 Houdini submitter
writes) unchanged on AWS Deadline Cloud. d10run, the Deadline 10 plugin
runtime from the BealineD10Runtime package, runs the Deadline 10 Houdini
plugin inside the `houdini18-d10run` image. See
[../../README.md](../../README.md) for building the image and running the job.

Generate the project with the raw sample's generator (it needs a Houdini
license). The plugin info's `Output` names a file in the OutputDir you submit
with, as the submitter writes the ROP's image path:

```bash
../houdini18_render/scripts/make_project.sh "$PWD/work"
```

The plugin starts `hython hrender_dl.py -f F F 1 -o <Output> -d /out/mantra1
-tempdir <temp> <scene>` per task. Before that it sets `HOUDINI_PATHMAP` from
the session's rules (`Set HOUDINI_PATHMAP to {"/home/.../project":
"/sessions/.../project"}` in the task log), and after loading the scene
`hrender_dl.py` rewrites the scene's file parameters with
`deadlinecommand --CheckPathMappingInFile`, which d10run answers. hython
checks out a Houdini Engine license and Mantra renders, both from
`SESI_LMHOST`, which the task forwards from the worker.

`Version=18.5` selects the plugin's `Houdini18_5_Hython_Executable`, whose
Linux default `/opt/hfs18.5/bin/hython` is the link the image installs.
`hrender_dl.py` runs inside hython, so on Houdini's Python 2.7; d10run's
`--fix-plugins` edits to it (one doubled string escape) keep it valid 2.7.

## What a studio could do with Houdini 18.5 and d10run

| Option | What it gives a studio | Status |
|---|---|---|
| 1. Houdini jobs, Mantra ROP | Existing job info and plugin info files run as they are | Done: this sample, rendered on the farm with a usage-based license |
| 2. Houdini jobs, Karma (USD Render ROP) | Same, `OutputDriver=/out/karma1` and its `Output` | 18.5 renders Karma through a USD Render ROP on a LOP stage. Not run through d10run (the raw sample rendered it) |
| 3. `d10run convert` / `submit` | Turns a Deadline 10 job into a job bundle and submits it | Its default bundle asks for a conda `houdini` package. Use a container bundle like this one instead. Not run |
| 4. The Deadline 10 Houdini submitter inside Houdini 18.5 | Artists keep their Deadline 10 submit ROP, and jobs go to Deadline Cloud | d10run answers as `deadlinecommand`, the command the submitter calls. Needs Houdini on a workstation with the stock submitter and `deadlinecommand.ini` naming the farm and queue. Not tried |

## What doesn't work, or wasn't tried, with Houdini 18.5

- **Simulation jobs (`SimJob=True`).** The plugin finds the sim tracker
  through the Deadline 10 Repository; d10run refuses these jobs.
- **Tile and region rendering, wedges.** Tile jobs need Deadline 10's tile
  assembly; wedges change what a task means. Not run.
- **IFD export jobs and standalone Mantra.** The plugin info `IFD` key and
  the Mantra plugin were not run.
- **Paths that share no folder.** When the scene, the project and the output
  directory share no folder below `/`, job attachments map `/` itself, and
  `HOUDINI_PATHMAP` with `/` rewrites every absolute path. Keep them under one
  folder.
- **GPU, OpenCL, Redshift, Arnold.** The image has no GPU driver and no
  third-party renderers.
