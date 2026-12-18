# Maya 2019 on AWS Deadline Cloud, in containers

Two ways to render a Maya 2019 scene on a service-managed fleet (SMF) with
rootless Docker. The tree follows the
[deadline-cloud-samples](https://github.com/aws-deadline/deadline-cloud-samples)
layout and the [maya2020](../maya2020/) sample, which it reuses for the
Arnold 7.5 kick image and the d10run build.

| Path | What it is |
|---|---|
| `containers/maya/maya2019-centos7/` | Maya 2019.0 (build 7966, Python 2.7.11, Qt 5.6.1) and the MtoA 3.1.2 (Arnold 5.2.2) it bundles, on `aswf/ci-base:2020` (CentOS 7.9). `Dockerfile.d10run` adds d10run and the Deadline 10 MayaBatch plugin on top |
| `job_bundles/maya2019_mayabatch_arnold/` | Export with `maya -batch` in Maya 2019, render with kick 7.5 from `arnold-kick:7.5` ([maya2020](../maya2020/containers/arnold/arnold-kick-rocky9/)). Includes the path-mapping example |
| `job_bundles/maya2019_d10run_mayabatch/` | A Deadline 10 MayaBatch job (job info and plugin info files) run unchanged by d10run, rendering with Maya Software |

Both were run on an SMF Linux fleet with usage-based licensing. Each rendered
a 640x480 frame of the Utah teapot with a mapped texture.

Verified on 2026-12-18: the Arnold sample's kick 7.5 checked out a license
(`[network] authorized for "88324ARNOL_2027_0F"`) and found the texture
through `ARNOLD_PATHMAP`; the d10run sample's MayaBatch added a `dirmap` per
rule and rendered with Maya Software. Neither image has a watermark.

## Why the Arnold render is split in two

MtoA 3.1.2, the Arnold release in the Maya 2019 archive, asks the license
server for `86985ARNOL_2018_0F`. The SMF usage-based license server doesn't
serve it, so Arnold renders inside Maya 2019 get a watermark. With
`FLEXLM_DIAGNOSTICS=3` the farm log reads:

```
authorizing with default license managers: rlm, clm ...
FlexNet Licensing checkout error: No such feature exists.
Feature:       86985ARNOL_2018_0F
FlexNet Licensing error:-5,412
rendering with watermarks because of failed authorization:
 [rlm] error initializing license system:
 [rlm]  * Can't read license data (-102)
 [clm] generic license checkout error (22)
```

Without `FLEXLM_DIAGNOSTICS` only the last four lines appear. Exporting to
`.ass` needs no Arnold license. kick from Arnold 7.5 then checks out a current
license.

| Step | Image | Runs |
|---|---|---|
| Export | `maya2019-mtoa` | `maya -batch` runs `scripts/mayabatch_render.py` with `RENDER_MODE=export` and writes `output/ass/teapot.<frame>.ass` |
| Render | `arnold-kick` | `scripts/upgrade_ass_for_arnold7.py`, then `kick -o output/teapot.<frame>.png` |

An Arnold 5.2 `.ass` needs the same one change as maya2020's Arnold 6 one:
`upgrade_ass_for_arnold7.py` removes the `color_manager_syncolor` node, which
Arnold 7 no longer has. Arnold 7 then warns that `options.texture_searchpath`
and `options.procedural_searchpath` are deprecated, and still reads them;
every other node (`standard_surface`, `image`, `skydome_light`, `quad_light`,
`polymesh`, `persp_camera`, `driver_png`, `gaussian_filter`) parses
unchanged. Arnold 7's default OCIO config renders in the same linear Rec.709
space. The look is not identical: the checks render orange where the
watermarked Arnold 5 render inside Maya, with syncolor, shows them redder.

The Render step's `AbortOnLicenseFail` parameter (default 1) fails the task
when kick gets no license. Set it to 0 to test without a license server; the
image then carries the watermark.

## Path mapping

`job_bundles/maya2019_mayabatch_arnold/scripts/apply_path_mapping.py` reads
the OpenJD rules in `{{Session.PathMappingRulesFile}}` and applies them three
ways:

- `apply_dirmap(rules)` registers each rule with Maya's `dirmap`, before the
  scene opens. Use it when Maya renders.
- `map_path(path, rules)` maps one path you handle yourself, such as the
  scene or the output directory.
- `write_arnold_pathmap(rules, file)` (or
  `apply_path_mapping.py arnold-pathmap RULES OUT`) writes an `ARNOLD_PATHMAP`
  file, which kick uses to remap texture paths.

It runs in Maya 2019's Python 2.7 and in Python 3. A rule that maps `/` is
refused with a reason (see Troubleshooting), and `mayabatch_render.py` prints
any traceback to stdout and exits 1, because `maya -batch` exits 0 after an
exception in `-command`.

The Export step opens the scene without `dirmap` (so it logs the texture as
`(MISSING)` and warns "1 file texture(s) not found"; that is expected), so the `.ass` keeps the
paths as saved on the submitting machine. The Render step runs in another
session directory and maps them with its own rules through `ARNOLD_PATHMAP`.

In the d10run sample, MayaBatch maps paths itself. d10run hands it the session
rules with `--pathmap`, and the plugin adds a `dirmap` per rule, as a
Deadline 10 Worker does.

## The d10run bridge

d10run runs Deadline 10 plugins on Deadline Cloud: one static binary with an
embedded CPython, from the BealineD10Runtime package. Build its linux-64
binary with that package's `scripts/build.sh`, and take the MayaBatch plugin
from a Deadline 10.4.3.4 Repository's `plugins` folder. `Dockerfile.d10run`
copies both into the Maya 2019 image and runs `d10run --fix-plugins`. The stock MayaBatch plugin already knows Maya
2019 (`RenderExecutable2019_0` = `/usr/autodesk/maya2019/bin/maya`).

Don't publish d10run, its source or the Deadline 10 plugins outside Amazon.
The public scratchspace copy carries none of them.

## Building the images

You supply the installers. None of them, nor the d10run binary or the
Deadline 10 plugins, are in this repository.

```bash
# Maya 2019 + MtoA 3.1. DIR holds Autodesk_Maya_2019_Linux_64bit.tgz.
docker build --build-context installers=DIR \
    -t maya2019-mtoa:2019 containers/maya/maya2019-centos7

# Maya 2019 + d10run + MayaBatch.
docker build -f containers/maya/maya2019-centos7/Dockerfile.d10run \
    --build-context d10run=DIR_WITH_d10run \
    --build-context d10plugins=DEADLINE10_REPOSITORY/plugins \
    -t maya2019-mtoa-d10run:2019 containers/maya/maya2019-centos7
```

Build the kick image from [maya2020](../maya2020/README.md#building-the-images).

The 2019 archive is flat (no `Packages/` folder) and has no `MayaConfig.pit`.
The install script takes the Maya, `adlmapps14` and `adlmflexnetclient` RPMs
and MtoA's `package.zip`, and leaves out Bifrost, Substance, the FlexNet
server RPM and the setup GUI. `maya -batch` and `mayapy` run without a Maya
license or `MayaConfig.pit`. Each build runs license-free checks: an `ldd`
scan, `mayapy` loading MtoA, and a CLM checkout against `127.0.0.1` to prove
the Arnold product key is found.

Push the images to a private ECR repository. They contain licensed software.

## Running a job

1. Generate the project. The scenes store absolute texture paths, so do this
   on the machine you submit from:

   ```bash
   job_bundles/maya2019_mayabatch_arnold/scripts/make_project.sh job_bundles/maya2019_mayabatch_arnold
   job_bundles/maya2019_mayabatch_arnold/scripts/make_project.sh job_bundles/maya2019_d10run_mayabatch
   ```

2. Check the template and run one frame locally:

   ```bash
   cd job_bundles/maya2019_mayabatch_arnold
   openjd check template.yaml
   openjd run template.yaml -p MayaImage=maya2019-mtoa:2019 -p KickImage=arnold-kick:7.5 \
       -p SceneFile=$PWD/project/scenes/teapot.ma -p ProjectDir=$PWD/project \
       -p OutputDir=$PWD/output -p ScriptsDir=$PWD/scripts -p AbortOnLicenseFail=0
   ```

3. Submit, with your ECR image URIs. Keep the output directory under the same
   folder as the project (see Troubleshooting):

   ```bash
   deadline config set defaults.farm_id <FARM_ID>
   deadline config set defaults.queue_id <QUEUE_ID>
   deadline bundle submit job_bundles/maya2019_mayabatch_arnold --yes \
       -p OutputDir=$PWD/farm_output \
       -p MayaImage=<account>.dkr.ecr.<region>.amazonaws.com/legacy-dcc/maya2019:2019 \
       -p KickImage=<account>.dkr.ecr.<region>.amazonaws.com/arnold-kick:7.5
   ```

The queue needs a queue environment that sets `DOCKER_HOST` (for example a
rootless Docker daemon for the job user), job attachments, and a queue role
that can read and write the job attachments bucket and pull the images from
ECR. The tasks forward `ADSKFLEX_LICENSE_FILE`, `LM_LICENSE_FILE` and
`FLEXLM_TIMEOUT` from the worker into the container.

## Troubleshooting

- **The job fails with "maps the file system root".** Job attachments map the
  closest folder that holds every path the job names. When the scene, the
  project and the output directory share no folder below `/`, the rule maps
  `/` itself, which `dirmap` can't express, so `apply_path_mapping.py` stops
  with that message. Put the output directory in the folder that holds the
  job bundles, for example `-p OutputDir=$PWD/farm_output`.
- **Which Arnold feature is missing?** Arnold 5.2 prints only `[clm] generic
  license checkout error (22)`. Forward `FLEXLM_DIAGNOSTICS=3` into the
  container to get the FlexNet feature name and error code.
- **`[mtoa] Error loading extension library: libAdskSeExpr.so`** and
  `unable to load dynamic library .../xgen_procedural.so`: the XGen pieces of
  MtoA need Maya's XGen libraries on the library path. The teapot uses no
  XGen; ignore them unless your scenes do.
- **kick hangs in `udev_enumerate_scan_devices`, `[clm.v1] product key not
  found (44)`, `maketx ... File output failed`, yum multilib conflicts:** see
  [maya2020's Troubleshooting](../maya2020/README.md#troubleshooting); the
  same fixes are in these images and scripts.

## Not covered

- Arnold rendered inside Maya 2019 with a license, which needs a server that
  serves `86985ARNOL_2018_0F`.
- Arnold through the d10run sample (see its README); it renders with Maya
  Software.
- Maya 2019 updates (2019.1-2019.3), XGen, Bifrost, Substance, GPU rendering.
