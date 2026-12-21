"""Exercise P1: load the retail CSV files into a new SQLite database.

You write the four functions marked TODO. Everything else is provided.
Check your work at any time from the aws-retail folder (PowerShell):

    python learning/exercises/check_p1.py

Run the loader itself:

    python learning/exercises/p1_csv_loader.py

What the finished loader does:
    1. Reads stores.csv, sales_lines.csv and return_events.csv from data/sample/.
    2. Converts text values from the CSV into proper Python types.
    3. Creates a fresh database file with the schema from sql/seed.sql.
    4. Inserts every row inside ONE transaction: all rows load, or none do.
    5. Logs one line per stage with the run ID and row counts.

Read learning/P1_python_for_data_engineering.md before you start.
"""

import csv
import logging
import sqlite3
import sys
import uuid
from contextlib import closing
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
SOURCE_DIR = REPO_ROOT / "data" / "sample"
OUTPUT_DB = REPO_ROOT / "learning" / "exercises" / "output" / "p1_loaded.sqlite"
LOGGER = logging.getLogger("p1_csv_loader")

# Load order matters: a parent table must be loaded before its children,
# because the foreign keys are checked as each row is inserted.
TABLES = (
    ("stores", ("store_id", "store_name")),
    ("sales_lines", ("sale_line_id", "store_id", "sold_on", "quantity", "status")),
    ("return_events", ("return_id", "sale_line_id", "returned_on", "quantity", "status")),
)
INTEGER_COLUMNS = {"sale_line_id", "return_id", "quantity"}


class LoadError(Exception):
    """Raised when the load fails. `stage` says where: 'read', 'parse' or 'insert'."""

    def __init__(self, stage: str, message: str):
        super().__init__(f"{stage}: {message}")
        self.stage = stage


# ---------------------------------------------------------------------------
# Provided helper: creates the empty tables. Do not change it.
# ---------------------------------------------------------------------------
def create_schema(connection: sqlite3.Connection) -> None:
    """Run only the CREATE TABLE statements from sql/seed.sql (not its INSERTs).

    Reusing seed.sql keeps one definition of the schema, so the loader and
    the API can never disagree about table structure.
    """
    seed_sql = (REPO_ROOT / "sql" / "seed.sql").read_text(encoding="utf-8")
    for statement in seed_sql.split(";"):
        if statement.strip().upper().startswith("CREATE TABLE"):
            connection.execute(statement)


# ---------------------------------------------------------------------------
# TODO 1
# ---------------------------------------------------------------------------
def read_csv(path: Path) -> list[dict[str, str]]:
    """Return every data row of a CSV file as a dictionary keyed by column name.

    Example: the first row of stores.csv becomes
        {"store_id": "AUS", "store_name": "Austin Central"}

    Requirements:
      - Use csv.DictReader. Open the file with encoding="utf-8" and newline="".
      - The header row is NOT returned as data.
      - Every value stays a string at this stage.

    Hint: list(csv.DictReader(file)) inside a `with open(...) as file:` block.
    """
    raise NotImplementedError("TODO 1: read_csv")


# ---------------------------------------------------------------------------
# TODO 2
# ---------------------------------------------------------------------------
def parse_positive_int(value: str, column: str) -> int:
    """Convert a CSV text value to a positive integer, or raise ValueError.

    Examples:
        parse_positive_int("100", "quantity")  -> 100
        parse_positive_int(" 7 ", "quantity")  -> 7       (spaces are allowed)
        parse_positive_int("0", "quantity")    -> ValueError
        parse_positive_int("-5", "quantity")   -> ValueError
        parse_positive_int("abc", "quantity")  -> ValueError
        parse_positive_int("2.5", "quantity")  -> ValueError

    The error message must include the column name and the bad value, for
    example: "quantity must be a positive integer, got 'abc'". A clear message
    is what lets someone fix the source file at 3 a.m.

    Hint: int(value.strip()) raises ValueError by itself for "abc" and "2.5".
    You still need to reject 0 and negative numbers yourself.
    """
    raise NotImplementedError("TODO 2: parse_positive_int")


# ---------------------------------------------------------------------------
# TODO 3
# ---------------------------------------------------------------------------
def to_row_tuple(row: dict[str, str], columns: tuple[str, ...]) -> tuple:
    """Turn one CSV dictionary into a tuple of values, in `columns` order.

    - Columns listed in INTEGER_COLUMNS go through parse_positive_int().
    - Every other column keeps its string value, with surrounding spaces removed.

    Example:
        to_row_tuple({"store_id": " SEA ", "store_name": "Seattle Downtown"},
                     ("store_id", "store_name"))
        -> ("SEA", "Seattle Downtown")

    Hint: build a list in a for loop over `columns`, then return tuple(the_list).
    """
    raise NotImplementedError("TODO 3: to_row_tuple")


# ---------------------------------------------------------------------------
# TODO 4
# ---------------------------------------------------------------------------
def run_load(source_dir: Path, db_path: Path, run_id: str) -> dict[str, int]:
    """Load all three CSV files into a NEW database at db_path.

    Return the number of rows loaded per table, for example:
        {"stores": 5, "sales_lines": 9, "return_events": 9}

    Required behaviour (the checker tests every point):
      a. Idempotent: if db_path already exists, delete it first, so running
         the loader twice gives the same result, not doubled rows.
         (db_path.unlink(missing_ok=True); also create db_path.parent if needed.)
      b. Switch foreign keys on: connection.execute("PRAGMA foreign_keys = ON")
      c. Call create_schema(connection).
      d. Read and parse every file BEFORE inserting anything. If read_csv fails
         (OSError), raise LoadError("read", ...). If parsing fails
         (ValueError or KeyError), raise LoadError("parse", ...).
      e. Insert all tables inside ONE transaction using `with connection:`
         and connection.executemany(...). Build the INSERT with ? placeholders,
         never by pasting values into the SQL string.
      f. If any insert fails (sqlite3.Error), the transaction must roll back,
         so no table keeps any rows, and you raise LoadError("insert", ...).
      g. Log at INFO level after each table:
             run=<run_id> stage=load table=<name> status=ok rows=<n>
         and on failure log at ERROR level:
             run=<run_id> stage=<stage> status=failed error=<message>
      h. Close the connection in every case (use closing(...) as in retail_demo.py).

    Hint for the INSERT text, for table "stores":
        INSERT INTO stores (store_id, store_name) VALUES (?, ?)
    ", ".join(columns) and ", ".join("?" for _ in columns) build the two lists.
    """
    raise NotImplementedError("TODO 4: run_load")


# ---------------------------------------------------------------------------
# Provided entry point. Do not change it.
# ---------------------------------------------------------------------------
def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run_id = uuid.uuid4().hex[:12]
    try:
        counts = run_load(SOURCE_DIR, OUTPUT_DB, run_id)
    except LoadError as error:
        print(f"Load failed at stage '{error.stage}'. See the log above.", file=sys.stderr)
        return 1
    print(f"Loaded {counts} into {OUTPUT_DB}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
