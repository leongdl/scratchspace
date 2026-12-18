# Houdini 19.0 on AWS Deadline Cloud, in containers

Two ways to render a Houdini 19.0 scene on a service-managed fleet (SMF) with
rootless Docker. The tree follows the
[deadline-cloud-samples](https://github.com/aws-deadline/deadline-cloud-samples)
layout so each folder can move there as it is.

| Path | What it is |
|---|---|
| `containers/houdini/houdini19-centos7/` | Houdini 19.0.455 (Python 3.7 build) on `centos:7.9.2009`. `Dockerfile.d10run` adds d10run and the Deadline 10 Houdini plugin on top |
| `job_bundles/houdini19_render/` | hython rendering a ROP (Mantra or Karma), licensed. Includes the path-mapping module and the scene generator |
| `job_bundles/houdini19_d10run_houdini/` | A Deadline 10 Houdini job (job info and plugin info files) run unchanged by d10run |

Both were run on an SMF Linux fleet (2-4 vCPU, 4-8 GiB) with usage-based
licensing. Each rendered two 640x480 frames of a generated scene (a sphere
with a checker texture read from an absolute path, a floor, a camera and two
lights) with Mantra, with the texture found through path mapping.

The usage-based license server serves Houdini 22.0 keys, and SideFX keys
license older versions, so Houdini 19.0 gets a commercial license. This is
what `hserver -l` lists while the renders run:

```
[license] category licenseCategoryType.Commercial apprentice False
Used Licenses:
    + Houdini Engine 22.0      (hython)
    + Karma Renderer 22.0      (Karma)
```

## The d10run bridge

d10run runs Deadline 10 plugins on Deadline Cloud: one static binary with an
embedded CPython, no .NET, no Deadline Repository and no database. Its source
comes from the BealineD10Runtime package and is not included here.

`Dockerfile.d10run` copies the binary to `/opt/d10run/bin/d10run`, links
`deadlinecommand` to it, copies the stock Deadline 10.4.3.4 Houdini plugin
(without its tests) to `/opt/deadline10/plugins/Houdini` and runs
`d10run --fix-plugins` on it (it doubles 5 invalid string escapes in
`Houdini.py` and `hrender_dl.py`). The plugin's default Houdini 19.0 hython,
`/opt/hfs19.0/bin/hython`, is where the image installs it, so no plugin
configuration is needed.

This folder carries neither d10run nor the Deadline 10 plugins. Supply both
at build time.

## Path mapping

`job_bundles/houdini19_render/scripts/apply_path_mapping.py` reads the OpenJD
rules in `{{Session.PathMappingRulesFile}}` (`{}` when there are none) and
applies them twice:

- `houdini_pathmap(rules)` turns them into the JSON dictionary Houdini reads
  from `HOUDINI_PATHMAP` at startup (`{"/home/artist/project/":
  "/sessions/.../assetroot-.../"}`). Houdini and Mantra then map every file
  they open. The task sets it on `docker exec` (command line
  `apply_path_mapping.py pathmap RULES`).
- `apply_to_scene(rules)` rewrites every file parameter of the loaded scene
  (`hou.fileReferences()`) and prints each one mapped, with whether the file
  exists. `scripts/hython_render.py` calls it after loading the scene and
  fails the task on a missing input.
- `map_path(path, rules)` maps one path you handle yourself.
- `check_hip(rules, scene.hip)` (command line `apply_path_mapping.py check
  RULES SCENE.hip`) lists the absolute file paths saved in a .hip with their
  mapped paths and whether they exist, without Houdini or a license. The task
  runs it before hython and fails on a missing input.

A rule whose source is `/` (or a bare drive) is refused with a reason: it
would rewrite every absolute path, Houdini's own install included.

In the d10run sample the Houdini plugin maps paths itself. d10run hands it the
session rules with `--pathmap`; the plugin sets `HOUDINI_PATHMAP`, and its
`hrender_dl.py` rewrites the scene's file parameters through
`deadlinecommand --CheckPathMappingInFile`, as on a Deadline 10 Worker.

## Output folder

Generate the project and render to one folder, for example
`H19_WORK=~/houdini19-work`, with the project in `$H19_WORK/project` and the
output in `$H19_WORK/output` (`make_project.sh "$H19_WORK" "$H19_WORK/output"`,
then `-p OutputDir=$H19_WORK/output`). Job attachments then map that folder,
not `/`.

## Building the images

You supply the installer. It, the d10run binary and the Deadline 10 plugins
are not in this repository.

```bash
# Houdini 19.0.455. DIR holds houdini-19.0.455-linux_x86_64_gcc9.3.tar.gz.
docker build --build-context installers=DIR \
    -t houdini19:19.0.455 containers/houdini/houdini19-centos7

# Houdini 19.0.455 + d10run + the Deadline 10 Houdini plugin.
docker build -f containers/houdini/houdini19-centos7/Dockerfile.d10run \
    --build-context d10run=DIR_WITH_d10run \
    --build-context d10plugins=DEADLINE10_REPOSITORY/plugins \
    -t houdini19-d10run:19.0.455 containers/houdini/houdini19-centos7
```

The install runs `houdini.install --auto-install --accept-EULA 2021-10-13`
(the EULA date this installer ships) with only Houdini selected: no license
server, menus, engines, SideFX Labs or HQueue. It installs to
`/opt/hfs19.0.455` with the `/opt/hfs19.0` link and drops the 1 GB offline
help.

Why `centos:7.9.2009` and not `aswf/ci-base:2021`: SideFX built Houdini 19.0
for Linux with GCC 9.3 on CentOS 7 (glibc 2.17) and ships its own Qt,
Python 3.7, USD and VFX libraries in `$HFS/dsolib`. It needs only X11,
OpenGL and a few system libraries, which the Dockerfile installs from
vault.centos.org. ci-base would add about 9 GB of compilers to a 3.8 GB image
the fleet pulls per worker. Each build checks with `ldd` that every library
Houdini's binaries and DSOs link is found (RenderMan and GPU libraries
excepted), and that Houdini's Python starts. hython itself needs a license to
start, so the build can't run it.

Push the images to a private ECR repository. They contain licensed software.

## Running a job

1. Generate the project. The scene stores absolute paths, so do this on the
   machine you submit from. It runs hython in the image and needs a Houdini
   license: set `SESI_LMHOST` to your license server, for example
   `SESI_LMHOST=licenseserver:1715`.

   ```bash
   job_bundles/houdini19_render/scripts/make_project.sh "$PWD/work"
   ```

2. Check the template and run one frame locally. Without a license server
   hython exits with `No licenses could be found to run this application`,
   so `-p SkipRender=1` runs only the license-free path mapping check:

   ```bash
   cd job_bundles/houdini19_render
   openjd check template.yaml
   openjd run template.yaml -p HoudiniImage=houdini19:19.0.455 -p SkipRender=1 -p Frames=1 \
       -p SceneFile=$PWD/../../work/project/scene.hip -p ProjectDir=$PWD/../../work/project \
       -p OutputDir=$PWD/../../work/output -p ScriptsDir=$PWD/scripts
   ```

3. Submit, with your ECR image URI:

   ```bash
   deadline bundle submit job_bundles/houdini19_render --yes \
       -p SceneFile=$PWD/work/project/scene.hip -p ProjectDir=$PWD/work/project \
       -p OutputDir=$PWD/work/output \
       -p HoudiniImage=<account>.dkr.ecr.<region>.amazonaws.com/legacy-dcc/houdini19:19.0.455
   ```

The queue needs:
- A queue environment that sets `DOCKER_HOST`, such as one that starts a
  rootless Docker daemon for the job user.
- Job attachments.
- A queue role that can read and write the job attachments bucket, and has
  `ecr:GetAuthorizationToken` plus `ecr:BatchGetImage`,
  `ecr:GetDownloadUrlForLayer` and `ecr:BatchCheckLayerAvailability` on the
  image repositories.

The tasks forward `SESI_LMHOST` from the worker into the container and run
`scripts/houdini_license.sh`, which points `hserver` at it
(`hserver -S "http://host:1715;http://host:1716;http://host:1717;"`) and
prints `hserver -l`. On an SMF fleet the worker sets `SESI_LMHOST` to the
three usage-based license endpoints.

## Troubleshooting

- **`No licenses could be found to run this application` with
  `localhost:1715: No server found running`.** `SESI_LMHOST` did not reach the
  container, and hserver fell back to a local server. hython exits with
  code 3.
- **hserver lists 22.0 licenses for a 19.0 Houdini.** Expected: the
  usage-based server hands out current keys, which license older versions.
- **Karma reports `Unable to load texture '../../../...'`.** Karma reads the
  texture through USD, which stores it relative to the temporary layer. The
  raw sample maps the parameter before the ROP writes USD, so the relative
  path points at the mapped file; a missing input fails the task first.
- **The job fails with "maps the file system root".** Job attachments map the
  closest folder holding every path the job names; keep the scene, the
  project and the output directory under one folder.

## Not covered

- Houdini versions other than 19.0.455, GPU rendering (Karma XPU does not
  exist in 19.0), OpenCL, Redshift, Arnold and other third-party renderers.
- Simulations, HQueue, PDG/TOPs, wedges and tile rendering; for the d10run
  sample see `job_bundles/houdini19_d10run_houdini/README.md`.
