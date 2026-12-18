# Maya 2020 Deadline 10 MayaBatch with d10run

Runs a stock Deadline 10 MayaBatch job (`d10/job_info.job` and
`d10/plugin_info.job`) unchanged on AWS Deadline Cloud. d10run, the Deadline
10 plugin runtime from the BealineD10Runtime package, runs the Deadline 10
MayaBatch plugin inside the `maya2020-mtoa-d10run` image. See
[../../README.md](../../README.md) for building the image and running the job.

## What a studio could do with Maya 2020 and d10run

Mainly, a studio still on Deadline 10 with Maya 2020 could send its existing
jobs to Deadline Cloud without rewriting them. This sample shows the core of
that: a stock Deadline 10 MayaBatch job ran unchanged on a service-managed
fleet (SMF) and rendered the teapot, with its texture path mapped. These are
the options, roughly in order of effort:

| Option | What it gives a studio | Status |
|---|---|---|
| 1. MayaBatch jobs | Existing job info and plugin info files run as they are | Done: this sample, rendered on the farm with Maya Software |
| 2. MayaCmd jobs | The other Deadline 10 Maya plugin, which runs the `Render` command | d10run lists MayaCmd as tested on SMF. The Maya 2020 image already has `Render`, so this should only need the MayaCmd plugin folder added to the image. Not run |
| 3. `d10run convert` / `submit` | Turns a Deadline 10 job into a job bundle and submits it. MayaBatch maps to `maya=<Version>` | Its default bundle asks for a conda `maya=2020` package, which doesn't exist. Use it with a `--plugin-table` entry or a container bundle like this one instead. Not run |
| 4. The Deadline 10 Maya submitter inside Maya 2020 | Artists keep their Deadline 10 submit dialog, and jobs go to Deadline Cloud | d10run answers as `deadlinecommand`, the command the Deadline 10 submitters call. It needs Maya 2020 on a workstation with the stock submitter and `deadlinecommand.ini` naming the farm and queue. Not tried |
| 5. Arnold through Deadline 10 plugins | A licensed Arnold render from a Deadline 10 pipeline | The two-step job of [../maya2020_mayabatch_arnold](../maya2020_mayabatch_arnold/) as Deadline 10 jobs: MayaBatch exports the `.ass` (no license needed), then Deadline 10's Arnold plugin, which d10run runs, renders it with kick 7.5 (licensed). It needs the Arnold plugin folder in the kick image plus d10run, and the `.ass` upgrade step before kick. Not built |

## What doesn't work with Maya 2020

- **Paths that share no folder.** When the scene, the project and the output
  directory share no folder below `/`, job attachments map `/` itself.
  MayaBatch then adds `dirmap -m "/" ...` and maps the scene path twice, so
  the scene doesn't load (`Cannot load scene "/sessions/.../sessions/..."`).
  Keep them under one folder.
- **Arnold inside MayaBatch.** A MayaBatch job with `Renderer=Arnold` gets the
  watermark. It runs MtoA 4.0, and the SMF license server has no license for
  that Arnold version. The fix is MtoA 5.0 for Maya 2020, or option 5.
- **V-Ray.** Jobs need a Linux V-Ray 5 or 6 build for Maya 2020, which we
  didn't have to test with.

This sample therefore renders with Maya Software, from `project/scenes/teapot_sw.ma`.
