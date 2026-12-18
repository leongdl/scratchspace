# Maya 2020 on AWS Deadline Cloud, in containers

Two ways to render a Maya 2020 scene on a service-managed fleet (SMF) with
rootless Docker. The tree follows the
[deadline-cloud-samples](https://github.com/aws-deadline/deadline-cloud-samples)
layout so each folder can move there as it is.

| Path | What it is |
|---|---|
| `containers/maya/maya2020-centos7/` | Maya 2020.0 and the MtoA 4.0 (Arnold 6) it bundles, on `aswf/ci-base:2020` (CentOS 7.9, VFX Platform 2020). `Dockerfile.d10run` adds d10run and the Deadline 10 MayaBatch plugin on top |
| `containers/arnold/arnold-kick-rocky9/` | Standalone Arnold 7.5 `kick`, from an MtoA 5.6 installer, on Rocky Linux 9 |
| `job_bundles/maya2020_mayabatch_arnold/` | Export with `maya -batch` in Maya 2020, render with kick 7.5. Includes the path-mapping example |
| `job_bundles/maya2020_d10run_mayabatch/` | A Deadline 10 MayaBatch job (job info and plugin info files) run unchanged by d10run |

Both were run on an SMF Linux fleet with usage-based licensing. Each rendered
a 640x480 frame of the Utah teapot with a mapped texture.

## Why the Arnold render is split in two

MtoA 4.0, the Arnold release for Maya 2020, asks the license server for
`87287ARNOL_2020_0F`. The SMF usage-based license server doesn't serve that
feature, so Arnold renders inside Maya 2020 get a watermark:

```
FlexNet Licensing checkout error: No such feature exists.
Feature:       87287ARNOL_2020_0F
```

Exporting to `.ass` needs no Arnold license. kick from Arnold 7.5 then checks
out a current license (`[network] authorized for "88324ARNOL_2027_0F"`).

| Step | Image | Runs |
|---|---|---|
| Export | `maya2020-mtoa` | `maya -batch` runs `scripts/mayabatch_render.py` with `RENDER_MODE=export` and writes `output/ass/teapot.<frame>.ass` |
| Render | `arnold-kick` | `scripts/upgrade_ass_for_arnold7.py`, then `kick -o output/teapot.<frame>.png` |

`upgrade_ass_for_arnold7.py` removes the `color_manager_syncolor` node that
MtoA 4.0 writes, which Arnold 7 no longer has. Arnold 7's default OCIO config
renders in the same linear Rec.709 space.

## Path mapping

`job_bundles/maya2020_mayabatch_arnold/scripts/apply_path_mapping.py` reads
the OpenJD rules in `{{Session.PathMappingRulesFile}}` and applies them three
ways:

- `apply_dirmap(rules)` registers each rule with Maya's `dirmap`, before the
  scene opens. Use it when Maya renders.
- `map_path(path, rules)` maps one path you handle yourself, such as the
  scene or the output directory.
- `write_arnold_pathmap(rules, file)` (or
  `apply_path_mapping.py arnold-pathmap RULES OUT`) writes an `ARNOLD_PATHMAP`
  file, which kick uses to remap texture paths.

The Export step opens the scene without `dirmap`, so the `.ass` keeps the
paths as saved on the submitting machine. The Render step runs in another
session directory and maps them with its own rules through `ARNOLD_PATHMAP`.

In the d10run sample, MayaBatch maps paths itself. d10run hands it the session
rules with `--pathmap`, and the plugin adds a `dirmap` per rule, as a
Deadline 10 Worker does.

## Building the images

You supply the installers. None of them, nor the d10run binary or the
Deadline 10 plugins, are in this repository.

```bash
# Maya 2020 + MtoA 4.0. DIR holds Autodesk_Maya_2020*_Linux_64bit.tgz.
docker build --build-context installers=DIR \
    -t maya2020-mtoa:2020 containers/maya/maya2020-centos7

# Arnold 7.5 kick. DIR holds MtoA-5.6.*-linux-*.run.
docker build --build-context installers=DIR \
    -t arnold-kick:7.5 containers/arnold/arnold-kick-rocky9

# Maya 2020 + d10run + MayaBatch.
docker build -f containers/maya/maya2020-centos7/Dockerfile.d10run \
    --build-context d10run=DIR_WITH_d10run \
    --build-context d10plugins=DEADLINE10_REPOSITORY/plugins \
    -t maya2020-mtoa-d10run:2020 containers/maya/maya2020-centos7
```

Each build runs license-free checks: an `ldd` scan, `mayapy` loading MtoA, and
a CLM checkout against `127.0.0.1` to prove the Arnold product key is found.

d10run is the Deadline 10 plugin runtime from the BealineD10Runtime package.
Build its linux-64 binary with that package's `scripts/build.sh` and point the
`d10run` build context at the folder holding it.

Push the images to a private ECR repository. They contain licensed software.

## Running a job

1. Generate the project. The scenes store absolute texture paths, so do this
   on the machine you submit from:

   ```bash
   job_bundles/maya2020_mayabatch_arnold/scripts/make_project.sh job_bundles/maya2020_mayabatch_arnold
   job_bundles/maya2020_mayabatch_arnold/scripts/make_project.sh job_bundles/maya2020_d10run_mayabatch
   ```

2. Check the template and run one frame locally:

   ```bash
   cd job_bundles/maya2020_mayabatch_arnold
   openjd check template.yaml
   openjd run template.yaml -p MayaImage=maya2020-mtoa:2020 -p KickImage=arnold-kick:7.5 \
       -p SceneFile=$PWD/project/scenes/teapot.ma -p ProjectDir=$PWD/project \
       -p OutputDir=$PWD/output -p ScriptsDir=$PWD/scripts
   ```

   Without a license server kick stops with `abort_on_license_fail`. The
   export and the path mapping are still checked.

3. Submit, with your ECR image URIs:

   ```bash
   deadline bundle submit job_bundles/maya2020_mayabatch_arnold --yes \
       --farm-id <farm-id> --queue-id <queue-id> \
       -p MayaImage=<account>.dkr.ecr.<region>.amazonaws.com/maya2020-mtoa:2020 \
       -p KickImage=<account>.dkr.ecr.<region>.amazonaws.com/arnold-kick:7.5
   ```

The queue needs:
- A queue environment that sets `DOCKER_HOST`, such as one that starts a
  rootless Docker daemon for the job user.
- Job attachments.
- A queue role that can read and write the job attachments bucket, and has
  `ecr:GetAuthorizationToken` plus `ecr:BatchGetImage`,
  `ecr:GetDownloadUrlForLayer` and `ecr:BatchCheckLayerAvailability` on the
  image repositories.

The tasks forward `ADSKFLEX_LICENSE_FILE`, `LM_LICENSE_FILE` and
`FLEXLM_TIMEOUT` from the worker into the container. On an SMF fleet the
worker sets the first and last for usage-based licensing.

## Troubleshooting

- **The job fails with "maps the file system root".** Job attachments map the
  closest folder that holds every path the job names. When the scene, the
  project and the output directory share no folder below `/`, the rule maps
  `/` itself, which `dirmap` can't express, so `apply_path_mapping.py` stops
  with that message. Keep the project and the output directory under one
  folder (the default `submit.sh` output folder is beside the project).
- **kick hangs or aborts with `realloc(): invalid pointer` in
  `udev_enumerate_scan_devices`.** FlexNet's host ID scan crashes in libudev
  under rootless Docker. The kick image removes `libudev.so.1` for this
  reason. Don't add a package that brings it back.
- **`[clm.v1] product key not found (44)`.** The thin-client `.pit` file has no
  Arnold key. The Maya 2020 image copies MtoA's `bin/ProductInformation.pit`,
  and the kick image uses its own from the MtoA 5.6 payload.
- **`maketx ERROR: Could not open ... (File output failed)`.** Arnold tried to
  write a `.tx` next to a read-only input texture. The render scripts turn
  automatic `.tx` generation off.
- **yum fails with multilib version problems on the CentOS 7 base.** The base
  image ships i686 copies of the X11 libraries. The Dockerfile installs only the
  packages the base lacks, so yum doesn't try to upgrade them.

## Not covered

- Arnold rendered inside Maya 2020 with a license, which needs a server that
  serves `87287ARNOL_2020_0F`.
- Arnold through the d10run sample: MayaBatch with `Renderer=Arnold` runs
  Arnold 6 inside Maya and gets the watermark. That sample renders with Maya
  Software.
- GPU rendering, and Maya versions other than 2020.
