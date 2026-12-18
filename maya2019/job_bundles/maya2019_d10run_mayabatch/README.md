# Maya 2019 Deadline 10 MayaBatch with d10run

Runs a stock Deadline 10 MayaBatch job (`d10/job_info.job` and
`d10/plugin_info.job`) unchanged on AWS Deadline Cloud. d10run, the Deadline
10 plugin runtime from the BealineD10Runtime package, runs the Deadline 10
MayaBatch plugin inside the `maya2019-mtoa-d10run` image. See
[../../README.md](../../README.md) for building the image and running the job.

The plugin info sets `Version=2019` and `Renderer=MayaSoftware`, and the job
renders `project/scenes/teapot_sw.ma` (lambert shaders, Maya lights, PNG
output). MayaBatch writes `teapot.png.0001`.

## What works with Maya 2019

| Option | What it gives a studio | Status |
|---|---|---|
| 1. MayaBatch jobs | Existing job info and plugin info files run as they are | Done: this sample, rendered on the farm with Maya Software, texture found through MayaBatch's `dirmap` |
| 2. MayaCmd jobs | The other Deadline 10 Maya plugin, which runs the `Render` command | The image has `Render`; it needs the MayaCmd plugin folder added. Not run |
| 3. `d10run convert` / `submit` | Turns a Deadline 10 job into a job bundle | Its default bundle asks for a conda `maya=2019` package, which doesn't exist. Use a container bundle like this one. Not run |
| 4. The Deadline 10 Maya submitter inside Maya 2019 | Artists keep their Deadline 10 submit dialog | d10run answers as `deadlinecommand`. Not tried |
| 5. Arnold through Deadline 10 plugins | A licensed Arnold render from a Deadline 10 pipeline | MayaBatch exports the `.ass`, then Deadline 10's Arnold plugin under d10run renders it with kick 7.5, as in [../maya2019_mayabatch_arnold](../maya2019_mayabatch_arnold/). Not built |

## What doesn't work with Maya 2019

- **Arnold inside MayaBatch.** `Renderer=Arnold` runs MtoA 3.1.2 (Arnold 5.2),
  which asks for `86985ARNOL_2018_0F`. The SMF license server answers
  `No such feature exists` (FlexNet `-5,412`), and MayaBatch's default
  `AbortOnArnoldLicenseFail` (default true in the stock `MayaBatch.param`)
  should then fail the render instead of watermarking; not run here.
- **Paths that share no folder.** When the scene, the project and the output
  directory share no folder below `/`, job attachments map `/` itself and
  MayaBatch's `dirmap` maps the scene path twice. Keep them under one folder.
- **`UsePython2`.** Maya 2019 has only Python 2.7, so the option has nothing to
  switch.
