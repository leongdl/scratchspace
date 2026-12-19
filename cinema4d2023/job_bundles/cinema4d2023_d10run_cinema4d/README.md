# Cinema 4D 2023 Deadline 10 Cinema4D with d10run

Runs a stock Deadline 10 Cinema 4D job for the non-batch plugin
(`d10/job_info.job` with `Plugin=Cinema4D`, and `d10/plugin_info.job` with the
keys the Deadline 10 Cinema 4D submitter writes) unchanged on AWS Deadline
Cloud. d10run, the Deadline 10 plugin runtime from the BealineD10Runtime
package, runs the Deadline 10 Cinema4D plugin inside the
`cinema4d2023-d10run` image. See [../../README.md](../../README.md) for
building the image and running the job.

Generate the project with the raw sample's generator (it needs a Cinema 4D
license). The plugin info's `FilePath` and `FilePrefix` give the image path,
`OUTPUT_DIR/cinema4d2023_standard_`, which the plugin passes as `-oimage`:

```bash
../cinema4d2023_render/scripts/make_project.sh "$PWD/work"
```

## What runs

Per task the plugin starts

```
Commandline -nogui -noopengl -redshift-license-maxon-disable -arnoldAbortOnLicenseFail true
    -render "<scene>" -frame F F -take "Main" -oimage "<OutputDir>/cinema4d2023_standard_"
```

mapping `SceneFile` and `FilePath` through the session's rules, which d10run
gets with `--pathmap`. It does not map the paths saved inside the scene, and
has no option for it (unlike Cinema4DBatch, whose `DeadlineConnect.pyp` maps
them inside Cinema 4D). Commandline 2023 rendering the scene with its texture
where the submitting machine saved it ends with

```
Asset Error: /home/.../project/textures (checker)
Rendering failed: Asset missing
```

So with path mapping rules the task first runs the raw sample's
`apply_path_mapping.py` in c4dpy (`MapSceneAssets=1`, the default). It saves
a copy of the scene in the session folder with its asset paths mapped
(`[path-mapping] Bitmap 'Bitmap': /home/.../checker.png -> /sessions/.../checker.png
(found)`), and the task names that copy as the plugin info's `SceneFile`. The
job info and plugin info keys stay as the submitter writes them; only the
placeholders change. `-p MapSceneAssets=0` skips the step, for scenes whose
assets need no mapping (or are found by Cinema 4D's own search: the scene's
folder and its `tex` folder).

Both c4dpy and d10run run under `scripts/c4d_licensed.sh`, which sets
`RLM_LICENSE` from `g_licenseServerRLM` (Cinema 4D 2023 needs both) and
restarts an attempt that stops at Cinema 4D's license prompt; see Licensing
in [../../README.md](../../README.md). A restart reruns the whole d10run run
for that frame.

The plugin's `C4D_2023_RenderExecutable` default names only Windows and macOS
paths, so the image's `Cinema4D.dlinit` names
`/opt/maxon/cinema4dr2023.103/bin/Commandline`. `d10run --fix-plugins`
doubled 8 invalid string escapes in `Cinema4D.py`. The plugin itself passes no
license argument.

## What a studio could do with Cinema 4D 2023 and d10run

| Option | What it gives a studio | Status |
|---|---|---|
| 1. Cinema4D jobs | Existing job info and plugin info files run as they are | Done: this sample, rendered on the farm with a usage-based license; in-scene paths mapped by the c4dpy step |
| 2. Cinema4DBatch jobs | The batch plugin, the submitter's default | Fails before the render on a 4 GiB worker: see `../cinema4d2023_d10run_cinema4dbatch/README.md` |
| 3. `d10run convert` / `submit` | Turns a Deadline 10 job into a job bundle and submits it | Not run |
| 4. The Deadline 10 submitter inside Cinema 4D 2023 | Artists keep their submit dialog (untick "Use Batch Plugin" for this plugin) | Not tried |

## What doesn't work, or wasn't tried, with Cinema 4D 2023

- **In-scene paths without the c4dpy step.** The plugin maps the scene and
  output paths only; with a moved project and `MapSceneAssets=0` the texture
  is not found.
- **The c4dpy step costs a c4dpy start and its license checkout per task**,
  each retried until the license server grants one.
- **Paths that share no folder.** Keep the scene, the project and the output
  directory under one folder, or job attachments map `/` and the module
  refuses the rule.
- Multipass, takes other than Main, `LocalRendering`, Arnold and Octane
  exports, Redshift, GPU, `MapSceneAssets=0` on the farm: not run.
