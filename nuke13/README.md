# Nuke 13.2 on AWS Deadline Cloud, in containers

Two ways to render a Nuke 13.2 script on a service-managed fleet (SMF) with
rootless Docker. The tree follows the
[deadline-cloud-samples](https://github.com/aws-deadline/deadline-cloud-samples)
layout so each folder can move there as it is.

| Path | What it is |
|---|---|
| `containers/nuke/nuke13-centos7/` | Nuke 13.2v6 on `centos:7.9.2009`. `Dockerfile.d10run` adds d10run and the Deadline 10 Nuke plugin on top |
| `job_bundles/nuke13_render/` | `Nuke13.2 -t` running a Python render script, licensed. Includes the path-mapping example and the project generator |
| `job_bundles/nuke13_d10run_nuke/` | A Deadline 10 Nuke job (job info and plugin info files) run unchanged by d10run |

Both were run on an SMF Linux fleet (2-4 vCPU, 4-8 GiB) with usage-based
licensing. Each rendered two 640x480 frames of a generated comp (a checker
texture read from an absolute path, reformatted, rotated and graded) with the
texture found through path mapping.

Nuke 13.2 asks RLM for a render license, and the SMF usage-based license
server serves it. Nuke prints nothing on a successful checkout except the
expiry of the license it got:

```
License(s) Requested:   nuke 2023.0201 render only     (what Nuke asks for: RLM feature nuke_r)
Licence expires on: 2027/3/18                          (what the farm answered)
```

## The d10run bridge

d10run runs Deadline 10 plugins on Deadline Cloud: one static binary with an
embedded CPython, no .NET, no Deadline Repository and no database. Its source
comes from the BealineD10Runtime package and is not included here.

`Dockerfile.d10run` copies the binary to `/opt/d10run/bin/d10run`, links
`deadlinecommand` to it, copies the stock Deadline 10.4.3.4 Nuke plugin
(without its tests) to `/opt/deadline10/plugins/Nuke` and runs
`d10run --fix-plugins` on it (it changes no file in this plugin). The
plugin's default Nuke 13.2 executable, `/usr/local/Nuke13.2v6/Nuke13.2`, is
where the image installs it, so no plugin configuration is needed.

This folder carries neither d10run nor the Deadline 10 plugins. Supply both
at build time.

## Path mapping

`job_bundles/nuke13_render/scripts/apply_path_mapping.py` reads the OpenJD
rules in `{{Session.PathMappingRulesFile}}` (`{}` when there are none):

- `install_filename_filter(rules)` registers a Nuke filename filter
  (`nuke.addFilenameFilter`), which Nuke calls on every path it reads or
  writes. `scripts/nuke_startup/init.py` calls it when Nuke starts; the task
  puts that folder on `NUKE_PATH`.
- `map_path(path, rules)` maps one path you handle yourself.
- `check_nk(rules, script.nk)` (command line `apply_path_mapping.py check
  RULES SCRIPT.nk`) lists the script's file knobs with their mapped paths and
  whether they exist, without Nuke or a license. The task runs it before
  Nuke and fails on a missing input.

A rule whose source is `/` (or a bare drive) is refused with a reason: it
would rewrite every absolute path, Nuke's own install included.

In the d10run sample the Nuke plugin maps paths itself. d10run hands it the
session rules with `--pathmap`, and the plugin rewrites them in a temporary
copy of the script (`CheckPathMappingInFileAndReplace`), as a Deadline 10
Worker does.

## Output folder

Generate the project and render to one folder, for example
`N13_WORK=~/nuke13-work`, with the project in `$N13_WORK/project` and the
output in `$N13_WORK/output` (`make_project.sh "$N13_WORK" "$N13_WORK/output"`,
then `-p OutputDir=$N13_WORK/output`). Job attachments then map that folder,
not `/`.

## Building the images

You supply the installer. It, the d10run binary and the Deadline 10 plugins
are not in this repository.

```bash
# Nuke 13.2v6. DIR holds Nuke13.2v6-linux-x86_64.tgz (or the .run in it).
docker build --build-context installers=DIR \
    -t nuke13:13.2v6 containers/nuke/nuke13-centos7

# Nuke 13.2v6 + d10run + the Deadline 10 Nuke plugin.
docker build -f containers/nuke/nuke13-centos7/Dockerfile.d10run \
    --build-context d10run=DIR_WITH_d10run \
    --build-context d10plugins=DEADLINE10_REPOSITORY/plugins \
    -t nuke13-d10run:13.2v6 containers/nuke/nuke13-centos7
```

Why `centos:7.9.2009` and not `aswf/ci-base:2021`: Foundry lists CentOS
7.4-7.9 and RHEL 8 for Nuke 13.2, and Nuke ships its own Qt, Python 3.7 and
VFX libraries beside the binary. It needs only X11, OpenGL and audio system
libraries, which the Dockerfile installs from vault.centos.org. ci-base would
add about 9 GB of compilers to a 7.8 GB image the fleet pulls per worker. The
install drops the 670 MB offline documentation. Each build checks with `ldd`
that every library Nuke and its plugins link is found (GPU driver, OpenCL and
RenderMan libraries excepted) and that `Nuke13.2 --version` runs.

Push the images to a private ECR repository. They contain licensed software.

## Running a job

1. Generate the project. The script stores absolute paths, so do this on the
   machine you submit from. It needs only `python3`:

   ```bash
   job_bundles/nuke13_render/scripts/make_project.sh job_bundles/nuke13_render
   job_bundles/nuke13_render/scripts/make_project.sh job_bundles/nuke13_d10run_nuke
   ```

2. Check the template and run one frame locally. Without a license server
   Nuke exits with `A license for nuke was not found` (code 100), so
   `-p SkipRender=1` runs only the license-free path mapping check:

   ```bash
   cd job_bundles/nuke13_render
   openjd check template.yaml
   openjd run template.yaml -p NukeImage=nuke13:13.2v6 -p SkipRender=1 -p Frames=1 \
       -p NukeScript=$PWD/project/comp.nk -p ProjectDir=$PWD/project \
       -p OutputDir=$PWD/output -p ScriptsDir=$PWD/scripts
   ```

3. Submit, with your ECR image URI:

   ```bash
   deadline bundle submit job_bundles/nuke13_render --yes \
       -p NukeImage=<account>.dkr.ecr.<region>.amazonaws.com/legacy-dcc/nuke13:13.2v6
   ```

The queue needs:
- A queue environment that sets `DOCKER_HOST`, such as one that starts a
  rootless Docker daemon for the job user.
- Job attachments.
- A queue role that can read and write the job attachments bucket, and has
  `ecr:GetAuthorizationToken` plus `ecr:BatchGetImage`,
  `ecr:GetDownloadUrlForLayer` and `ecr:BatchCheckLayerAvailability` on the
  image repositories.

The tasks forward `foundry_LICENSE` and `RLM_LICENSE` from the worker into the
container. On an SMF fleet the worker sets `foundry_LICENSE` for usage-based
licensing.

## Troubleshooting

- **`A license for nuke was not found` with `ENT_STATUS_RLM_LICENSE_NOPRODUCT`.**
  `foundry_LICENSE` did not reach the container. With
  `ENT_STATUS_RLM_LICENSE_COMM_ERROR`, it did but the server didn't answer.
  Nuke exits with code 100 and the task fails.
- **`RLM_DEBUG=nuke_r` says `server DOWN (stat: -1)` on the farm.** It does
  so even when Nuke then checks out a license; don't use it to judge the
  usage-based license server. `Licence expires on:` after the banner is the
  sign of a checkout.
- **`Running as root without --no-sandbox is not supported`, exit 1.** Some
  Nuke Python calls (`nuke.licenseInfo()`) open a Qt WebEngine view, which
  can't run headless as root. The render script doesn't call them.
- **The job fails with "maps the file system root".** Job attachments map the
  closest folder holding every path the job names; keep the script, the
  project and the output directory under one folder.
- **The d10run job writes nowhere, or outside OutputDir.** The Nuke plugin
  writes where the script's Write node points, after path mapping. Submit
  with the OutputDir the Write node names (`make_project.sh DIR OUTPUT_DIR`).

## Not covered

- NukeX, Nuke Studio, GPU rendering, CopyCat, and Nuke versions other than 13.2.
- Movie outputs (`BatchModeIsMovie`), `WriteNodesAsSeparateJobs`, and
  `d10run convert`: see `job_bundles/nuke13_d10run_nuke/README.md`.
