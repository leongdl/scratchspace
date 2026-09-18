#!/opt/aqfplot/bin/python3
"""Plot Black-Scholes price and greek surfaces from a bs_surface sweep.

Reads the CSV that the sweep's tasks produce -- one row per (moneyness, maturity,
volatility) grid point -- and draws the dimensions a quant actually looks at:

    price surface   value over moneyness x maturity, at one volatility slice
    delta surface   same axes; the hedge ratio
    gamma surface   same axes; where delta is most unstable, i.e. hedging cost
    vol dimension   delta against moneyness at the longest maturity, one line per
                    volatility in the sweep -- this is the swept third axis, and
                    it shows volatility flattening the delta transition

Drawn with matplotlib's Agg backend: a software rasteriser needing no OpenGL
context and no X server, which is what makes it usable in a container on a
headless worker.

Usage:
    aqf-plot SURFACES.csv OUT.png [--title TEXT] [--vol-slice VOL]

CSV columns (header required, as written by bs_surface):
    moneyness,strike,maturity,vol,price,delta,gamma,vega,theta,vanna,volga
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

# Select Agg before pyplot is imported, or matplotlib tries to pick an
# interactive backend and fails with no display.
matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

REQUIRED = ("moneyness", "maturity", "vol", "price", "delta", "gamma")


def read_surfaces(path: Path) -> dict[float, dict[str, np.ndarray]]:
    """Group rows by volatility and pivot each slice onto its (moneyness, maturity) grid."""
    with path.open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise SystemExit(f"{path} has a header but no data rows")
    missing = [c for c in REQUIRED if c not in rows[0]]
    if missing:
        raise SystemExit(f"{path} is missing column(s): {', '.join(missing)}")

    by_vol: dict[float, list[dict]] = defaultdict(list)
    for row in rows:
        try:
            by_vol[float(row["vol"])].append(row)
        except (TypeError, ValueError) as exc:
            raise SystemExit(f"{path}: unparseable vol in row {row!r} ({exc})")

    slices: dict[float, dict[str, np.ndarray]] = {}
    for vol, vol_rows in by_vol.items():
        moneyness = np.array([float(r["moneyness"]) for r in vol_rows])
        maturity = np.array([float(r["maturity"]) for r in vol_rows])
        axis_m = np.unique(moneyness)
        axis_t = np.unique(maturity)

        # bs_surface emits a full cartesian product, so a plain reshape would work
        # if the row order were guaranteed. It is not -- rows arrive concatenated
        # from independent tasks -- so scatter each value into its grid cell by
        # index instead.
        im = np.searchsorted(axis_m, moneyness)
        it = np.searchsorted(axis_t, maturity)

        slice_data: dict[str, np.ndarray] = {"moneyness": axis_m, "maturity": axis_t}
        for field in ("price", "delta", "gamma", "vega", "theta"):
            if field not in vol_rows[0]:
                continue
            grid = np.full((axis_t.size, axis_m.size), np.nan)
            grid[it, im] = [float(r[field]) for r in vol_rows]
            slice_data[field] = grid
        slices[vol] = slice_data

    return dict(sorted(slices.items()))


def _surface(ax, slice_data, field, title, cmap, fig, fmt=None):
    x, y = slice_data["moneyness"], slice_data["maturity"]
    z = slice_data[field]
    mesh = ax.contourf(x, y, z, levels=24, cmap=cmap)
    bar = fig.colorbar(mesh, ax=ax)
    if fmt:
        bar.ax.yaxis.set_major_formatter(fmt)
    # At-the-money is the reference line every one of these surfaces is read
    # against, so mark it rather than leaving the eye to find x=1.
    ax.axvline(1.0, color="white", linewidth=0.9, linestyle="--", alpha=0.75)
    ax.set_title(title, fontsize=10)
    ax.set_xlabel("moneyness  $K/S_0$")
    ax.set_ylabel("maturity  $T$ (years)")


def plot(slices, out_png: Path, title: str, vol_slice: float | None) -> None:
    vols = list(slices)
    # Default to the middle slice: the extremes of a vol sweep are the least
    # representative surfaces to lead with.
    if vol_slice is None:
        shown = vols[len(vols) // 2]
    else:
        shown = min(vols, key=lambda v: abs(v - vol_slice))
    data = slices[shown]

    fig, axes = plt.subplots(2, 2, figsize=(12.5, 9.0), dpi=140)

    _surface(axes[0][0], data, "price", f"Call price,  $\\sigma$ = {shown:.0%}",
             "viridis", fig)
    _surface(axes[0][1], data, "delta", f"Delta,  $\\sigma$ = {shown:.0%}",
             "coolwarm", fig)
    _surface(axes[1][0], data, "gamma", f"Gamma,  $\\sigma$ = {shown:.0%}",
             "magma", fig)

    # Fourth panel: the swept dimension. One delta curve per volatility at the
    # longest maturity, which is where the vol effect is most visible.
    ax = axes[1][1]
    colors = plt.cm.plasma(np.linspace(0.1, 0.85, len(vols)))
    for vol, color in zip(vols, colors):
        sl = slices[vol]
        t_index = int(np.argmax(sl["maturity"]))
        ax.plot(sl["moneyness"], sl["delta"][t_index, :], linewidth=1.7,
                color=color, label=f"$\\sigma$ = {vol:.0%}")
    ax.axvline(1.0, color="0.6", linewidth=0.9, linestyle="--")
    ax.axhline(0.5, color="0.85", linewidth=0.8)
    longest = max(max(slices[v]["maturity"]) for v in vols)
    ax.set_title(f"Delta against moneyness at $T$ = {longest:g}y\n"
                 f"one line per swept volatility", fontsize=10)
    ax.set_xlabel("moneyness  $K/S_0$")
    ax.set_ylabel("delta")
    ax.grid(alpha=0.3)
    ax.legend(fontsize="small", title="swept axis")

    points = sum(slices[v]["price"].size for v in vols)
    fig.suptitle(
        f"{title}\n{len(vols)} volatility slices, "
        f"{data['moneyness'].size} x {data['maturity'].size} moneyness x maturity grid, "
        f"{points:,} option prices",
        fontsize=12,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(out_png)
    plt.close(fig)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("csv", type=Path, help="combined surfaces CSV to read")
    parser.add_argument("out_png", type=Path, help="PNG to write")
    parser.add_argument("--title", default="Black-Scholes price and greek surfaces")
    parser.add_argument("--vol-slice", type=float, default=None,
                        help="volatility whose surfaces to draw; default is the middle slice")
    args = parser.parse_args(argv)

    slices = read_surfaces(args.csv)
    args.out_png.parent.mkdir(parents=True, exist_ok=True)
    plot(slices, args.out_png, args.title, args.vol_slice)

    # Echo a table so the job log carries numbers, not just a file path. ATM is
    # the row a reader checks first, so report it per slice.
    print(f"{'vol':>7} {'grid':>12} {'ATM price':>11} {'ATM delta':>10} "
          f"{'ATM gamma':>11} {'max gamma':>11}")
    for vol, data in slices.items():
        m_atm = int(np.argmin(np.abs(data["moneyness"] - 1.0)))
        t_max = int(np.argmax(data["maturity"]))
        grid = f"{data['moneyness'].size}x{data['maturity'].size}"
        print(f"{vol:>7.2%} {grid:>12} {data['price'][t_max, m_atm]:>11.4f} "
              f"{data['delta'][t_max, m_atm]:>10.4f} "
              f"{data['gamma'][t_max, m_atm]:>11.6f} "
              f"{np.nanmax(data['gamma']):>11.6f}")
    print(f"wrote {args.out_png}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
