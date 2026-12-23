"""Study a table and suggest data-quality rules it is missing. Plain counting, no AI; it only reads.

    1. Learn rules from the earlier days.
    2. Try them on the most recent days, which were not used for learning.
    3. Suggest only rules that raised almost no alarms there, with the numbers behind each one.

Every rule can be checked on one day's data alone, because that is how new data arrives.
"""

from __future__ import annotations

import hashlib
import math
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime

from retail_ai.clients import Warehouse

TOLERANCE = 0.0005      # a rule may already be broken by 0.05% of rows (or groups)
MIN_ROWS = 1000         # learn nothing from fewer rows
MAX_VALUES = 60         # a column with more different values gets no list of allowed values
MAX_SHAPES = 3          # a code column with more different shapes gets no format rule
KEY_VALUES = 1000       # a text column with at least this many values can identify things, such as invoices
TRIAL_SHARE = 0.2       # the most recent 20% of days are the trial
MAX_TRIAL_ALARMS = 0.01  # share of trial days on which a suggested rule may have raised an alarm
CAP_REACH = 50          # suggest no upper limit when the maximum is more than 50 times the 99.9th percentile

NUMBERS, TEXTS = ("int", "bigint", "smallint", "double", "float", "decimal"), ("string",)


@dataclass(frozen=True)
class Table:
    source: str                         # a table name, or a query in brackets
    day: str = "invoice_date"
    kind: str = "line_type"             # rows of different kinds can follow different rules
    name: str = "silver_sales_lines"


@dataclass
class Rule:
    id: str
    group: str                          # empty, sign, limit, values, format, relation, key, share, duplicate
    column: str
    text: str
    evidence: str
    bad_row: str = ""                   # SQL that is true for a row breaking the rule
    key: str = ""                       # for key rules: rows with the same key must agree on `column`
    limit: float = 0.0                  # for share rules: highest allowed share of empty values in a day
    broken: int = 0                     # rows (or groups, or days for share rules) breaking it in all data
    broken_days: int = 0
    trial_days: int = 0
    trial_alarms: int = 0               # trial days on which the rule learned earlier would have raised an alarm

    @property
    def definition(self) -> str:
        """Changes when the rule itself changes, so an old approval is not carried over to a different rule."""
        return hashlib.sha256(f"{self.id}|{self.bad_row}|{self.key}|{self.limit}".encode()).hexdigest()[:12]


# What the pipeline already does about each rule. Anything not listed here is new.
_CHECKED, _CALCULATED, _ADDED = "Already checked", "Calculated by the pipeline", "Added from a suggestion"
_KNOWN = {
    "empty:quantity": (_CHECKED, "silver_no_null_typed_values"),
    "empty:unit_price": (_CHECKED, "silver_no_null_typed_values"),
    "empty:invoice_ts": (_CHECKED, "silver_no_null_typed_values"),
    "empty:invoice": (_CHECKED, "quarantine: missing_key"),
    "empty:stock_code": (_CHECKED, "quarantine: missing_key"),
    "format:invoice": (_CHECKED, "quarantine: unexpected_invoice_format"),
    "sign:quantity:above": (_CHECKED, "silver_sales_positive"),
    "sign:quantity:below": (_CHECKED, "silver_cancellations_negative"),
    "sign:unit_price:above": (_CHECKED, "silver_sales_positive, quarantine: cancellation_with_zero_price"),
    "sign:unit_price:not_below": (_CHECKED, "quarantine: negative_price"),
    "duplicate:all": (_CHECKED, "exact duplicates are removed"),
    **{f"empty:{c}": (_CALCULATED, "") for c in ("line_value", "invoice_date", "year_month", "has_customer", "line_type")},
    **{f"relation:{c}": (_CALCULATED, "") for c in ("line_value", "invoice_date", "year_month", "has_customer")},
    "values:line_type": (_CALCULATED, ""),
    # Approved on 2026-12-23. These warn; they do not stop a load.
    "empty:description": (_ADDED, "silver_description_filled"),
    "empty:country": (_ADDED, "silver_country_filled"),
    "format:customer_id": (_ADDED, "silver_customer_id_five_digits"),
    "sign:unit_price:zero": (_ADDED, "silver_unsold_lines_have_no_price"),
    "key:invoice:customer_id": (_ADDED, "silver_one_customer_per_invoice"),
    "key:invoice:country": (_ADDED, "silver_one_country_per_invoice"),
    "key:customer_id:country": (_ADDED, "silver_one_country_per_customer_day"),
    "share:customer_id": (_ADDED, "silver_customer_id_mostly_filled"),
}


def known(rule: Rule) -> tuple[str, str] | None:
    """How the pipeline already covers this rule, or None if it is new."""
    return _KNOWN.get(rule.id)


def found_here(rule: Rule) -> bool:
    """New, or added to the pipeline because it was suggested here."""
    return rule.id not in _KNOWN or _KNOWN[rule.id][0] == _ADDED


@dataclass
class Report:
    rules: list[Rule]
    rejected: list[Rule] = field(default_factory=list)   # true of the past, but failed the trial
    rows: int = 0
    first: date | None = None
    last: date | None = None
    trial_from: date | None = None


@dataclass
class _Column:
    name: str
    type: str
    distinct: int = 0

    @property
    def number(self) -> bool:
        return self.type.startswith(NUMBERS)

    @property
    def text(self) -> bool:
        return self.type in TEXTS


def words(name: str) -> str:
    """'invoice_ts' becomes 'invoice time'."""
    swap = {"ts": "time", "id": "ID"}
    return " ".join(swap.get(part, part) for part in name.split("_") if part)


def _sentence(text: str) -> str:
    return text[0].upper() + text[1:]


def _is_empty(column: str, yes: str = "1", no: str = "0") -> str:
    return f"CASE WHEN {_name(column)} IS NULL THEN {yes} ELSE {no} END"


def quote(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _name(column: str) -> str:
    return "`" + column.replace("`", "``") + "`"


def _as_date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def _round_up(value: float) -> float:
    """The next of 1, 2, 5, 10, 20, 50 ..."""
    size = 10 ** math.floor(math.log10(value))
    return next(step * size for step in (1, 2, 5, 10) if step * size >= value)


def _within(table: Table, where: str) -> Table:
    return Table(f"(SELECT * FROM {table.source} WHERE {where})", table.day, table.kind, table.name)


def _list(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


# --- learning ---------------------------------------------------------------------------------------------------

def columns(warehouse: Warehouse, table: Table) -> list[_Column]:
    """Business columns only; technical ones start with an underscore."""
    found = warehouse.run(f"DESCRIBE QUERY SELECT * FROM {table.source}").rows
    return [_Column(row[0], row[1]) for row in found if not row[0].startswith("_")]


def _relations(warehouse: Warehouse, table: Table, cols: list[_Column]) -> tuple[list[Rule], set[str]]:
    """Columns that can be worked out from others: a product, a date from a time, a month, a yes/no flag."""
    numbers, texts = [c.name for c in cols if c.number], [c.name for c in cols if c.text]
    times, days = [c.name for c in cols if c.type == "timestamp"], [c.name for c in cols if c.type == "date"]
    flags, tests = [c.name for c in cols if c.type == "boolean"], []
    for i, a in enumerate(numbers):
        for b in numbers[i + 1:]:
            tests += [(c, f"{words(c)} equals {words(a)} times {words(b)}",
                       f"abs({_name(c)} - {_name(a)} * {_name(b)}) > 0.0005")
                      for c in numbers if c not in (a, b)]
    tests += [(d, f"{words(d)} is the day of {words(t)}", f"{_name(d)} <> to_date({_name(t)})") for d in days for t in times]
    tests += [(m, f"{words(m)} is the month of {words(d)}", f"{_name(m)} <> date_format({_name(d)}, 'yyyy-MM')")
              for m in texts for d in days]
    tests += [(f, f"{words(f)} is true exactly when {words(c.name)} is filled",
               f"{_name(f)} <> ({_name(c.name)} IS NOT NULL)")
              for f in flags for c in cols if c.name != f]
    if not tests:
        return [], set()
    row = warehouse.run("SELECT count(*), " + ", ".join(f"count_if({t[2]}), count({t[2]})" for t in tests)
                        + f" FROM {table.source}").rows[0]
    rules, derived = [], set()
    for i, (column, text, bad) in enumerate(tests):
        broken, compared = row[1 + 2 * i], row[2 + 2 * i]
        # A flag that is always true "matches" every column that is always filled; that says nothing.
        if compared < MIN_ROWS or broken > TOLERANCE * compared or column in derived:
            continue
        derived.add(column)
        rules.append(Rule(f"relation:{column}", "relation", column, _sentence(text) + ".",
                          f"Compared on {compared:,} rows.", bad_row=bad))
    return rules, derived


def _merge(per_kind: dict[str, str]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {}
    for kind, found in per_kind.items():
        grouped.setdefault(found, []).append(kind)
    return grouped


_SIGNS = {"above": ("always above zero", "<= 0"), "below": ("always below zero", ">= 0"),
          "zero": ("always zero", "<> 0"), "not_below": ("never below zero", "< 0")}


def _by_kind(warehouse: Warehouse, table: Table, cols: list[_Column], derived: set[str]) -> list[Rule]:
    """Rules on one column: never empty, its sign, an upper limit."""
    k = _name(table.kind)
    parts = ["count(*)"]
    for c in cols:
        n = _name(c.name)
        parts.append(f"count({n})")
        parts += ([f"count_if({n} > 0)", f"count_if({n} < 0)", f"count_if({n} = 0)", f"max(abs({n}))",
                   f"percentile_approx(abs({n}), 0.999)"] if c.number else ["0"] * 5)
    rows = warehouse.run(f"SELECT {k}, {', '.join(parts)} FROM {table.source} "
                         f"WHERE {k} IS NOT NULL GROUP BY 1 ORDER BY 1").rows
    kinds = {row[0]: row[1] for row in rows if row[1] >= MIN_ROWS}
    total = sum(row[1] for row in rows)
    rules = []

    def only(chosen: list[str]) -> tuple[str, str]:
        """Limit a rule to some kinds of row, unless it covers all of them."""
        if len(chosen) == len(rows):
            return "", ""
        return (f"{k} IN ({', '.join(quote(c) for c in chosen)}) AND ", f" for {_list([words(c) for c in chosen])} lines")

    def count(chosen: list[str]) -> str:
        return f"Learned from {sum(r[1] for r in rows if r[0] in chosen):,} of {total:,} rows."

    for i, c in enumerate(cols):
        n, at = _name(c.name), 2 + 6 * i
        filled = [r[0] for r in rows if r[0] in kinds and r[1] - r[at] <= TOLERANCE * r[1]]
        if len(filled) == len(kinds) and sum(r[1] - r[at] for r in rows) <= TOLERANCE * total:
            filled = [r[0] for r in rows]
        if filled:
            where, label = only(filled)
            rules.append(Rule(f"empty:{c.name}", "empty", c.name, _sentence(f"{words(c.name)} is never empty{label}."),
                              count(filled), bad_row=f"{where}{n} IS NULL"))
        if not c.number or c.name in derived:
            continue
        signs = {}
        for r in rows:
            values, positive, negative, zero = r[at:at + 4]
            if r[0] not in kinds or values < MIN_ROWS:
                continue
            allowed = TOLERANCE * values
            sign = ("zero" if positive + negative <= allowed else "above" if negative + zero <= allowed
                    else "below" if positive + zero <= allowed else "not_below" if negative <= allowed else None)
            if sign:
                signs[r[0]] = sign
        for sign, chosen in _merge(signs).items():
            where, label = only(chosen)
            says, bad = _SIGNS[sign]
            rules.append(Rule(f"sign:{c.name}:{sign}", "sign", c.name, _sentence(f"{words(c.name)} is {says}{label}."),
                              count(chosen), bad_row=f"{where}{n} {bad}"))
        for r in rows:
            top, usual = float(r[at + 4] or 0), float(r[at + 5] or 0)
            if r[0] not in kinds or not top or top > CAP_REACH * usual:
                continue
            cap = _round_up(2 * top)
            where, label = only([r[0]])
            size = "" if signs.get(r[0]) in ("above", "not_below") else "The size of "
            rules.append(Rule(f"limit:{c.name}:{r[0]}", "limit", c.name,
                              _sentence(f"{size}{words(c.name)} is never above {cap:,.0f}{label}."),
                              f"Highest so far: {top:,.2f}. The limit is at least twice that, rounded up.",
                              bad_row=f"{where}abs({n}) > {cap:.0f}"))
    return rules


def _texts(warehouse: Warehouse, table: Table, cols: list[_Column], derived: set[str]) -> list[Rule]:
    """Lists of allowed values, and formats of codes."""
    rules = []
    for c in cols:
        if not c.text or c.name in derived:
            continue
        n = _name(c.name)
        if c.distinct <= MAX_VALUES:
            found = warehouse.run(f"SELECT {n}, count(*) FROM {table.source} "
                                  f"WHERE {n} IS NOT NULL GROUP BY 1 ORDER BY 2, 1").rows
            if not found or sum(r[1] for r in found) < MIN_ROWS:
                continue
            rarest = _list([f"{r[0]} ({r[1]:,})" for r in found[:3]])
            rules.append(Rule(f"values:{c.name}", "values", c.name,
                              _sentence(f"{words(c.name)} is one of {len(found)} known values."),
                              f"Rarest, with number of rows: {rarest}. A rare value may be a mistake.",
                              bad_row=f"{n} NOT IN ({', '.join(quote(v) for v in sorted(r[0] for r in found))})"))
            continue
        shapes = warehouse.run(f"SELECT regexp_replace({n}, '[0-9]', '9'), count(*) FROM {table.source} "
                               f"WHERE {n} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 50").rows
        total = warehouse.run(f"SELECT count({n}) FROM {table.source}").rows[0][0]
        chosen, covered = [], 0
        while shapes and covered < (1 - TOLERANCE) * total and len(chosen) <= MAX_SHAPES:
            shape, rows = shapes.pop(0)
            chosen.append(shape)
            covered += rows
        if total < MIN_ROWS or not 1 <= len(chosen) <= MAX_SHAPES or not all("9" in s for s in chosen):
            continue
        pattern = "^(" + "|".join(_pattern(s) for s in chosen) + ")$"
        rules.append(Rule(f"format:{c.name}", "format", c.name,
                          _sentence(f"{words(c.name)} always looks like {' or '.join(chosen)} (9 = any digit)."),
                          f"True for {100 * covered / total:.3f}% of {total:,} values.",
                          bad_row=f"NOT {n} RLIKE {quote(pattern)}"))
    return rules


def _pattern(shape: str) -> str:
    """'C999' becomes 'C[0-9]{3}'."""
    return "".join(f"[0-9]{{{len(run)}}}" if run[0] == "9" else re.sub(r"([^A-Za-z0-9 _-])", r"\\\1", run)
                   for run in re.findall(r"9+|[^9]+", shape))


def _keys(warehouse: Warehouse, table: Table, cols: list[_Column], derived: set[str]) -> list[Rule]:
    """Rows that share a code on one day, such as an invoice number, and must agree on another column."""
    others = [c.name for c in cols if c.name not in derived and c.name != table.day and not c.number]
    rules = []
    for key in (c.name for c in cols if c.text and c.name not in derived and c.distinct >= KEY_VALUES):
        compare = [o for o in others if o != key]
        if not compare:
            continue
        row = warehouse.run(
            "SELECT count(*), " + ", ".join(f"count_if(n{i} > 1)" for i in range(len(compare))) + " FROM (SELECT "
            + ", ".join(f"count(DISTINCT {_name(o)}) + max({_is_empty(o)}) AS n{i}"
                        for i, o in enumerate(compare))
            + f" FROM {table.source} WHERE {_name(key)} IS NOT NULL GROUP BY {_name(table.day)}, {_name(key)} "
              "HAVING count(*) > 1)").rows[0]
        for i, other in enumerate(compare):
            if row[0] >= MIN_ROWS and row[1 + i] <= TOLERANCE * row[0]:
                rules.append(Rule(f"key:{key}:{other}", "key", other,
                                  f"All lines with the same {words(key)} on a day have the same {words(other)}.",
                                  f"Compared {row[0]:,} groups of two or more lines.", key=key))
    return rules


def _shares(warehouse: Warehouse, table: Table, cols: list[_Column], never_empty: set[str]) -> list[Rule]:
    """For columns that are often empty: the highest share of empty values in one day."""
    rules = []
    for c in cols:
        if c.name in never_empty:
            continue
        top = float(warehouse.run(f"SELECT max(s) FROM (SELECT avg({_is_empty(c.name, '1.0', '0.0')}) AS s "
                                  f"FROM {table.source} GROUP BY {_name(table.day)})").rows[0][0] or 0)
        limit = math.ceil(round(20 * (top + 0.05), 6)) / 20
        if limit <= 0.95:
            rules.append(Rule(f"share:{c.name}", "share", c.name,
                              f"At most {limit:.0%} of a day's lines have no {words(c.name)}.",
                              f"Highest day so far: {top:.1%}. The limit adds at least 5 points.", limit=limit))
    return rules


def learn(warehouse: Warehouse, table: Table) -> list[Rule]:
    cols = columns(warehouse, table)
    counts = warehouse.run("SELECT " + ", ".join(f"approx_count_distinct({_name(c.name)})" for c in cols)
                           + f" FROM {table.source}").rows[0]
    for c, distinct in zip(cols, counts, strict=True):
        c.distinct = distinct
    rules, derived = _relations(warehouse, table, cols)
    rules += _by_kind(warehouse, table, cols, derived)
    rules += _texts(warehouse, table, cols, derived)
    rules += _keys(warehouse, table, cols, derived)
    never_empty = {r.column for r in rules if r.bad_row == f"{_name(r.column)} IS NULL"}  # for every kind of row
    rules += _shares(warehouse, table, cols, never_empty | derived)
    rules.append(Rule("duplicate:all", "duplicate", "", "No two lines on a day are identical in every column.",
                      f"Compared {len(cols)} columns."))
    return rules


# --- checking ---------------------------------------------------------------------------------------------------

def check(warehouse: Warehouse, table: Table, rules: list[Rule]) -> tuple[dict[str, dict[date, int]], list[date]]:
    """How many rows (or groups) break each rule on each day, and all days checked. A share rule counts 1 per day."""
    day, broken = _name(table.day), {rule.id: {} for rule in rules}
    simple = [r for r in rules if r.bad_row or r.group == "share"]
    parts = [f"count_if({r.bad_row})" if r.bad_row else
             f"CASE WHEN avg({_is_empty(r.column, '1.0', '0.0')}) > {r.limit} THEN 1 ELSE 0 END" for r in simple]
    batches = [(simple, warehouse.run(f"SELECT {', '.join([day, *parts])} FROM {table.source} GROUP BY 1 ORDER BY 1").rows)]
    for key in dict.fromkeys(r.key for r in rules if r.group == "key"):
        group = [r for r in rules if r.key == key]
        inner = ", ".join(f"count(DISTINCT {_name(r.column)}) + max({_is_empty(r.column)}) AS n{i}"
                          for i, r in enumerate(group))
        batches.append((group, warehouse.run(
            f"SELECT {day}, {', '.join(f'count_if(n{i} > 1)' for i in range(len(group)))} FROM (SELECT {day}, {inner} "
            f"FROM {table.source} WHERE {_name(key)} IS NOT NULL GROUP BY {day}, {_name(key)}) GROUP BY 1").rows))
    if duplicate := [r for r in rules if r.group == "duplicate"]:
        names = ", ".join(_name(c.name) for c in columns(warehouse, table))
        batches.append((duplicate, warehouse.run(
            f"SELECT {day}, sum(n - 1) FROM (SELECT {day}, count(*) AS n FROM {table.source} "
            f"GROUP BY {names} HAVING count(*) > 1) GROUP BY 1").rows))
    for group, rows in batches:
        for row in rows:
            for rule, value in zip(group, row[1:], strict=True):
                if value and row[0] is not None:
                    broken[rule.id][_as_date(row[0])] = int(value)
    return broken, [_as_date(row[0]) for row in batches[0][1] if row[0] is not None]


def suggest(warehouse: Warehouse, table: Table) -> Report:
    day = _name(table.day)
    days = [_as_date(r[0]) for r in warehouse.run(
        f"SELECT DISTINCT {day} FROM {table.source} WHERE {day} IS NOT NULL ORDER BY 1").rows]
    if len(days) < 30:
        raise ValueError("At least 30 days of data are needed to suggest rules.")
    start = days[round(len(days) * (1 - TRIAL_SHARE))]
    def learn_and_check(learn_from: Table, check_on: Table):
        found = learn(warehouse, learn_from)
        return found, *check(warehouse, check_on, found)

    with ThreadPoolExecutor(2) as pool:
        past = pool.submit(learn_and_check, _within(table, f"{day} < DATE'{start}'"),
                           _within(table, f"{day} >= DATE'{start}'"))
        everything = pool.submit(learn_and_check, table, table)
        early, alarms, trial = past.result()
        rules, broken, _ = everything.result()
    tried = {rule.id: rule for rule in early}
    report = Report([], rows=warehouse.run(f"SELECT count(*) FROM {table.source}").rows[0][0],
                    first=days[0], last=days[-1], trial_from=start)
    for rule in rules:
        rule.broken, rule.broken_days = sum(broken[rule.id].values()), len(broken[rule.id])
        rule.trial_days = len(trial) if rule.id in tried else 0
        rule.trial_alarms = len(alarms.get(rule.id, {}))
        passed = rule.trial_days and rule.trial_alarms <= MAX_TRIAL_ALARMS * rule.trial_days
        (report.rules if passed else report.rejected).append(rule)
    kept = {rule.id for rule in rules}
    for rule in early:  # held early on, but no longer true of all the data
        if rule.id not in kept:
            rule.trial_days, rule.trial_alarms = len(trial), len(alarms[rule.id])
            report.rejected.append(rule)
    return report
