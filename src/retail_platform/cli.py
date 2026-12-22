"""Command line: ``retail-pipeline <command>`` (or ``python -m retail_platform <command>``).

run            full load of the historical extract
simulate-feed  deliver the next trading day(s) of the historical extract as daily files
daily          load daily files that are new or changed
compare        check that the daily tables equal the full-load tables (after a complete replay)
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

from retail_platform import config, daily, feed, pipeline, storage
from retail_platform.quality import enforce
from retail_platform.spark import get_spark


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="retail-pipeline", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--env", choices=["local", "databricks"], default=None,
                        help="defaults to RETAIL_ENV, else local")
    common.add_argument("--catalog", default="workspace")
    common.add_argument("--schema", default="retail", help="full-load schema")

    run = sub.add_parser("run", parents=[common], help="full load")
    run.add_argument("--stages", default=",".join(pipeline.STAGES),
                     help=f"comma-separated subset of {','.join(pipeline.STAGES)}")
    for name, text in (("simulate-feed", "deliver the next day(s) as files"), ("daily", "load new daily files"),
                       ("compare", "compare daily tables with the full load")):
        command = sub.add_parser(name, parents=[common], help=text)
        command.add_argument("--daily-schema", default="retail_daily", help="schema of the daily-load tables")
        if name == "simulate-feed":
            command.add_argument("--days", type=int, default=1, help="number of trading days to deliver")
            command.add_argument("--until", default="", help="deliver every day up to this date instead of --days")
    return parser


def _full_settings(args: argparse.Namespace) -> config.Settings:
    if args.env == "databricks":
        return config.databricks_settings(args.catalog, args.schema)
    if args.env == "local":
        return config.local_settings()
    return config.settings_from_env()


def _daily_settings(args: argparse.Namespace, full: config.Settings) -> config.Settings:
    if full.env == "databricks":
        return config.databricks_settings(args.catalog, args.daily_schema)
    return config.local_daily_settings()


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s",
                        stream=sys.stdout)
    full = _full_settings(args)

    if args.command == "simulate-feed":
        settings = _daily_settings(args, full)
        if settings.env == "databricks":
            storage.ensure_namespace(get_spark(), settings)
        sources = [f"{full.landing_dir}/{name}" for name in config.SOURCE_SHEETS.values()]
        delivered = feed.deliver(sources, settings.feed_dir, days=args.days, until=args.until or None)
        print(json.dumps({"delivered_days": len(delivered), "first": delivered[0] if delivered else None,
                          "last": delivered[-1] if delivered else None}))
        return 0

    if args.command == "compare":
        results = daily.compare_with_full(get_spark(), _daily_settings(args, full), full)
        for result in results:
            print(result.line())
        enforce(results)
        return 0

    try:
        if args.command == "daily":
            report = daily.run_daily(get_spark(), _daily_settings(args, full))
        else:
            stages = tuple(s.strip() for s in args.stages.split(",") if s.strip())
            unknown = set(stages) - set(pipeline.STAGES)
            if unknown:
                raise ValueError(f"unknown stages {sorted(unknown)}, expected {','.join(pipeline.STAGES)}")
            report = pipeline.run_pipeline(get_spark(), full, stages=stages)
    except Exception as error:  # noqa: BLE001 - already logged and recorded by the pipeline
        # Raise rather than return: a Databricks wheel task ignores the entry point's return value.
        # A text message still exits with 1, and is the only trace if the run log could not be written.
        raise SystemExit(pipeline.describe_error(error)[:1000]) from None
    print(json.dumps({"run_id": report.run_id, "status": report.status, "rows": report.row_counts,
                      "seconds": report.stage_seconds}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
