"""Load the retail fixtures and verify the output of the reference query."""

import argparse
import csv
import difflib
import io
import json
import sys
from urllib.error import URLError
from urllib.request import urlopen

from retail_demo import REPO_ROOT, ReportError, run_report


CSV_FIELDS = ("store_id", "store_name", "sold_units", "returned_units", "return_rate_pct")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", action="store_true", help="Verify the running local API instead of calling SQLite directly.")
    parser.add_argument("--port", type=int, default=8765, help="Local API port used with --api.")
    args = parser.parse_args()
    expected = (REPO_ROOT / "expected/store_return_rates.csv").read_text(encoding="utf-8")

    try:
        if args.api:
            with urlopen(f"http://127.0.0.1:{args.port}/api/return-rates", timeout=5) as response:
                rows = json.load(response)["rows"]
        else:
            rows = run_report()
    except (ReportError, URLError, TimeoutError, ValueError, KeyError) as error:
        print(f"Could not load report: {error}", file=sys.stderr)
        return 1

    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(CSV_FIELDS)
    for row in rows:
        store_id, store_name, sold_units, returned_units, return_rate = (row[field] for field in CSV_FIELDS)
        writer.writerow((store_id, store_name, sold_units, returned_units, f"{return_rate:.2f}"))

    actual = output.getvalue()
    if actual != expected:
        difference = difflib.unified_diff(
            expected.splitlines(keepends=True),
            actual.splitlines(keepends=True),
            fromfile="expected/store_return_rates.csv",
            tofile="actual query results",
        )
        sys.stderr.writelines(difference)
        return 1

    sys.stdout.write(actual)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
