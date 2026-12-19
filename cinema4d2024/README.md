# Cinema 4D 2024 on AWS Deadline Cloud, in containers

Two ways to render a Cinema 4D 2024 scene on a service-managed fleet (SMF)
with rootless Docker. The tree follows the
[deadline-cloud-samples](https://github.com/aws-deadline/deadline-cloud-samples)
layout so each folder can move there as it is.

| Path | What it is |
|---|---|
| `containers/cinema4d/cinema4d2024-rocky8/` | Cinema 4D 2024.5.1 (Commandline and c4dpy) on `rockylinux:8`. `Dockerfile.d10run` adds d10run and the Deadline 10 Cinema4D and Cinema4DBatch plugins on top |
| `job_bundles/cinema4d2024_render/` | Commandline rendering the scene, licensed, with a c4dpy path-mapping step. Includes the path-mapping module and the scene generator |
| `job_bundles/cinema4d2024_d10run_cinema4d/` | A Deadline 10 Cinema 4D job for the non-batch Cinema4D plugin (job info and plugin info files) run unchanged by d10run, with a c4dpy step that maps the paths inside the scene |
| `job_bundles/cinema4d2024_d10run_cinema4dbatch/` | The same job for the Cinema4DBatch plugin. Known issue: hangs in the render; see its README |

Both samples were run on an SMF Linux fleet (2-4 vCPU, 4-8 GiB) with
usage-based licensing. Each rendered two 640x480 frames of a generated scene
(a sphere with a checker texture read from an absolute path, a floor, a
camera and two lights) with the Standard renderer, the texture found through
path mapping, no watermark.

Cinema 4D reads its RLM server from `g_licenseServerRLM`, which the SMF worker
sets to the usage-based license endpoint (`<endpoint>:7057`). The tasks
forward it into the container. With it, c4dpy and Commandline start without
any license prompt or error and render; without it, both stop at an
interactive prompt (`Error running authentication: No License Model defined`).

On that fleet, the c4dpy session reported
`"currentproduct": "net.maxon.license.app.cinema4d-release~commandline"`,
`"version": "2024.501"` (`c4d.ExportLicenses()`), and each frame rendered in
1.2 s, through the raw sample and through the Deadline 10 Cinema4D plugin.

## The d10run bridge

d10run runs Deadline 10 plugins on Deadline Cloud: one static binary with an
embedded CPython, no .NET, no Deadline Repository and no database. Its source
comes from the BealineD10Runtime package and is not included here.

`Dockerfile.d10run` copies the binary to `/opt/d10run/bin/d10run`, links
`deadlinecommand` to it, copies the stock Deadline 10.4.3.4 Cinema4D and
Cinema4DBatch plugins (without their tests) to `/opt/deadline10/plugins/` and
runs `d10run --fix-plugins` on them (it doubles 8 invalid string escapes in
`Cinema4D.py` and 1 in `Cinema4DBatch.py`). The plugins'
`C4D_2024_RenderExecutable` default names only Windows and macOS paths, so the
image writes `Cinema4D.dlinit` and `Cinema4DBatch.dlinit` (the files Deadline
10's Configure Plugins writes) with
`C4D_2024_RenderExecutable=/opt/maxon/cinema4dr2024.501/bin/Commandline`.
`SetLinuxEnvironment` stays on.

The Cinema4D plugin runs `Commandline -render` once per task; the d10run
sample uses it. The Cinema4DBatch plugin keeps Commandline running and drives
it through `DeadlineConnect.pyp`; its render hangs in Cinema 4D 2024.5.1 on
Linux (see `job_bundles/cinema4d2024_d10run_cinema4dbatch/README.md`).

This folder carries neither d10run nor the Deadline 10 plugins. Supply both
at build time.

## Path mapping

`job_bundles/cinema4d2024_render/scripts/apply_path_mapping.py` reads the
OpenJD rules in `{{Session.PathMappingRulesFile}}` (`{}` when there are none).
Commandline has no option that rewrites a scene's paths, so the task maps
the scene in c4dpy before it renders:

- `check_c4d(rules, scene.c4d)` (command line `apply_path_mapping.py check
  RULES SCENE.c4d`, any Python 3) lists the absolute texture paths saved in
  the .c4d with their mapped paths and whether they exist, without Cinema 4D
  or a license. Cinema 4D 2024 saves them as big-endian UTF-16; the scan also
  reads little-endian UTF-16 and 8-bit text. The task runs it first, with
  the image's `/usr/libexec/platform-python`, and fails on a missing input.
- `rewrite(rules, scene, out)` (command line `c4dpy apply_path_mapping.py
  rewrite RULES SCENE.c4d OUT.c4d`) loads the scene, rewrites every asset
  path `c4d.documents.GetAllAssetsNew` reports (bitmap shaders, caches,
  references), prints each one with whether the mapped file exists, and
  saves the mapped copy in the session folder. It writes `OUT.c4d.ok` only
  when every input was found; the task checks that file, because c4dpy's exit
  status is not the script's. Commandline then renders the mapped copy.
- `map_path(path, rules)` maps one path you handle yourself.

With no rules the task skips c4dpy and renders the scene as saved, which
saves a c4dpy start and its license checkout per task.

A rule whose source is `/` (or a bare drive) is refused with a reason: it
would rewrite every absolute path, Cinema 4D's own install included.

In the d10run sample the Cinema4D plugin maps the scene and output paths
through the rules d10run gets with `--pathmap`, but not the paths inside the
scene, so its task runs the same c4dpy `rewrite` first and hands the mapped
copy to the plugin. The Cinema4DBatch plugin maps them itself:
`DeadlineConnect.pyp` collects every file parameter of the loaded scene and
maps them with `deadlinecommand -CheckPathMappingInFile`, which d10run
answers.

## Output folder

The raw sample passes `-oimage OutputDir/OutputPrefix` to Commandline, which
writes `OutputPrefix0000.png` for frame 0 whatever path the scene saved.
Keep OutputDir under the same folder as the project (the samples use
`$WORK/<sample>/output` next to `$WORK/project`), so job attachments map that
folder rather than `/`.

## Building the images

You supply the installer. It, the d10run binary and the Deadline 10 plugins
are not in this repository.

```bash
# Cinema 4D 2024.5.1. DIR holds Cinema4D_2024_2024.5.1_Linux.sh.
docker build --build-context installers=DIR \
    -t cinema4d2024:2024.5.1 containers/cinema4d/cinema4d2024-rocky8

# Cinema 4D 2024.5.1 + d10run + the Deadline 10 Cinema4D and Cinema4DBatch plugins.
docker build -f containers/cinema4d/cinema4d2024-rocky8/Dockerfile.d10run \
    --build-context d10run=DIR_WITH_d10run \
    --build-context d10plugins=DEADLINE10_REPOSITORY/plugins \
    -t cinema4d2024-d10run:2024.5.1 containers/cinema4d/cinema4d2024-rocky8
```

The installer is a Makeself archive. The build extracts it with `--noexec`
to `/opt/maxon/cinema4dr2024.501`, the folder Maxon's post-install script
uses, does what that script does (drops `retargetbase.module.xso64`), links
`bin/c4dpy` to `Commandline` (on Linux c4dpy is Commandline started under
that name), and leaves out the C++ SDK and Redshift (see Not covered). The
build then starts Commandline once, without a license, so Cinema 4D writes its
description caches and the index of Maxon's online asset database (about
90 MB from `assets.maxon.net`) into `HOME=/var/tmp/c4d-home`. Without that
cache every container downloads the index at start-up, and the first render
of a task waited about two minutes for it. The build needs network access
for this step.

Why `rockylinux:8`: Maxon supports Rocky Linux / RHEL 8 and 9 for 2024.
Cinema 4D's bundled Python 3.11 links `libffi.so.6` (ctypes) and
`libcrypt.so.1`, which Rocky 8 ships and Rocky 9 does not, and Rocky 8 has
`webkit2gtk3`, which Commandline links even without a GUI. Cinema 4D brings
its own libstdc++ and needs glibc 2.17 or later. The one library Rocky 8
can't satisfy is Substance's Vulkan baker (glibc 2.29), which needs a Vulkan
GPU anyway. Each build checks with `ldd` that every other library
Commandline and its modules link is found. The image is 1.8 GB.

Push the images to a private ECR repository. They contain licensed software.

## Running a job

1. Generate the project. The scene stores absolute paths, so do this on the
   machine you submit from. It runs c4dpy in the image and needs a
   Cinema 4D license: set `g_licenseServerRLM` to your RLM server, for
   example `g_licenseServerRLM=licenseserver:7057`.

   ```bash
   job_bundles/cinema4d2024_render/scripts/make_project.sh "$PWD/work"
   ```

2. Check the template and run one frame locally. Without a license server
   c4dpy and Commandline stop at an interactive license prompt, so
   `-p SkipRender=1` runs only the license-free path mapping check:

   ```bash
   cd job_bundles/cinema4d2024_render
   openjd check template.yaml
   openjd run template.yaml -p Cinema4DImage=cinema4d2024:2024.5.1 -p SkipRender=1 -p Frames=0 \
       -p SceneFile=$PWD/../../work/project/scene.c4d -p ProjectDir=$PWD/../../work/project \
       -p OutputDir=$PWD/../../work/output -p ScriptsDir=$PWD/scripts
   ```

   To test the mapping, copy the project somewhere else, point SceneFile and
   ProjectDir at the copy and add `--path-mapping-rules file://rules.json`
   with a rule from the original project folder to the copy. Leave the flag
   out for a run without rules (the CLI does not take a literal `{}`).

3. Submit, with your ECR image URI:

   ```bash
   deadline bundle submit job_bundles/cinema4d2024_render --yes \
       -p SceneFile=$PWD/work/project/scene.c4d -p ProjectDir=$PWD/work/project \
       -p OutputDir=$PWD/work/raw/output \
       -p Cinema4DImage=<account>.dkr.ecr.<region>.amazonaws.com/legacy-dcc/cinema4d2024:2024.5.1
   ```

The queue needs:
- A queue environment that sets `DOCKER_HOST`, such as one that starts a
  rootless Docker daemon for the job user.
- Job attachments.
- A queue role that can read and write the job attachments bucket, and has
  `ecr:GetAuthorizationToken` plus `ecr:BatchGetImage`,
  `ecr:GetDownloadUrlForLayer` and `ecr:BatchCheckLayerAvailability` on the
  image repositories.

The tasks forward `g_licenseServerRLM` from the worker into the container;
Cinema 4D reads it from the environment. On an SMF fleet the worker sets it
to the usage-based license endpoint.

## Troubleshooting

- **The task hangs, and the log ends at `Please select:` after
  `Error running authentication: No License Model defined` or `RLM system
  details were invalid`.** `g_licenseServerRLM` did not reach the container,
  or points at no server. Cinema 4D asks for a license method on standard
  input; the tasks pass `/dev/null` and run c4dpy and Commandline under
  `timeout`.
- **`Asset Error: <folder> (checker)` and `Rendering failed: Asset missing`.**
  The texture is not where the scene says. Commandline names the folder, not
  the file. The raw sample maps the path first and fails before rendering
  when the mapped file is missing.
- **`[path-mapping] c4dpy did not quit within 15 s of the script; exiting`.**
  Expected. c4dpy 2024.5.1 does not quit after a script that loaded a
  document; the module ends the process once the mapped copy and its `.ok`
  file are written.
- **`Warning! Unknown arguments`.** Commandline prints it for the arguments
  it hands to Python (c4dpy's script arguments, `-DeadlineConnect`). Harmless.
- **The job fails with "maps the file system root".** Keep the scene, the
  project and the output directory under one folder.

## Not covered

- **Redshift.** Left out of the image: on a 2 vCPU / 8 GiB worker its
  renderer fails to start (`CRITICAL: Redshift: Exception during renderer
  creation std::bad_alloc`, then `free(): corrupted unsorted chunks` and a
  core dump) and takes c4dpy down with it, even for a Standard renderer
  scene. A GPU image would keep it and forward `redshift_LICENSE`.
- Physical, Hardware OpenGL, third-party renderers, takes, multipass, Team
  Render, Substance's Vulkan baker, GPU.
- Cinema 4D versions other than 2024.5.1.
- The Cinema4DBatch d10run job does not finish a render; see
  `job_bundles/cinema4d2024_d10run_cinema4dbatch/README.md`.
