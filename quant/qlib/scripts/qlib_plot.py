#!/usr/bin/env python
"""Turn a qlib parameter sweep into a set of images and a movie.

Reads every ``metrics-*.json`` (and matching ``report-*.csv``) that the sweep's
tasks wrote, and produces:

    <prefix>-ir-heatmap.png    information ratio over the two swept axes, the
                               headline "which configuration wins" picture
    <prefix>-metrics-grid.png  IC, Rank IC, annualized return and max drawdown as
                               four heatmaps on the same axes
    <prefix>-return-curves.png cumulative excess return net of cost, one line per
                               sweep point, from the daily backtest series
    <prefix>-risk-return.png   annualized return against max drawdown, marker size
                               by IR -- the tradeoff view a PM reads first
    <prefix>-surface.mp4       the movie (see below)

The movie depends on how many dimensions were swept:

    third axis has 2+ values  ->  one heatmap frame per value of it, so the movie
                                  shows the surface deforming as that parameter
                                  moves. Colour scale is held constant across
                                  frames, otherwise the animation shows the
                                  colormap rescaling rather than the data moving.
    third axis is constant    ->  a rotating 3D surface of the metric over the two
                                  swept axes, which is still a genuine view of a
                                  2D sweep rather than a slideshow.

Drawn with matplotlib's Agg backend (no OpenGL, no X server) and stitched with
ffmpeg, both of which are in the image.

Usage:
    qlib-plot RESULTS_DIR OUTPUT_DIR PREFIX [--x-param topk] [--y-param max_depth]
              [--frame-param n_drop] [--metric KEY] [--title TEXT] [--fps 12]
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import matplotlib

# Select Agg before pyplot is imported, or matplotlib tries to pick an interactive
# backend and fails with no display.
matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from mpl_toolkits.mplot3d import Axes3D  # noqa: F401,E402  (registers 3d projection)

# The exact keys qlib's recorder emits, confirmed by running a point rather than
# guessed. SigAnaRecord writes the IC family; PortAnaRecord writes the 1day.*
# family, both with and without transaction cost.
IR_WITH_COST = "1day.excess_return_with_cost.information_ratio"
IR_NO_COST = "1day.excess_return_without_cost.information_ratio"
RET_WITH_COST = "1day.excess_return_with_cost.annualized_return"
MDD_WITH_COST = "1day.excess_return_with_cost.max_drawdown"

PRETTY = {
    IR_WITH_COST: "information ratio (with cost)",
    IR_NO_COST: "information ratio (no cost)",
    RET_WITH_COST: "annualized excess return (with cost)",
    MDD_WITH_COST: "max drawdown (with cost)",
    "IC": "IC",
    "Rank IC": "Rank IC",
    "ICIR": "ICIR",
    "Rank ICIR": "Rank ICIR",
}


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("results_dir", type=Path)
    p.add_argument("output_dir", type=Path)
    p.add_argument("prefix")
    p.add_argument("--x-param", default="topk")
    p.add_argument("--y-param", default="max_depth")
    p.add_argument("--frame-param", default="n_drop")
    p.add_argument("--metric", default=IR_WITH_COST)
    p.add_argument("--title", default="qlib LightGBM Alpha158 sweep")
    p.add_argument("--fps", type=int, default=12)
    p.add_argument("--rotation-frames", type=int, default=72)
    p.add_argument("--hold-seconds", type=float, default=1.25,
                   help="how long each frame-param value is held on screen; a sweep "
                        "with 3 values would otherwise make a quarter-second movie")
    p.add_argument("--static-frame", default=None,
                   help="which frame-param value the STATIC heatmaps show; default is "
                        "the lowest. A heatmap cell can only show one number, so when "
                        "the frame axis varies the value has to be chosen explicitly "
                        "rather than left to whichever file was read last")
    return p.parse_args()


def slice_note(args) -> str:
    """Static heatmaps show one cell per (x, y), so when the frame axis varies the
    slice being shown has to be named on the figure."""
    if args.static_frame is None:
        return ""
    return f"   [{args.frame_param} = {args.static_frame}]"


def load(results_dir: Path) -> list[dict]:
    files = sorted(results_dir.glob("metrics-*.json"))
    if not files:
        raise SystemExit(f"no metrics-*.json under {results_dir}; run the sweep step first")
    records = []
    for path in files:
        try:
            record = json.loads(path.read_text())
        except json.JSONDecodeError as exc:
            raise SystemExit(f"{path} is not valid JSON ({exc})")
        record["_report"] = path.parent / f"report-{record.get('tag', '')}.csv"
        records.append(record)
    return records


def axis_values(records: list[dict], param: str) -> list:
    values = {r["params"].get(param) for r in records}
    if None in values:
        raise SystemExit(f"parameter {param!r} is missing from at least one metrics file")
    return sorted(values)


def grid_for(records, x_param, y_param, metric, frame_value=None, frame_param=None):
    """Pivot a metric onto the (y, x) grid, optionally filtered to one frame value."""
    xs = axis_values(records, x_param)
    ys = axis_values(records, y_param)
    grid = np.full((len(ys), len(xs)), np.nan)
    for record in records:
        if frame_param is not None and frame_value is not None:
            if record["params"].get(frame_param) != frame_value:
                continue
        value = record["metrics"].get(metric)
        if value is None:
            continue
        iy = ys.index(record["params"][y_param])
        ix = xs.index(record["params"][x_param])
        grid[iy, ix] = float(value)
    return xs, ys, grid


def annotate_heatmap(ax, xs, ys, grid, fmt="{:.2f}"):
    """Write the value into each cell. A sweep grid is small enough that the
    numbers matter as much as the colour, and a reader should not have to
    eyeball a colorbar to compare two cells."""
    finite = grid[np.isfinite(grid)]
    if finite.size == 0:
        return
    midpoint = 0.5 * (np.nanmin(grid) + np.nanmax(grid))
    for iy in range(len(ys)):
        for ix in range(len(xs)):
            value = grid[iy, ix]
            if not np.isfinite(value):
                continue
            ax.text(ix, iy, fmt.format(value), ha="center", va="center",
                    fontsize=9,
                    color="white" if value < midpoint else "black")


def heatmap(ax, xs, ys, grid, x_param, y_param, title, cmap="viridis",
            fmt="{:.2f}", vmin=None, vmax=None):
    image = ax.imshow(grid, origin="lower", aspect="auto", cmap=cmap,
                      vmin=vmin, vmax=vmax)
    ax.set_xticks(range(len(xs)), [str(v) for v in xs])
    ax.set_yticks(range(len(ys)), [str(v) for v in ys])
    ax.set_xlabel(x_param)
    ax.set_ylabel(y_param)
    ax.set_title(title, fontsize=10)
    annotate_heatmap(ax, xs, ys, grid, fmt)
    return image


def plot_ir_heatmap(records, args, out: Path) -> Path:
    xs, ys, grid = grid_for(records, args.x_param, args.y_param, args.metric,
                            frame_value=args.static_frame, frame_param=args.frame_param)
    fig, ax = plt.subplots(figsize=(7.2, 5.4), dpi=140)
    image = heatmap(ax, xs, ys, grid, args.x_param, args.y_param,
                    PRETTY.get(args.metric, args.metric))
    fig.colorbar(image, ax=ax, label=PRETTY.get(args.metric, args.metric))

    # Mark the winner. A heatmap without the argmax called out makes the reader
    # do the search the plot exists to do for them.
    if np.isfinite(grid).any():
        iy, ix = np.unravel_index(np.nanargmax(grid), grid.shape)
        ax.plot(ix, iy, marker="s", markersize=26, markerfacecolor="none",
                markeredgecolor="red", markeredgewidth=2.0)
        ax.set_title(f"{PRETTY.get(args.metric, args.metric)}\n"
                     f"best: {args.y_param}={ys[iy]}, {args.x_param}={xs[ix]} "
                     f"-> {grid[iy, ix]:.3f}", fontsize=10)

    fig.suptitle(f"{args.title}{slice_note(args)}", fontsize=12)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    path = out / f"{args.prefix}-ir-heatmap.png"
    fig.savefig(path)
    plt.close(fig)
    return path


def plot_metrics_grid(records, args, out: Path) -> Path:
    panels = [
        ("IC", "IC", "cividis", "{:.3f}"),
        ("Rank IC", "Rank IC", "cividis", "{:.3f}"),
        (RET_WITH_COST, "annualized excess return, with cost", "viridis", "{:.1%}"),
        (MDD_WITH_COST, "max drawdown, with cost", "magma_r", "{:.1%}"),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(11.6, 8.4), dpi=140)
    for ax, (metric, label, cmap, fmt) in zip(axes.flat, panels):
        xs, ys, grid = grid_for(records, args.x_param, args.y_param, metric,
                                frame_value=args.static_frame,
                                frame_param=args.frame_param)
        image = heatmap(ax, xs, ys, grid, args.x_param, args.y_param, label,
                        cmap=cmap, fmt=fmt)
        fig.colorbar(image, ax=ax)
    fig.suptitle(f"{args.title}{slice_note(args)}\nsignal quality (top) and realised performance (bottom)",
                 fontsize=12)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    path = out / f"{args.prefix}-metrics-grid.png"
    fig.savefig(path)
    plt.close(fig)
    return path


def plot_return_curves(records, args, out: Path) -> Path | None:
    import csv

    series = []
    for record in records:
        report = record["_report"]
        if not report.exists():
            continue
        dates, values = [], []
        with report.open(newline="") as handle:
            for row in csv.DictReader(handle):
                if "cum_excess_return_with_cost" not in row:
                    break
                try:
                    values.append(float(row["cum_excess_return_with_cost"]))
                except (TypeError, ValueError):
                    continue
                dates.append(row.get("date", ""))
        if values:
            series.append((record, np.array(values)))

    if not series:
        print("[plot] no report-*.csv with a cumulative series; skipping return curves")
        return None

    fig, ax = plt.subplots(figsize=(10.0, 5.6), dpi=140)
    # Colour by the metric being optimised, so the best configuration is visually
    # findable in a bundle of lines rather than needing the legend.
    metric_values = [r["metrics"].get(args.metric) for r, _ in series]
    finite = [v for v in metric_values if v is not None]
    lo, hi = (min(finite), max(finite)) if finite else (0.0, 1.0)
    span = (hi - lo) or 1.0

    for (record, values), metric_value in zip(series, metric_values):
        fraction = 0.0 if metric_value is None else (metric_value - lo) / span
        params = record["params"]
        ax.plot(values, linewidth=1.4, alpha=0.9,
                color=plt.cm.viridis(0.15 + 0.8 * fraction),
                label=f"{args.y_param}={params.get(args.y_param)}, "
                      f"{args.x_param}={params.get(args.x_param)}, "
                      f"{args.frame_param}={params.get(args.frame_param)}"
                      + (f"  (IR {metric_value:.2f})" if metric_value is not None else ""))

    ax.axhline(0.0, color="0.7", linewidth=0.9)
    ax.set_xlabel("trading day of the backtest window")
    ax.set_ylabel("cumulative excess return, net of cost")
    ax.set_title(f"{args.title}\ncumulative excess return per sweep point "
                 f"(colour = {PRETTY.get(args.metric, args.metric)})", fontsize=11)
    ax.grid(alpha=0.3)
    if len(series) <= 12:
        ax.legend(fontsize="x-small", ncol=2)
    elif finite:
        # Too many lines for a readable legend, so the colour needs a scale
        # instead -- otherwise the reader can see the ordering but cannot read a
        # value off it.
        mappable = matplotlib.cm.ScalarMappable(
            norm=matplotlib.colors.Normalize(vmin=lo, vmax=hi), cmap="viridis")
        fig.colorbar(mappable, ax=ax, label=PRETTY.get(args.metric, args.metric))
    fig.tight_layout()
    path = out / f"{args.prefix}-return-curves.png"
    fig.savefig(path)
    plt.close(fig)
    return path


def plot_risk_return(records, args, out: Path) -> Path:
    fig, ax = plt.subplots(figsize=(8.0, 6.0), dpi=140)
    for record in records:
        ret = record["metrics"].get(RET_WITH_COST)
        mdd = record["metrics"].get(MDD_WITH_COST)
        ir = record["metrics"].get(args.metric)
        if ret is None or mdd is None:
            continue
        size = 40.0 if ir is None else max(30.0, 300.0 * max(ir, 0.0))
        ax.scatter(abs(float(mdd)), float(ret), s=size, alpha=0.75,
                   edgecolor="0.25", linewidth=0.7,
                   color=plt.cm.plasma(0.2 + 0.6 * (record["params"][args.y_param]
                                                    / max(axis_values(records, args.y_param)))))
        params = record["params"]
        ax.annotate(f"{params.get(args.y_param)}/{params.get(args.x_param)}"
                    f"/{params.get(args.frame_param)}",
                    xy=(abs(float(mdd)), float(ret)), xytext=(4, 4),
                    textcoords="offset points", fontsize=7.5, color="0.3")

    ax.set_xlabel("max drawdown, with cost (absolute)")
    ax.set_ylabel("annualized excess return, with cost")
    ax.set_title(f"{args.title}\nrisk against return, every sweep point\n"
                 f"label {args.y_param}/{args.x_param}/{args.frame_param}, "
                 f"marker size = IR", fontsize=10)
    ax.grid(alpha=0.3)

    # Three or four colours is a legend, not a colorbar.
    y_values = axis_values(records, args.y_param)
    handles = [
        plt.Line2D([], [], marker="o", linestyle="", markersize=8,
                   markerfacecolor=plt.cm.plasma(0.2 + 0.6 * (v / max(y_values))),
                   markeredgecolor="0.25", label=f"{args.y_param}={v}")
        for v in y_values
    ]
    ax.legend(handles=handles, fontsize="small", loc="lower left")
    fig.tight_layout()
    path = out / f"{args.prefix}-risk-return.png"
    fig.savefig(path)
    plt.close(fig)
    return path


def stitch(frame_dir: Path, out_path: Path, fps: int) -> Path | None:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        print("[plot] ffmpeg not found; leaving frames in place and skipping the movie")
        return None
    # yuv420p for players that reject other pixel formats, and an explicit even
    # scale because libx264 rejects odd dimensions.
    command = [
        ffmpeg, "-y", "-loglevel", "error",
        "-framerate", str(fps),
        "-i", str(frame_dir / "frame-%04d.png"),
        "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        str(out_path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        print(f"[plot] ffmpeg failed ({result.returncode}): {result.stderr.strip()[:400]}",
              file=sys.stderr)
        return None
    return out_path


def movie_over_frame_param(records, args, out: Path, frame_values) -> Path | None:
    """One heatmap frame per value of the third swept axis."""
    # A shared colour scale across frames: otherwise each frame renormalises and
    # the animation shows the colormap moving rather than the data.
    all_values = []
    for value in frame_values:
        _, _, grid = grid_for(records, args.x_param, args.y_param, args.metric,
                              frame_value=value, frame_param=args.frame_param)
        all_values.append(grid)
    stack = np.array(all_values)
    vmin = float(np.nanmin(stack)) if np.isfinite(stack).any() else 0.0
    vmax = float(np.nanmax(stack)) if np.isfinite(stack).any() else 1.0

    # Hold each value on screen, and ping-pong back through the middle so the movie
    # loops smoothly instead of cutting from the last frame to the first. Without
    # the hold, a 2-value sweep renders a 0.17 s movie that nobody can watch.
    sequence = list(frame_values) + list(reversed(frame_values[1:-1]))
    repeat = max(1, round(args.fps * args.hold_seconds))

    with tempfile.TemporaryDirectory() as tmp:
        frame_dir = Path(tmp)
        written = 0
        for value in sequence:
            xs, ys, grid = grid_for(records, args.x_param, args.y_param, args.metric,
                                    frame_value=value, frame_param=args.frame_param)
            fig, ax = plt.subplots(figsize=(7.2, 5.4), dpi=140)
            image = heatmap(ax, xs, ys, grid, args.x_param, args.y_param,
                            f"{PRETTY.get(args.metric, args.metric)}   "
                            f"{args.frame_param} = {value}",
                            vmin=vmin, vmax=vmax)
            fig.colorbar(image, ax=ax)
            fig.suptitle(args.title, fontsize=12)
            fig.tight_layout(rect=(0, 0, 1, 0.95))
            first = frame_dir / f"frame-{written:04d}.png"
            fig.savefig(first)
            plt.close(fig)
            written += 1
            # Copy rather than re-render: identical frames, a fraction of the cost.
            for _ in range(repeat - 1):
                shutil.copy(first, frame_dir / f"frame-{written:04d}.png")
                written += 1
        print(f"[plot] {len(sequence)} distinct frame(s) held {args.hold_seconds:g}s each "
              f"-> {written} frames at {args.fps} fps")
        return stitch(frame_dir, out / f"{args.prefix}-surface.mp4", args.fps)


def movie_rotating_surface(records, args, out: Path) -> Path | None:
    """A rotating 3D surface, for when only two axes were swept."""
    xs, ys, grid = grid_for(records, args.x_param, args.y_param, args.metric)
    if grid.shape[0] < 2 or grid.shape[1] < 2:
        print(f"[plot] grid is {grid.shape[0]}x{grid.shape[1]}; a surface needs at "
              f"least 2x2, skipping the movie")
        return None

    mesh_x, mesh_y = np.meshgrid(np.arange(len(xs)), np.arange(len(ys)))
    # A surface cannot be drawn through NaN, so fill gaps with the mean. Any gap
    # means a task failed, which the caller should have caught; this only keeps the
    # movie from crashing on top of that.
    filled = np.where(np.isfinite(grid), grid, np.nanmean(grid))

    with tempfile.TemporaryDirectory() as tmp:
        frame_dir = Path(tmp)
        for index in range(args.rotation_frames):
            azimuth = -60.0 + 360.0 * index / args.rotation_frames
            fig = plt.figure(figsize=(8.0, 6.0), dpi=140)
            ax = fig.add_subplot(111, projection="3d")
            ax.plot_surface(mesh_x, mesh_y, filled, cmap="viridis",
                            edgecolor="0.3", linewidth=0.4, antialiased=True)
            ax.set_xticks(range(len(xs)))
            ax.set_xticklabels([str(v) for v in xs], fontsize=8)
            ax.set_yticks(range(len(ys)))
            ax.set_yticklabels([str(v) for v in ys], fontsize=8)
            ax.set_xlabel(args.x_param)
            ax.set_ylabel(args.y_param)
            ax.set_zlabel(PRETTY.get(args.metric, args.metric), fontsize=8)
            ax.view_init(elev=26.0, azim=azimuth)
            ax.set_title(f"{args.title}\n{PRETTY.get(args.metric, args.metric)} surface",
                         fontsize=11)
            fig.tight_layout()
            fig.savefig(frame_dir / f"frame-{index:04d}.png")
            plt.close(fig)
        return stitch(frame_dir, out / f"{args.prefix}-surface.mp4", args.fps)


def main() -> int:
    args = parse_args()
    records = load(args.results_dir)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    xs = axis_values(records, args.x_param)
    ys = axis_values(records, args.y_param)
    frame_values = axis_values(records, args.frame_param)
    print(f"[plot] {len(records)} sweep point(s): "
          f"{args.y_param}={ys} x {args.x_param}={xs}, {args.frame_param}={frame_values}")

    # A heatmap cell holds one number. With a varying frame axis, pick the slice
    # explicitly and label it, rather than letting file read order decide.
    if len(frame_values) >= 2:
        if args.static_frame is None:
            args.static_frame = frame_values[0]
        else:
            match = [v for v in frame_values if str(v) == str(args.static_frame)]
            if not match:
                raise SystemExit(f"--static-frame {args.static_frame} is not one of "
                                 f"{args.frame_param}={frame_values}")
            args.static_frame = match[0]
        print(f"[plot] static heatmaps show {args.frame_param}={args.static_frame}; "
              f"the movie covers all {len(frame_values)} values")
    else:
        args.static_frame = None

    expected = len(xs) * len(ys) * len(frame_values)
    if len(records) != expected:
        print(f"[plot] WARNING: {len(records)} points for a {expected}-cell grid; "
              f"some cells will be blank")

    written = [plot_ir_heatmap(records, args, args.output_dir),
               plot_metrics_grid(records, args, args.output_dir)]
    curves = plot_return_curves(records, args, args.output_dir)
    if curves:
        written.append(curves)
    written.append(plot_risk_return(records, args, args.output_dir))

    if len(frame_values) >= 2:
        print(f"[plot] movie: one frame per {args.frame_param} value "
              f"({len(frame_values)} frames)")
        movie = movie_over_frame_param(records, args, args.output_dir, frame_values)
    else:
        print(f"[plot] movie: rotating surface ({args.rotation_frames} frames), "
              f"because {args.frame_param} has a single value")
        movie = movie_rotating_surface(records, args, args.output_dir)
    if movie:
        written.append(movie)

    # The table goes to the log so the numbers live with the run, not only in a PNG.
    print()
    print(f"{args.y_param:>10} {args.x_param:>6} {args.frame_param:>7} "
          f"{'IC':>8} {'RankIC':>8} {'IR':>8} {'return':>9} {'maxDD':>9}")
    for record in sorted(records, key=lambda r: (r["params"][args.y_param],
                                                 r["params"][args.x_param])):
        params, metrics = record["params"], record["metrics"]

        def fmt(key, spec):
            value = metrics.get(key)
            return format(value, spec) if isinstance(value, (int, float)) else "-"

        print(f"{params[args.y_param]:>10} {params[args.x_param]:>6} "
              f"{params.get(args.frame_param, '-'):>7} "
              f"{fmt('IC', '8.4f')} {fmt('Rank IC', '8.4f')} "
              f"{fmt(IR_WITH_COST, '8.3f')} {fmt(RET_WITH_COST, '9.2%')} "
              f"{fmt(MDD_WITH_COST, '9.2%')}")
    print()
    for path in written:
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
