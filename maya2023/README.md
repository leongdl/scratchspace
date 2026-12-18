# Maya 2023 on AWS Deadline Cloud, in containers

Two ways to render a Maya 2023 scene on a service-managed fleet (SMF) with
rootless Docker. The tree follows the
[deadline-cloud-samples](https://github.com/aws-deadline/deadline-cloud-samples)
layout so each folder can move there as it is.

| Path | What it is |
|---|---|
| `containers/maya/maya2023-centos7/` | Maya 2023.0 and the MtoA 5.1.0 (Arnold 7.1.0.0) it bundles, on `aswf/ci-base:2022` (CentOS 7.9, VFX Platform 2022, which matches Maya 2023's Python 3.9 and Qt 5.15; not the Rocky 8 `ci-base:2023`). `Dockerfile.d10run` adds d10run and the Deadline 10 MayaBatch plugin on top |
| `job_bundles/maya2023_mayabatch_arnold/` | Arnold rendered inside `maya -batch`, licensed. Includes the path-mapping example |
| `job_bundles/maya2023_d10run_mayabatch/` | A Deadline 10 MayaBatch job (job info and plugin info files) run unchanged by d10run, also rendering with Arnold |

Both were run on an SMF Linux fleet with usage-based licensing. Each rendered
a 640x480 frame of the Utah teapot with a mapped texture and no watermark.

Unlike Maya 2020, no `.ass` export and kick split is needed: the license
server serves the Arnold 7.1 feature MtoA 5.1 asks for.

```
[network] authorized for "87752ARNOL_2023_0F" in 0:00.61
```

## The d10run bridge

d10run runs Deadline 10 plugins on Deadline Cloud: one static binary with an
embedded CPython, no .NET, no Deadline Repository and no database. It comes
from the BealineD10Runtime package and is not included here.

`Dockerfile.d10run` copies the binary to `/opt/d10run/bin/d10run`, links
`deadlinecommand` to it, copies the stock Deadline 10.4.3.4 MayaBatch plugin
to `/opt/deadline10/plugins/MayaBatch` and runs `d10run --fix-plugins` on it.
The plugin's default Maya 2023 executable, `/usr/autodesk/maya2023/bin/maya`,
is where the image installs it, so no plugin configuration is needed.

This folder carries neither d10run nor the Deadline 10 plugins. Supply both
at build time.

## Path mapping

`job_bundles/maya2023_mayabatch_arnold/scripts/apply_path_mapping.py` reads
the OpenJD rules in `{{Session.PathMappingRulesFile}}`:

- `apply_dirmap(rules)` registers each rule with Maya's `dirmap`, before the
  scene opens. The raw sample uses it.
- `map_path(path, rules)` maps one path you handle yourself, such as the
  scene or the output directory.
- `write_arnold_pathmap(rules, file)` writes an `ARNOLD_PATHMAP` file, for a
  kick render of an exported `.ass`. This sample doesn't need it.

In the d10run sample MayaBatch maps paths itself. d10run hands it the session
rules with `--pathmap`, and the plugin adds a `dirmap` per rule, as a
Deadline 10 Worker does.

## Building the images

You supply the installer. It, the d10run binary and the Deadline 10 plugins
are not in this repository.

```bash
# Maya 2023 + MtoA 5.1. DIR holds Autodesk_Maya_2023*_Linux_64bit.tgz.
docker build --build-context installers=DIR \
    -t maya2023-mtoa:2023 containers/maya/maya2023-centos7

# Maya 2023 + d10run + MayaBatch.
docker build -f containers/maya/maya2023-centos7/Dockerfile.d10run \
    --build-context d10run=DIR_WITH_d10run \
    --build-context d10plugins=DEADLINE10_REPOSITORY/plugins \
    -t maya2023-mtoa-d10run:2023 containers/maya/maya2023-centos7
```

The install takes the Maya, `adlmapps25` and `adskflexnetclient` RPMs and
MtoA's `package.zip` from the archive. Bifrost, MayaUSD, Substance, PyMEL,
the FlexNet license server and the Autodesk Licensing Service are left out: batch rendering needs
no Maya license, and Arnold's network licensing uses the FlexNet client
directly. Each build runs license-free checks: an `ldd` scan, `mayapy`
loading MtoA, and a CLM checkout against `127.0.0.1` to prove the Arnold
product key is found.

Push the images to a private ECR repository. They contain licensed software.

## Running a job

1. Generate the project. The scenes store absolute texture paths, so do this
   on the machine you submit from:

   ```bash
   job_bundles/maya2023_mayabatch_arnold/scripts/make_project.sh job_bundles/maya2023_mayabatch_arnold
   job_bundles/maya2023_mayabatch_arnold/scripts/make_project.sh job_bundles/maya2023_d10run_mayabatch
   ```

2. Check the template and run one frame locally. Without a license server,
   `-p AbortOnLicenseFail=0` lets Arnold finish with a watermark so the
   path mapping is still checked:

   ```bash
   cd job_bundles/maya2023_mayabatch_arnold
   openjd check template.yaml
   openjd run template.yaml -p MayaImage=maya2023-mtoa:2023 -p AbortOnLicenseFail=0 \
       -p SceneFile=$PWD/project/scenes/teapot.ma -p ProjectDir=$PWD/project \
       -p OutputDir=$PWD/output -p ScriptsDir=$PWD/scripts
   ```

3. Submit to the default farm and queue (`deadline config set
   defaults.farm_id ...` and `defaults.queue_id ...`), with your ECR image URI:

   ```bash
   deadline bundle submit job_bundles/maya2023_mayabatch_arnold --yes \
       -p MayaImage=<account>.dkr.ecr.<region>.amazonaws.com/legacy-dcc/maya2023:2023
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
  folder (for example `OutputDir` beside the project).
- **The `[render]` and `[path-mapping]` lines are missing from the task log.**
  Maya 2023 runs Python 3 and exits a batch session without flushing a piped
  stdout. `mayabatch_render.py` switches stdout to line buffering.
- **`execfile` is not defined.** Maya 2023's `-command` Python is Python 3;
  the template runs the script with `exec(open(...).read())`.
- **`rendering with watermarks because of failed authorization` with
  `[clm.v1] license server was not set (51)`.** `ADSKFLEX_LICENSE_FILE` did
  not reach the container. The farm templates abort instead of writing a
  watermarked image (`abortOnLicenseFail`).
- **`[clm.v1] product key not found (44)`.** The image copies MtoA's
  `bin/ProductInformation.pit` into Maya's `lib/`; without it CLM has no
  Arnold key.
- **`mayapy` can't load mtoa: `libQt5Sql.so.5: cannot open shared object
  file`.** MtoA 5.1's `libai_renderview.so` needs Maya's Qt and has no RPATH.
  `maya` is a launcher script that puts Maya's `lib/` on `LD_LIBRARY_PATH`;
  `mayapy` is a binary that doesn't, so the image's `mayapy` wrapper sets it.
- **yum fails on the CentOS 7 base.** Its mirrors are gone; the Dockerfile
  uses vault.centos.org and the EPEL archive, disables the SCLo, CUDA and
  testing repos, and installs only packages the base lacks.

## Not covered

- GPU rendering, and Maya versions other than 2023.
- MayaCmd, `d10run convert` and the Deadline 10 submitter inside Maya 2023:
  see `job_bundles/maya2023_d10run_mayabatch/README.md`.
