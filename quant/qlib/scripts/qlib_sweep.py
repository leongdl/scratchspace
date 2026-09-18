#!/usr/bin/env python
"""Run ONE point of a qlib parameter sweep and record its metrics.

`qrun` drives qlib from a YAML file, which makes a sweep awkward: every point
needs its own generated config, and the metrics come back only as log text. This
does the same workflow through qlib's API instead, takes the swept parameters from
argv, and writes two machine-readable artifacts per point:

    metrics-<tag>.json   the swept parameters plus every metric qlib recorded
    report-<tag>.csv     the daily backtest series, for the return-curve overlay

One invocation is one sweep point, which is the unit an OpenJD task owns.

    qlib_sweep.py --data-dir ~/.qlib/qlib_data/cn_data --out-dir /out \\
                  --tag d8-k50 --max-depth 8 --topk 50 --n-drop 5

Note on CWD: do not run this from /qlib. The repository root shadows the
installed package with a source tree that has no compiled Cython _libs, and the
import fails with "No module named 'qlib.data._libs.rolling'".
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--data-dir", required=True, help="qlib provider_uri (the extracted dataset)")
    p.add_argument("--out-dir", required=True, help="where to write metrics/report artifacts")
    p.add_argument("--tag", required=True, help="identifies this sweep point in filenames")

    # Swept axes. Defaults match the upstream LightGBM Alpha158 benchmark so a
    # single run with no overrides reproduces the published configuration.
    p.add_argument("--max-depth", type=int, default=8, help="LightGBM tree depth: model complexity")
    p.add_argument("--num-leaves", type=int, default=210)
    p.add_argument("--learning-rate", type=float, default=0.2)
    p.add_argument("--topk", type=int, default=50, help="holdings: portfolio concentration")
    p.add_argument("--n-drop", type=int, default=5, help="names swapped per rebalance: turnover")

    p.add_argument("--market", default="csi300")
    p.add_argument("--benchmark", default="SH000300")
    p.add_argument("--num-threads", type=int, default=0, help="0 lets LightGBM pick")
    p.add_argument("--early-stopping", type=int, default=50)
    p.add_argument("--num-boost-round", type=int, default=1000)

    # Segments. Shrinking the training window is the cheapest way to make a local
    # sweep fast, so they are parameters rather than constants.
    p.add_argument("--train", default="2008-01-01:2014-12-31")
    p.add_argument("--valid", default="2015-01-01:2016-12-31")
    p.add_argument("--test", default="2017-01-01:2020-08-01")
    return p.parse_args()


def split(span: str, what: str) -> list[str]:
    parts = span.split(":")
    if len(parts) != 2:
        raise SystemExit(f"--{what} must be START:END, got {span!r}")
    return parts


def main() -> int:
    args = parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    train = split(args.train, "train")
    valid = split(args.valid, "valid")
    test = split(args.test, "test")

    import qlib
    from qlib.constant import REG_CN
    from qlib.utils import init_instance_by_config
    from qlib.workflow import R
    from qlib.workflow.record_temp import PortAnaRecord, SigAnaRecord, SignalRecord

    print(f"[sweep] qlib {qlib.__version__} from {qlib.__file__}", flush=True)
    # mlflow tracking goes under the output dir so each point's artifacts persist
    # next to its metrics instead of in a per-task scratch directory.
    qlib.init(provider_uri=args.data_dir, region=REG_CN,
              exp_manager={
                  "class": "MLflowExpManager",
                  "module_path": "qlib.workflow.expm",
                  "kwargs": {
                      "uri": (out_dir / "mlruns").as_uri(),
                      "default_exp_name": "sweep",
                  },
              })

    handler_config = {
        "start_time": train[0],
        "end_time": test[1],
        "fit_start_time": train[0],
        "fit_end_time": train[1],
        "instruments": args.market,
    }

    model_config = {
        "class": "LGBModel",
        "module_path": "qlib.contrib.model.gbdt",
        "kwargs": {
            "loss": "mse",
            "colsample_bytree": 0.8879,
            "learning_rate": args.learning_rate,
            "subsample": 0.8789,
            "lambda_l1": 205.6999,
            "lambda_l2": 580.9768,
            "max_depth": args.max_depth,
            "num_leaves": args.num_leaves,
            "num_threads": args.num_threads,
            "early_stopping_rounds": args.early_stopping,
            "num_boost_round": args.num_boost_round,
        },
    }

    dataset_config = {
        "class": "DatasetH",
        "module_path": "qlib.data.dataset",
        "kwargs": {
            "handler": {
                "class": "Alpha158",
                "module_path": "qlib.contrib.data.handler",
                "kwargs": handler_config,
            },
            "segments": {"train": train, "valid": valid, "test": test},
        },
    }

    port_analysis_config = {
        "strategy": {
            "class": "TopkDropoutStrategy",
            "module_path": "qlib.contrib.strategy",
            "kwargs": {"signal": "<PRED>", "topk": args.topk, "n_drop": args.n_drop},
        },
        "backtest": {
            "start_time": test[0],
            "end_time": test[1],
            "account": 100000000,
            "benchmark": args.benchmark,
            "exchange_kwargs": {
                "limit_threshold": 0.095,
                "deal_price": "close",
                "open_cost": 0.0005,
                "close_cost": 0.0015,
                "min_cost": 5,
            },
        },
    }

    model = init_instance_by_config(model_config)
    dataset = init_instance_by_config(dataset_config)

    with R.start(experiment_name="sweep", recorder_name=args.tag):
        model.fit(dataset)
        recorder = R.get_recorder()

        SignalRecord(model, dataset, recorder).generate()
        SigAnaRecord(recorder, ana_long_short=False, ann_scaler=252).generate()
        PortAnaRecord(recorder, port_analysis_config, "day").generate()

        metrics = dict(recorder.list_metrics())
        recorder_id = recorder.id

        # The daily backtest series is what the return-curve overlay needs. Its
        # object name is stable across qlib versions that write a 1day report;
        # a missing report is recorded rather than raised, so one unplottable
        # point cannot fail the whole sweep.
        report = None
        try:
            report = recorder.load_object("portfolio_analysis/report_normal_1day.pkl")
        except Exception as exc:  # noqa: BLE001 - want the reason in the log
            print(f"[sweep] no daily report to export ({type(exc).__name__}: {exc})", flush=True)

    if report is not None:
        # Excess return over the benchmark, net of cost, accumulated. That is the
        # line a reader actually wants to compare across sweep points.
        wanted = [c for c in ("return", "bench", "cost", "turnover") if c in report.columns]
        frame = report[wanted].copy()
        if "return" in frame and "bench" in frame:
            net = frame["return"] - frame["bench"] - frame.get("cost", 0.0)
            frame["cum_excess_return_with_cost"] = net.cumsum()
        frame.to_csv(out_dir / f"report-{args.tag}.csv", index_label="date")
        print(f"[sweep] wrote report-{args.tag}.csv ({len(frame)} rows)", flush=True)

    record = {
        "tag": args.tag,
        "recorder_id": recorder_id,
        "params": {
            "max_depth": args.max_depth,
            "num_leaves": args.num_leaves,
            "learning_rate": args.learning_rate,
            "topk": args.topk,
            "n_drop": args.n_drop,
            "market": args.market,
            "train": args.train,
            "valid": args.valid,
            "test": args.test,
        },
        "metrics": metrics,
    }
    metrics_path = out_dir / f"metrics-{args.tag}.json"
    metrics_path.write_text(json.dumps(record, indent=2, default=str))

    # A metrics file with no metrics in it is a silent failure: the plot step
    # would draw an empty grid. Fail here instead.
    if not metrics:
        print("[sweep] ERROR: qlib recorded no metrics for this point", file=sys.stderr)
        return 1

    print(f"[sweep] wrote {metrics_path.name} with {len(metrics)} metrics", flush=True)
    for key in sorted(metrics):
        print(f"[sweep]   {key} = {metrics[key]}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
