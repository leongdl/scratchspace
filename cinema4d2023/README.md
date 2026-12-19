# Cinema 4D 2023 on AWS Deadline Cloud, in containers

Two ways to render a Cinema 4D 2023 scene on a service-managed fleet (SMF)
with rootless Docker. The tree follows the
[deadline-cloud-samples](https://github.com/aws-deadline/deadline-cloud-samples)
layout so each folder can move there as it is.

| Path | What it is |
|---|---|
| `containers/cinema4d/cinema4d2023-rocky8/` | Cinema 4D 2023.1.3 (Commandline and c4dpy) on `rockylinux:8`. `Dockerfile.d10run` adds d10run and the Deadline 10 Cinema4D and Cinema4DBatch plugins on top |
| `job_bundles/cinema4d2023_render/` | Commandline rendering the scene, licensed, with a c4dpy path-mapping step. Includes the path-mapping module, the license retry wrapper and the scene generator |
| `job_bundles/cinema4d2023_d10run_cinema4d/` | A Deadline 10 Cinema 4D job for the non-batch Cinema4D plugin (job info and plugin info files) run unchanged by d10run, with a c4dpy step that maps the paths inside the scene |
| `job_bundles/cinema4d2023_d10run_cinema4dbatch/` | The same job for the Cinema4DBatch plugin. Known issue: fails before the render on a 4 GiB worker; see its README |

Both samples were run on an SMF Linux fleet (2-4 vCPU, 4-8 GiB) with
usage-based licensing. Each rendered two 640x480 frames of a generated scene
(a sphere with a checker texture read from an absolute path, a floor, a
camera and two lights) with the Standard renderer, the texture found through
path mapping, no watermark.

## Licensing

The SMF worker sets `g_licenseServerRLM` to the usage-based license endpoint
(`<endpoint>:7057`), and the tasks forward it into the container. Cinema 4D
2023 does get a license from it: c4dpy reported
`"currentproduct": "net.maxon.license.app.cinema4d-release~commandline"` and
`[license] version 2023103`, and the renders have no watermark. Two things
differ from 2024:

- **2023 needs `RLM_LICENSE` as well.** With `g_licenseServerRLM` alone,
  every start on the farm stopped at
  ```
  Enter RLM Settings (ENTER to keep input):
  No available licenses to choose.
  RLM method:
  ```
  (RLM's `RLM_DIAGNOSTICS` shows why: 2024 passes the server to `rlm_init`,
  2023 does not). `scripts/c4d_licensed.sh` sets `RLM_LICENSE=7057@<endpoint>`
  from `g_licenseServerRLM`, and `RLM_CONNECT_TIMEOUT=30`.
- **Even then, most starts fail the same way**, some with
  `Error running authentication: IsFloating query failed. No license found.
  [rlmlicensing_impl.cpp(1750)]` first. In diagnostic jobs about one start
  in four to seven got a license, with no pattern by endpoint IP, connect
  timeout. `c4d_licensed.sh` runs each c4dpy, Commandline
  or d10run command under a pseudo-terminal (so Cinema 4D prints its prompt
  at once instead of buffering it), kills an attempt that reaches the prompt
  and starts it again, up to 40 times (`C4D_LICENSE_TRIES`). A failed
  attempt takes about 11 s. Some starts instead hang
  with no prompt before the license check finishes; an attempt that prints
  nothing for 120 s (`C4D_LICENSE_STALL`) before it is past the check is
  restarted too. The verified jobs needed between 1 and 38 attempts per
  command.

Without `g_licenseServerRLM`, Cinema 4D asks for a license method
(`Error running authentication: No License Model defined`) and the wrapper
fails at once.

On that fleet each frame rendered in about 1.3 s, through the raw sample
and through the Deadline 10 Cinema4D plugin.

## The d10run bridge

d10run runs Deadline 10 plugins on Deadline Cloud: one static binary with an
embedded CPython, no .NET, no Deadline Repository and no database. It
comes from the BealineD10Runtime package and is not included here.

`Dockerfile.d10run` copies the binary to `/opt/d10run/bin/d10run`, links
`deadlinecommand` to it, copies the stock Deadline 10.4.3.4 Cinema4D and
Cinema4DBatch plugins (without their tests) to `/opt/deadline10/plugins/` and
runs `d10run --fix-plugins` on them (it doubles 8 invalid string escapes in
`Cinema4D.py` and 1 in `Cinema4DBatch.py`). The plugins'
`C4D_2023_RenderExecutable` default names only Windows and macOS paths, so the
image writes `Cinema4D.dlinit` and `Cinema4DBatch.dlinit` (the files Deadline
10's Configure Plugins writes) with
`C4D_2023_RenderExecutable=/opt/maxon/cinema4dr2023.103/bin/Commandline`.
`SetLinuxEnvironment` stays on.

The Cinema4D plugin runs `Commandline -render` once per task. The
Cinema4DBatch plugin keeps Commandline running and drives it through
`DeadlineConnect.pyp`, which it loads by adding its own folder to
`g_additionalModulePath`. The tasks run d10run itself under
`c4d_licensed.sh`, so a license failure restarts the whole d10run run.

This folder carries neither d10run nor the Deadline 10 plugins. Supply both
at build time.

## Path mapping

`job_bundles/cinema4d2023_render/scripts/apply_path_mapping.py` reads the
OpenJD rules in `{{Session.PathMappingRulesFile}}` (`{}` when there are none).
Commandline has no option that rewrites a scene's paths, so the task maps
the scene in c4dpy before it renders:

- `check_c4d(rules, scene.c4d)` (command line `apply_path_mapping.py check
  RULES SCENE.c4d`, any Python 3) lists the absolute texture paths saved in
  the .c4d with their mapped paths and whether they exist, without Cinema 4D
  or a license. Cinema 4D 2023 saves them as big-endian UTF-16; the scan also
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
copy to the plugin. The Cinema4DBatch plugin would map them itself:
`DeadlineConnect.pyp` collects every file parameter of the loaded scene and
maps them with `deadlinecommand -CheckPathMappingInFile`, which d10run
answers. On a 4 GiB worker that call is where it fails (known issue).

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
# Cinema 4D 2023.1.3. DIR holds Cinema4D_2023_2023.1.3_Linux.sh.
docker build --build-context installers=DIR \
    -t cinema4d2023:2023.1.3 containers/cinema4d/cinema4d2023-rocky8

# Cinema 4D 2023.1.3 + d10run + the Deadline 10 Cinema4D and Cinema4DBatch plugins.
docker build -f containers/cinema4d/cinema4d2023-rocky8/Dockerfile.d10run \
    --build-context d10run=DIR_WITH_d10run \
    --build-context d10plugins=DEADLINE10_REPOSITORY/plugins \
    -t cinema4d2023-d10run:2023.1.3 containers/cinema4d/cinema4d2023-rocky8
```

The installer is a Makeself archive (bzip2). The build extracts it with
`--noexec` to `/opt/maxon/cinema4dr2023.103`, the folder Maxon's
post-install script uses (that script only copies the tree), links
`bin/c4dpy` to `Commandline` (on Linux c4dpy is Commandline started under
that name), and leaves out the C++ SDK and Redshift (see Not covered). The
build then starts Commandline once, without a license, so Cinema 4D writes its
description caches and the index of Maxon's online asset database (92 MB
from `assets.maxon.net`) into `HOME=/var/tmp/c4d-home`, so containers don't
download it at start-up. The build needs network access for this step.

Why `rockylinux:8`: Cinema 4D 2023's bundled Python 3.9 links `libffi.so.6`
(ctypes) and `libcrypt.so.1`, which Rocky 8 ships and Rocky 9 does not, and
Rocky 8 has `webkit2gtk3` (`libwebkit2gtk-4.0.so.37`), which Commandline links
even without a GUI. That Python was built on CentOS 7: its `_ssl` and
`_hashlib` modules need `libssl.so.10` and `libcrypto.so.10`, which Rocky 8's
`compat-openssl10` provides; its readline and tkinter modules (CentOS 7's
readline 6 and Tcl/Tk 8.5) stay unresolved and are not used. Cinema 4D brings
its own libstdc++ (GLIBCXX 3.4.27); the newest glibc symbol any of its
binaries needs is 2.17. Each build checks with `ldd` that every other library
Commandline and its modules link is found. The image is 2.3 GB.

Push the images to a private ECR repository. They contain licensed software.

## Running a job

1. Generate the project. The scene stores absolute paths, so do this on the
   machine you submit from. It runs c4dpy in the image and needs a
   Cinema 4D license: set `g_licenseServerRLM` to your RLM server, for
   example `g_licenseServerRLM=licenseserver:7057`.

   ```bash
   job_bundles/cinema4d2023_render/scripts/make_project.sh "$PWD/work"
   ```

2. Check the template and run one frame locally. Without a license server
   c4dpy and Commandline stop at an interactive license prompt, so
   `-p SkipRender=1` runs only the license-free path mapping check:

   ```bash
   cd job_bundles/cinema4d2023_render
   openjd check template.yaml
   openjd run template.yaml -p Cinema4DImage=cinema4d2023:2023.1.3 -p SkipRender=1 -p Frames=0 \
       -p SceneFile=$PWD/../../work/project/scene.c4d -p ProjectDir=$PWD/../../work/project \
       -p OutputDir=$PWD/../../work/output -p ScriptsDir=$PWD/scripts
   ```

   To test the mapping, copy the project somewhere else, point SceneFile and
   ProjectDir at the copy and add `--path-mapping-rules file://rules.json`
   with a rule from the original project folder to the copy. Leave the flag
   out for a run without rules (the CLI does not take a literal `{}`).

   `rules.json` uses the OpenJD format:

   ```json
   {"version": "pathmapping-1.0", "path_mapping_rules": [
     {"source_path_format": "POSIX", "source_path": "/old/project",
      "destination_path": "/new/project"}]}
   ```

3. Submit, with your ECR image URI:

   ```bash
   deadline bundle submit job_bundles/cinema4d2023_render --yes \
       -p SceneFile=$PWD/work/project/scene.c4d -p ProjectDir=$PWD/work/project \
       -p OutputDir=$PWD/work/raw/output \
       -p Cinema4DImage=<account>.dkr.ecr.<region>.amazonaws.com/legacy-dcc/cinema4d2023:2023.1.3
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
`c4d_licensed.sh` derives `RLM_LICENSE` from it. On an SMF fleet the worker
sets it to the usage-based license endpoint.

## Troubleshooting

- **`[license] attempt N of 40: no license from 7057@<server>`** (or `no
  output for 120 s during start-up`). Expected a
  few times per command (see Licensing). `[license] FAILED: no license after
  40 attempts` means the server never granted one; check the server, or raise
  `C4D_LICENSE_TRIES` in the container. One verifier run needed 38 of the
  40; when all are used the task exits 75 and Deadline Cloud's task retry
  starts it again. To stop a stuck attempt the wrapper kills every
  `Commandline` and `c4dpy` in the container, which is safe only because
  each task has its own container.
- **`[license] FAILED: no license server`.** `g_licenseServerRLM` did not
  reach the container. Without it Cinema 4D asks for a license method on
  standard input.
- **`Asset Error: <folder> (checker)` and `Rendering failed: Asset missing`.**
  The texture is not where the scene says. Commandline names the folder, not
  the file. The raw sample maps the path first and fails before rendering
  when the mapped file is missing.
- **`CRITICAL: CONSTSTRING not freed: MeshObject JSON Asset`.** Printed when
  c4dpy 2023.1.3 quits after the mapping script. Harmless. (c4dpy 2024.5 does
  not quit after loading a document; the module ends a c4dpy still running
  15 s after the script, which 2023.1.3 never needed.)
- **Every line printed twice.** The pseudo-terminal `c4d_licensed.sh` uses
  shows both of Cinema 4D's console outputs. Harmless.
- **`Warning! Unknown arguments`.** Commandline prints it for the arguments
  it hands to Python (c4dpy's script arguments, `-DeadlineConnect`). Harmless.
- **The job fails with "maps the file system root".** Keep the scene, the
  project and the output directory under one folder.

## Not covered

- **Redshift.** Left out of the image (873 MB): on the same 2 vCPU / 8 GiB
  fleet the 2024 build's Redshift failed at renderer creation
  (`std::bad_alloc`) and took c4dpy down with it, even for a Standard
  renderer scene. Not retried with 2023. A GPU image would keep it and
  forward `redshift_LICENSE`.
- Physical, Hardware OpenGL, third-party renderers, takes, multipass, Team
  Render, GPU.
- Cinema 4D versions other than 2023.1.3.
- The Cinema4DBatch d10run job; see
  `job_bundles/cinema4d2023_d10run_cinema4dbatch/README.md`.
