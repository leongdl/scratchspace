# Nuke 12.2 on AWS Deadline Cloud, in containers

Two ways to render a Nuke 12.2 script on a service-managed fleet (SMF) with
rootless Docker. The tree follows the
[deadline-cloud-samples](https://github.com/aws-deadline/deadline-cloud-samples)
layout so each folder can move there as it is.

| Path | What it is |
|---|---|
| `containers/nuke/nuke12-centos7/` | Nuke 12.2v9 on `centos:7.9.2009`. `Dockerfile.d10run` adds d10run and the Deadline 10 Nuke plugin on top |
| `job_bundles/nuke12_render/` | `Nuke12.2 -t` running a Python 2.7 render script, licensed. Includes the path-mapping example and the project generator |
| `job_bundles/nuke12_d10run_nuke/` | A Deadline 10 Nuke job (job info and plugin info files) run unchanged by d10run |

Both were run on an SMF Linux fleet (2-4 vCPU, 4-8 GiB) with usage-based
licensing. Each rendered two 640x480 frames of a generated comp (a checker
texture read from an absolute path, reformatted, rotated and graded) with the
texture found through path mapping.

Nuke 12.2 asks RLM for a render license (feature `nuke_r`), and the SMF
usage-based license server serves it. Nuke prints nothing on a successful
checkout except the expiry of the license it got:

```
License(s) Requested:   nuke 2021.0903 render only     (what Nuke 12.2v9 asks for: RLM feature nuke_r)
Licence expires on: 2027/3/19                          (what the farm answered)
```

Nuke 12 runs its Python scripts with its own Python 2.7.16. Every script in
`job_bundles/` that Nuke runs (`nuke_render.py`, `nuke_startup/init.py`,
`apply_path_mapping.py`) works on Python 2.7 and Python 3.

## The d10run bridge

d10run runs Deadline 10 plugins on Deadline Cloud: one static binary with an
embedded CPython, no .NET, no Deadline Repository and no database. Its source
comes from the BealineD10Runtime package and is not included here.

`Dockerfile.d10run` copies the binary to `/opt/d10run/bin/d10run`, links
`deadlinecommand` to it, copies the stock Deadline 10.4.3.4 Nuke plugin
(without its tests) to `/opt/deadline10/plugins/Nuke` and runs
`d10run --fix-plugins` on it (it changes no file in this plugin). The
plugin's default Nuke 12.2 executable is `/usr/local/Nuke12.2v3/Nuke12.2`
(`RenderExecutable12_2` in `Nuke.param`). The image installs 12.2v9, so it
links `/usr/local/Nuke12.2v3` to `/usr/local/Nuke12.2v9` instead of changing
the plugin configuration; the task log shows
`INFO: Executable: "/usr/local/Nuke12.2v3/Nuke12.2"`.

This folder carries neither d10run nor the Deadline 10 plugins. Supply both
at build time.

## Path mapping

`job_bundles/nuke12_render/scripts/apply_path_mapping.py` reads the OpenJD
rules in `{{Session.PathMappingRulesFile}}` (`{}` when there are none):

- `install_filename_filter(rules)` registers a Nuke filename filter
  (`nuke.addFilenameFilter`), which Nuke calls on every path it reads or
  writes. `scripts/nuke_startup/init.py` calls it when Nuke starts; the task
  puts that folder on `NUKE_PATH`.
- `map_path(path, rules)` maps one path you handle yourself.
- `check_nk(rules, script.nk)` (command line `apply_path_mapping.py check
  RULES SCRIPT.nk`) lists the script's file knobs with their mapped paths and
  whether they exist, without Nuke or a license. The task runs it with Nuke's
  own `python` (2.7) before Nuke starts and fails on a missing input.

A rule whose source is `/` (or a bare drive) is refused with a reason: it
would rewrite every absolute path, Nuke's own install included. Python 2's
`json` returns `unicode`; the module converts rule paths to `str` so the
filter hands Nuke 12 byte strings.

In the d10run sample the Nuke plugin maps paths itself. d10run hands it the
session rules with `--pathmap`, and the plugin rewrites them in a temporary
copy of the script (`CheckPathMappingInFileAndReplace`), as a Deadline 10
Worker does.

## Output folder

Generate the project and render to one folder, for example
`N12_WORK=~/nuke12-work`, with the project in `$N12_WORK/project` and the
output in `$N12_WORK/output` (`make_project.sh "$N12_WORK" "$N12_WORK/output"`,
then `-p OutputDir=$N12_WORK/output`). Job attachments then map that folder,
not `/`.

## Building the images

You supply the installer. It, the d10run binary and the Deadline 10 plugins
are not in this repository.

```bash
# Nuke 12.2v9. DIR holds Nuke12.2v9-linux-x86_64.tgz (or the .run in it).
docker build --build-context installers=DIR \
    -t nuke12:12.2v9 containers/nuke/nuke12-centos7

# Nuke 12.2v9 + d10run + the Deadline 10 Nuke plugin.
docker build -f containers/nuke/nuke12-centos7/Dockerfile.d10run \
    --build-context d10run=DIR_WITH_d10run \
    --build-context d10plugins=DEADLINE10_REPOSITORY/plugins \
    -t nuke12-d10run:12.2v9 containers/nuke/nuke12-centos7
```

Why `centos:7.9.2009` and not `aswf/ci-base:2020`: Foundry qualifies Nuke 12.2
on CentOS 7.4-7.6 (its VFX Platform 2019 libraries need 7.4 or later), and
Nuke ships its own Qt 5.12, Python 2.7 and VFX libraries beside the binary.
It needs only X11, OpenGL and audio system libraries, which the Dockerfile
installs from vault.centos.org. 7.9 is not on Foundry's list but runs it:
the build checks pass and both farm jobs rendered. ci-base would add several
GB of compilers to a 3.4 GB image the fleet pulls per worker. Each build
checks with `ldd` that every library Nuke and its plugins link is found (GPU
driver, OpenCL and RenderMan libraries excepted; the ARRIRAW SDK is checked
from `plugins/arri/CPUonly`) and that `Nuke12.2 --version` runs.

The image sets `PYTHONDONTWRITEBYTECODE=1`: Nuke's Python 2.7 would otherwise
write root-owned `.pyc` files into the bind-mounted job bundle.

Push the images to a private ECR repository. They contain licensed software.

## Running a job

1. Generate the project. The script stores absolute paths, so do this on the
   machine you submit from. It needs only `python3`:

   ```bash
   job_bundles/nuke12_render/scripts/make_project.sh job_bundles/nuke12_render
   job_bundles/nuke12_render/scripts/make_project.sh job_bundles/nuke12_d10run_nuke
   ```

2. Check the template and run one frame locally. Without a license server
   Nuke exits with code 100 (`nuke_r : No license for product (-1)`), so
   `-p SkipRender=1` runs only the license-free path mapping check:

   ```bash
   cd job_bundles/nuke12_render
   openjd check template.yaml
   openjd run template.yaml -p NukeImage=nuke12:12.2v9 -p SkipRender=1 -p Frames=1 \
       -p NukeScript=$PWD/project/comp.nk -p ProjectDir=$PWD/project \
       -p OutputDir=$PWD/output -p ScriptsDir=$PWD/scripts
   ```

   For a local test with no rules, leave `--path-mapping-rules` out:
   `openjd run --path-mapping-rules '{}'` is rejected by the CLI. To test the
   mapping, pass a rule that moves the project, for example
   `--path-mapping-rules '{"version":"pathmapping-1.0","path_mapping_rules":[{"source_path_format":"POSIX","source_path":"/old/root","destination_path":"/new/root"}]}'`.

3. Submit, with your ECR image URI:

   ```bash
   deadline bundle submit job_bundles/nuke12_render --yes \
       -p NukeImage=<account>.dkr.ecr.<region>.amazonaws.com/legacy-dcc/nuke12:12.2v9
   ```

   Keep OutputDir under the same folder as the project (see Output folder).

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

- **`nuke_r : No license for product (-1)`, exit 100.** `foundry_LICENSE` did
  not reach the container. With `nuke_r : Communications error with license
  server (-17)` / `Connection refused at server (-111)`, it did but the server
  didn't answer. The task fails.
- **The job fails with "maps the file system root".** Job attachments map the
  closest folder holding every path the job names; keep the script, the
  project and the output directory under one folder.
- **The d10run job writes nowhere, or outside OutputDir.** The Nuke plugin
  writes where the script's Write node points, after path mapping. Submit
  with the OutputDir the Write node names (`make_project.sh DIR OUTPUT_DIR`).
- **Nuke 13's `nuke.licenseInfo()` failed headless as root** (Qt WebEngine,
  `Running as root without --no-sandbox`). The Nuke 12 render script doesn't
  call it either; it reads `nuke.env` instead. Not tried on Nuke 12.

## Not covered

- NukeX, Nuke Studio, GPU rendering, and Nuke versions other than 12.2v9.
- Movie outputs (`BatchModeIsMovie`), `WriteNodesAsSeparateJobs`, and
  `d10run convert`: see `job_bundles/nuke12_d10run_nuke/README.md`.
