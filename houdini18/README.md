# Houdini 18.5 on AWS Deadline Cloud, in containers

Two ways to render a Houdini 18.5 scene on a service-managed fleet (SMF) with
rootless Docker. The tree follows the
[deadline-cloud-samples](https://github.com/aws-deadline/deadline-cloud-samples)
layout so each folder can move there as it is.

| Path | What it is |
|---|---|
| `containers/houdini/houdini18-centos7/` | Houdini 18.5.408 (the Python 2.7 build) on `centos:7.9.2009`. `Dockerfile.d10run` adds d10run and the Deadline 10 Houdini plugin on top |
| `job_bundles/houdini18_render/` | hython rendering a ROP (Mantra, or Karma), licensed. Includes the path-mapping module and the scene generator |
| `job_bundles/houdini18_d10run_houdini/` | A Deadline 10 Houdini job (job info and plugin info files) run unchanged by d10run |

Both were run on an SMF Linux fleet (2-4 vCPU, 4-8 GiB) with usage-based
licensing. Each rendered two 640x480 frames of a generated scene (a sphere
with a checker texture read from an absolute path, a floor, a camera and two
lights) with Mantra, with the texture found through path mapping. The raw
sample also rendered them with Karma, which is a beta in 18.5.

The usage-based license server serves current Houdini keys, and SideFX keys
license older versions, so Houdini 18.5 gets a commercial license. This is
what hython and `hserver -l` report on the farm:

```
[license] category=licenseCategoryType.Commercial apprentice=False
[license] Used Licenses:
[license]     + Houdini Engine 22.0      (hython)
[license]     + Renderer 22.0            (Mantra)
[license]     + Karma Renderer 22.0      (Karma)
```

The license block hython saves in the scene names the key it was given:
`product_id Houdini-Engine`, `houdini_version 20000`.

## Python 2.7

The `houdini-18.5.408-linux_x86_64_gcc6.3.tar.gz` installer is the Python 2.7
build (it ships `python2.7.tar.gz`; `$HFS/python/bin/python2.7` is 2.7.15).
Every script Houdini runs works on that 2.7: `apply_path_mapping.py`,
`hython_render.py`, `make_scene.py`, and the Deadline 10 plugin's
`hrender_dl.py`; `apply_path_mapping.py` is also tested on Python 3. The
license-free steps run with Houdini's own
`/opt/hfs18.5/python/bin/python2.7`. `make_texture.py` runs on the submitting
machine and needs Python 3.

## The d10run bridge

d10run runs Deadline 10 plugins on Deadline Cloud: one static binary with an
embedded CPython, no .NET, no Deadline Repository and no database. It
comes from the BealineD10Runtime package and is not included here.

`Dockerfile.d10run` copies the binary to `/opt/d10run/bin/d10run`, links
`deadlinecommand` to it, copies the stock Deadline 10.4.3.4 Houdini plugin
(without its tests) to `/opt/deadline10/plugins/Houdini` and runs
`d10run --fix-plugins` on it (it doubles 4 invalid string escapes in
`Houdini.py` and 1 in `hrender_dl.py`; `hrender_dl.py` still compiles with
Houdini's Python 2.7). With `Version=18.5` the plugin runs
`/opt/hfs18.5/bin/hython` (`Houdini18_5_Hython_Executable` in
`Houdini.param`), which is the link the image installs, so no plugin
configuration is needed.

This folder carries neither d10run nor the Deadline 10 plugins. Supply both
at build time.

## Path mapping

`job_bundles/houdini18_render/scripts/apply_path_mapping.py` reads the OpenJD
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
  fails the task on a missing input. Karma needs this: it reads the texture
  from the USD stage the ROP writes, not through `HOUDINI_PATHMAP`.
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
`H18_WORK=~/houdini18-work`, with the project in `$H18_WORK/project` and the
output in `$H18_WORK/output` (`make_project.sh "$H18_WORK" "$H18_WORK/output"`,
then `-p OutputDir=$H18_WORK/output`). Job attachments then map that folder,
not `/`.

## Karma in 18.5

Houdini 18.5 has no Karma ROP in `/out` (it came in 19.0). `make_scene.py`
builds the LOP version: `/stage/import_obj` (Scene Import, with Objects set
to `*`, since 18.5 imports nothing by default) brings `/obj` into USD,
`/stage/karma_settings` (the Karma LOP) adds the render settings and camera
(`/cam1`), and `/out/karma1`, a USD Render ROP, renders that stage. The
render script sets the ROP's `outputimage`.

## Building the images

You supply the installer. It, the d10run binary and the Deadline 10 plugins
are not in this repository.

```bash
# Houdini 18.5.408. DIR holds houdini-18.5.408-linux_x86_64_gcc6.3.tar.gz.
docker build --build-context installers=DIR \
    -t houdini18:18.5.408 containers/houdini/houdini18-centos7

# Houdini 18.5.408 + d10run + the Deadline 10 Houdini plugin.
docker build -f containers/houdini/houdini18-centos7/Dockerfile.d10run \
    --build-context d10run=DIR_WITH_d10run \
    --build-context d10plugins=DEADLINE10_REPOSITORY/plugins \
    -t houdini18-d10run:18.5.408 containers/houdini/houdini18-centos7
```

The install runs `houdini.install --auto-install --accept-EULA 2020-05-05`
(`LICENSE_DATE` in this installer's `houdini.install`) with only Houdini
selected: no license server, menus, engines, SideFX Labs or HQueue. It
installs to `/opt/hfs18.5.408` with the `/opt/hfs18.5` link and drops the
offline help.

Why `centos:7.9.2009` and not the backlog's `aswf/ci-base:2020`: SideFX built
Houdini 18.5 for Linux with GCC 6.3 for CentOS 7 (glibc 2.17) and ships its
own Qt, Python 2.7, USD and VFX libraries in `$HFS/dsolib`. It needs only X11,
OpenGL and a few system libraries, which the Dockerfile installs from
vault.centos.org. ci-base would add a compiler toolchain Houdini never loads to a 3.2 GB image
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
   job_bundles/houdini18_render/scripts/make_project.sh "$PWD/work"
   ```

2. Check the template and run one frame locally. Without a license server
   hython exits with `No licenses could be found to run this application`,
   so `-p SkipRender=1` runs only the license-free path mapping check:

   ```bash
   cd job_bundles/houdini18_render
   openjd check template.yaml
   openjd run template.yaml -p HoudiniImage=houdini18:18.5.408 -p SkipRender=1 -p Frames=1 \
       -p SceneFile=$PWD/../../work/project/scene.hip -p ProjectDir=$PWD/../../work/project \
       -p OutputDir=$PWD/../../work/output -p ScriptsDir=$PWD/scripts
   ```

3. Submit, with your ECR image URI:

   ```bash
   deadline bundle submit job_bundles/houdini18_render --yes \
       -p SceneFile=$PWD/work/project/scene.hip -p ProjectDir=$PWD/work/project \
       -p OutputDir=$PWD/work/output \
       -p HoudiniImage=<account>.dkr.ecr.<region>.amazonaws.com/legacy-dcc/houdini18:18.5.408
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
`scripts/houdini_license.sh`. It starts the hserver daemon (18.5's
`hserver -S` fails with `No hserver found running at http://127.0.0.1:1714`
otherwise), points it at the server
(`hserver -S "http://host:1715;http://host:1716;http://host:1717;"`) and
prints `hserver -l`. On an SMF fleet the worker sets `SESI_LMHOST` to the
three usage-based license endpoints.

## Troubleshooting

- **`No licenses could be found to run this application` / `Please check for
  a valid license server host`.** `SESI_LMHOST` did not reach the container,
  or the server is unreachable. hython exits with code 3.
- **hserver lists 22.0 licenses for an 18.5 Houdini.** Expected: the
  usage-based server hands out current keys, which license older versions.
- **`Unknown command: license_id` (and `verification_id`, `lock`) when a scene
  loads.** hython 18.5 writes the license block of the key it was given into
  the saved .hip as an alias; loading it prints these lines. Harmless.
- **Karma reports `There must be a camera in the USD file`.** The Scene
  Import LOP imported nothing; in 18.5 its Objects parameter starts empty.
- **The job fails with "maps the file system root".** Job attachments map the
  closest folder holding every path the job names; keep the scene, the
  project and the output directory under one folder.

## Not covered

- Houdini versions other than 18.5.408, the Python 3.7 build of 18.5, GPU
  rendering, OpenCL, Redshift, Arnold and other third-party renderers.
- Simulations, HQueue, PDG/TOPs, wedges and tile rendering; for the d10run
  sample see `job_bundles/houdini18_d10run_houdini/README.md`.
