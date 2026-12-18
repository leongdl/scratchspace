# Maya 2022 Deadline 10 MayaBatch with d10run

Runs a stock Deadline 10 MayaBatch job (`d10/job_info.job` and
`d10/plugin_info.job`) unchanged on AWS Deadline Cloud. d10run, the Deadline
10 plugin runtime from the BealineD10Runtime package, runs the Deadline 10
MayaBatch plugin inside the `maya2022-mtoa-d10run` image. See
[../../README.md](../../README.md) for building the image and running the job.

The job renders with Arnold. MtoA 5.0 (Arnold 7.0) asks the license server for
`87616ARNOL_2022_0F`, which the SMF usage-based license server serves, so
unlike Maya 2020 no export and kick split is needed. MayaBatch sets
`abortOnLicenseFail`, so a missing license fails the task instead of writing a
watermarked image. `MayaToArnoldVersion=5` and `ArnoldVerbose=2` are what the
Deadline 10 Maya submitter writes for MtoA 5; with them the license checkout
shows in the task log.

## What a studio could do with Maya 2022 and d10run

| Option | What it gives a studio | Status |
|---|---|---|
| 1. MayaBatch jobs | Existing job info and plugin info files run as they are | Done: this sample, rendered on the farm with licensed Arnold |
| 2. MayaCmd jobs | The other Deadline 10 Maya plugin, which runs the `Render` command | The image has `Render`, so this should only need the MayaCmd plugin folder added to the image. Not run |
| 3. `d10run convert` / `submit` | Turns a Deadline 10 job into a job bundle and submits it | Its default bundle asks for a conda `maya=2022` package, which the deadline-cloud channel doesn't have. Use a container bundle like this one instead. Not run |
| 4. The Deadline 10 Maya submitter inside Maya 2022 | Artists keep their Deadline 10 submit dialog, and jobs go to Deadline Cloud | d10run answers as `deadlinecommand`, the command the Deadline 10 submitters call. Needs Maya 2022 on a workstation with the stock submitter and `deadlinecommand.ini` naming the farm and queue. Not tried |

## What doesn't work, or wasn't tried, with Maya 2022

- **Output names.** MayaBatch writes `teapot.png.0001` (the frame after the
  extension), Deadline 10's default for this plugin info.
- **Paths that share no folder.** When the scene, the project and the output
  directory share no folder below `/`, job attachments map `/` itself.
  MayaBatch then adds `dirmap -m "/" ...` and maps the scene path twice, so
  the scene doesn't load (`Cannot load scene "/sessions/.../sessions/..."`).
  Keep them under one folder.
- **Python 2 mode.** MayaBatch's `UsePython2` option adds `-pythonver 2`. The
  image has Maya 2022's Python 2.7 (`mayapy2`), but this wasn't run.
- **V-Ray, Redshift and other renderers.** Not installed in the image.
- **Bifrost and MayaUSD.** Their packages are left out of the image; scenes
  that need them won't load.
