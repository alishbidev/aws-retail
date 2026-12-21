"""Command line: ``retail-pipeline run`` (or ``python -m retail_platform``)."""

from __future__ import annotations

import argparse
import json
import logging
import sys

from retail_platform import config, pipeline
from retail_platform.spark import get_spark


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="retail-pipeline", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run the pipeline")
    run.add_argument("--stages", default=",".join(pipeline.STAGES),
                     help=f"comma-separated subset of {','.join(pipeline.STAGES)}")
    run.add_argument("--env", choices=["local", "databricks"], default=None,
                     help="defaults to RETAIL_ENV, else local")
    run.add_argument("--catalog", default="workspace")
    run.add_argument("--schema", default="retail")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s",
                        stream=sys.stdout)
    if args.env == "databricks":
        settings = config.databricks_settings(args.catalog, args.schema)
    elif args.env == "local":
        settings = config.local_settings()
    else:
        settings = config.settings_from_env()

    stages = tuple(s.strip() for s in args.stages.split(",") if s.strip())
    unknown = set(stages) - set(pipeline.STAGES)
    if unknown:
        parser.error(f"unknown stages: {sorted(unknown)}")
    try:
        report = pipeline.run_pipeline(get_spark(), settings, stages=stages)
    except Exception:  # noqa: BLE001 - already logged and recorded by the pipeline
        # Raise rather than return: a Databricks wheel task ignores the entry point's return value.
        raise SystemExit(1) from None
    print(json.dumps({"run_id": report.run_id, "status": report.status, "rows": report.row_counts,
                      "seconds": report.stage_seconds}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
