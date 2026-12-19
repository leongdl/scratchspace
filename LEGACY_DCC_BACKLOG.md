# Legacy DCC backlog: versions Deadline Cloud doesn't ship

Each item is a pair of samples, built like [maya2020](maya2020/):

1. **Raw image and job.** A container with the DCC and an OpenJD job that runs
   its command-line renderer, with a Python path-mapping example.
2. **Deadline 10 job.** The same image plus a Deadline 10 plugin runtime and
   the stock Deadline 10 plugin, running an unchanged Deadline 10 job. The
   runtime and the plugins are not in this repository; you supply them at
   build time.

Each item is verified on a service-managed fleet with rootless Docker and
usage-based licensing.

"Supported" is the Linux list of the `deadline-cloud` conda channel
([Default conda queue environment](https://docs.aws.amazon.com/deadline-cloud/latest/userguide/create-queue-environment.html)),
checked 2026-12-18: Maya 2024-2027, Nuke 15-17, Houdini 19.5-22.0, Cinema 4D
2025-2027.

## Items

| # | Item | Linux installer you supply | Base image | Deadline 10 plugin | Status |
|---|---|---|---|---|---|
| 0 | maya2020 | `Autodesk_Maya_2020*_Linux_64bit.tgz` | `aswf/ci-base:2020` (CentOS 7) | MayaBatch | done: Arnold via export + kick 7.5 (licensed); Deadline 10 job with Maya Software |
| 1 | maya2022 | `Autodesk_Maya_2022*_Linux_64bit.tgz` | `aswf/ci-base:2022` | MayaBatch | done: licensed Arnold 7.0 inside `maya -batch` (`87616ARNOL_2022_0F`); Deadline 10 MayaBatch job with Arnold, licensed |
| 2 | maya2023 | `Autodesk_Maya_2023*_Linux_64bit.tgz` | `aswf/ci-base:2023` | MayaBatch | done: licensed Arnold 7.1 inside `maya -batch` (`87752ARNOL_2023_0F`); Deadline 10 MayaBatch job with Arnold, licensed |
| 3 | maya2019 | `Autodesk_Maya_2019*_Linux_64bit.tgz` | `aswf/ci-base:2019` or CentOS 7 | MayaBatch | done: MtoA 3.1 asks for `86985ARNOL_2018_0F`, not served, so export + kick 7.5 (licensed); Deadline 10 MayaBatch job with Maya Software |
| 4 | nuke13 | `Nuke13.2v*-linux-x86_64.tgz` | `aswf/ci-base:2021` | Nuke | done: `nuke_r` render license served (`nuke 2023.0201 render only`); Deadline 10 Nuke job, licensed |
| 5 | nuke12 | `Nuke12.2v*-linux-x86_64.tgz` | `aswf/ci-base:2020` | Nuke | done: `nuke_r` render license served (`nuke 2021.0903 render only`); Deadline 10 Nuke job, licensed |
| 6 | houdini19 | `houdini-19.0.*-linux_x86_64_gcc9.3.tar.gz` | `aswf/ci-base:2021` | Houdini | done: Commercial license via `SESI_LMHOST` (22.0 keys serve 19.0); Mantra and Karma; Deadline 10 Houdini job, licensed |
| 7 | houdini18 | `houdini-18.5.*-linux_x86_64_gcc6.3.tar.gz` | `aswf/ci-base:2020` | Houdini | done: Commercial license via `SESI_LMHOST` (22.0 keys serve 18.5, Python 2.7 build); Mantra and Karma; Deadline 10 Houdini job, licensed |
| 8 | cinema4d2024 | `Cinema4D_2024_*_Linux.sh` | Rocky Linux 9 | Cinema4DBatch | done: `g_licenseServerRLM` serves `cinema4d-release~commandline` 2024.501; Deadline 10 Cinema4D job with a c4dpy mapping step; Cinema4DBatch hangs (documented) |
| 9 | cinema4d2023 | `Cinema4D_2023_*_Linux.sh` | Rocky Linux 9 | Cinema4DBatch | done: `cinema4d-release~commandline` 2023.103 via `RLM_LICENSE`, with a retry wrapper (most checkouts fail); Deadline 10 Cinema4D job with a c4dpy mapping step; Cinema4DBatch fails with ENOMEM on fork (documented) |
| 10 | cinema4dR25 | `Cinema4D_R25_*_Linux.sh` | Rocky Linux 8 | Cinema4DBatch | blocked: the SMF license endpoint offers no R25 license (0 of 58 starts, `No available licenses to choose.`); built and pushed to ECR, samples not published until an R25 license source is available |

## Licensing

Usage-based licensing serves current feature versions. Maya 2020's MtoA 4.0
asked for `87287ARNOL_2020_0F`, which it doesn't serve, so its Arnold renders
are watermarked and the sample exports `.ass` for kick 7.5 instead. Each item
records what its license checkout answered, and falls back to the same split,
or to the DCC's license-free renderer, when the old version gets no license.
