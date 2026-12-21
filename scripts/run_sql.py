"""Run a SQL script against a SQLite database and print every result set as a table.

Use this when no SQL tool is installed, or to rerun a whole exploration or
validation script in one step. Read-only mode is the default, so a mistyped
DELETE or UPDATE fails instead of changing the database.

Examples (PowerShell, from the aws-retail folder):
    python scripts/run_sql.py sql/exploration/01_database_inspection.sql
    python scripts/run_sql.py sql/validation/01_data_quality_checks.sql --db retail-practice.sqlite
    python scripts/run_sql.py --query "SELECT * FROM stores"
"""

import argparse
import sqlite3
import sys
from contextlib import closing
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = REPO_ROOT / "retail-practice.sqlite"


def split_statements(sql_text: str) -> list[tuple[str, str]]:
    """Split a script into (title, statement) pairs.

    The title is the first '-- ' comment line after a blank line, so each
    result set can be matched to its explanation (for example "Q1. ...").
    """
    statements, buffer, title = [], "", ""
    for line in sql_text.splitlines(keepends=True):
        stripped = line.strip()
        if not buffer.strip() and not stripped:
            title = ""
            continue
        if not buffer.strip() and stripped.startswith("--"):
            text = stripped.lstrip("-").strip()
            if text and not title and not set(text) <= {"=", "-"}:
                title = text
            continue
        buffer += line
        if sqlite3.complete_statement(buffer):
            if buffer.strip().rstrip(";").strip():
                statements.append((title, buffer.strip()))
            buffer, title = "", ""
    if buffer.strip():
        statements.append((title, buffer.strip()))
    return statements


def print_table(columns: list[str], rows: list[tuple], max_rows: int) -> None:
    shown = rows[:max_rows]
    cells = [[("NULL" if value is None else " ".join(str(value).split())) for value in row] for row in shown]
    widths = [max([len(name)] + [len(row[i]) for row in cells]) for i, name in enumerate(columns)]
    print(" | ".join(name.ljust(widths[i]) for i, name in enumerate(columns)))
    print("-+-".join("-" * width for width in widths))
    for row in cells:
        print(" | ".join(value.ljust(widths[i]) for i, value in enumerate(row)))
    suffix = f", showing first {max_rows}" if len(rows) > max_rows else ""
    print(f"({len(rows)} row{'s' if len(rows) != 1 else ''}{suffix})")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("script", nargs="?", type=Path, help="Path to a .sql file.")
    source.add_argument("--query", help="A single SQL statement to run instead of a file.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help=f"SQLite file (default: {DEFAULT_DB.name}).")
    parser.add_argument("--write", action="store_true", help="Open read-write. Without it, any change is rejected.")
    parser.add_argument("--max-rows", type=int, default=50, help="Rows to print per result set.")
    args = parser.parse_args()

    if not args.db.exists():
        print(f"Database not found: {args.db}", file=sys.stderr)
        return 1

    sql_text = args.query if args.query else args.script.read_text(encoding="utf-8")
    mode = "rw" if args.write else "ro"
    uri = f"file:{args.db.resolve().as_posix()}?mode={mode}"

    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        failures = 0
        for number, (title, statement) in enumerate(split_statements(sql_text), start=1):
            print(f"\n=== [{number}] {title or statement.splitlines()[0][:70]}")
            try:
                cursor = connection.execute(statement)
            except sqlite3.Error as error:
                failures += 1
                print(f"ERROR: {type(error).__name__}: {error}")
                continue
            if cursor.description is None:
                print(f"OK ({cursor.rowcount if cursor.rowcount >= 0 else 0} rows affected)")
                continue
            print_table([column[0] for column in cursor.description], cursor.fetchall(), args.max_rows)
        if args.write:
            connection.commit()

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
