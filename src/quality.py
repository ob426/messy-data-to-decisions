"""Data-quality checks.

The same rule is run twice: once on the raw export ("before") and once on
the table that export feeds in the warehouse ("after"). Because the rule is
identical, the before/after comparison is like for like.
"""
from __future__ import annotations

import pandas as pd

from .clean import BOOKING_STATUSES, TICKET_CATEGORIES, TICKET_STATUSES

ISO_DATE = r"\d{4}-\d{2}-\d{2}( \d{2}:\d{2}(:\d{2})?)?"


def _s(col: pd.Series) -> pd.Series:
    """String view of a column: missing -> '', whole floats such as 1.0 -> '1'."""
    def fmt(x):
        if x is None or (isinstance(x, float) and pd.isna(x)):
            return ""
        if isinstance(x, float) and x.is_integer():
            return str(int(x))
        return str(x)
    return col.map(fmt)


def blank(col):
    return _s(col).str.strip() == ""


def duplicated_nonblank(col):
    s = _s(col).str.strip()
    return (s != "") & s.duplicated(keep=False)


def not_canonical_email(col):
    s = _s(col)
    return (s.str.strip() != "") & ~s.str.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}")


def not_canonical_phone(col):
    s = _s(col)
    return (s.str.strip() != "") & ~s.str.fullmatch(r"0\d{10}")


def not_iso_date(col):
    s = _s(col)
    return (s.str.strip() != "") & ~s.str.fullmatch(ISO_DATE)


def not_canonical_postcode(col):
    s = _s(col)
    return (s.str.strip() != "") & ~s.str.fullmatch(r"[A-Z]{1,2}\d{1,2}[A-Z]? \d[A-Z]{2}")


def not_boolean(col):
    """Canonical booleans are stored as 1/0, as SQLite does."""
    s = _s(col).str.strip()
    return (s != "") & ~s.isin({"1", "0"})


def not_numeric(col):
    s = _s(col).str.strip()
    return (s != "") & ~s.str.fullmatch(r"-?\d+(\.\d+)?")


def not_in(allowed):
    def rule(col):
        s = _s(col).str.strip()
        return (s != "") & ~s.isin(allowed)
    return rule


# (check name, raw column, warehouse column, rule). A raw column of None means
# the export has no such field at all, so every row fails the check.
CHECKS = {
    "crm": [
        ("missing_id", "customer_id", "customer_id", blank),
        ("duplicate_id", "customer_id", "customer_id", duplicated_nonblank),
        ("email_missing", "email", "email", blank),
        ("email_not_canonical", "email", "email", not_canonical_email),
        ("phone_missing", "phone", "phone", blank),
        ("phone_not_canonical", "phone", "phone", not_canonical_phone),
        ("date_not_iso", "signup_date", "first_seen", not_iso_date),
        ("postcode_not_canonical", "postcode", "postcode", not_canonical_postcode),
        ("consent_not_boolean", "marketing_opt_in", "marketing_opt_in", not_boolean),
    ],
    "bookings": [
        ("missing_id", "booking_ref", "booking_id", blank),
        ("duplicate_id", "booking_ref", "booking_id", duplicated_nonblank),
        ("no_customer_key", None, "customer_id", blank),
        ("date_not_iso", "lesson_date", "lesson_date", not_iso_date),
        ("amount_missing", "amount", "amount_gbp", blank),
        ("amount_not_numeric", "amount", "amount_gbp", not_numeric),
        ("status_not_canonical", "status", "status", not_in(BOOKING_STATUSES)),
    ],
    "tickets": [
        ("missing_id", "ticket_id", "ticket_id", blank),
        ("duplicate_id", "ticket_id", "ticket_id", duplicated_nonblank),
        ("no_customer_key", None, "customer_id", blank),
        ("date_not_iso", "opened_at", "opened_at", not_iso_date),
        ("status_not_canonical", "status", "status", not_in(TICKET_STATUSES)),
        ("category_not_canonical", "category", "category", not_in(TICKET_CATEGORIES)),
        ("priority_missing", "priority", "priority", blank),
    ],
}


def run_checks(df: pd.DataFrame, source: str, stage: str) -> pd.DataFrame:
    """Apply every check for `source` to `df`. stage is 'before' or 'after'."""
    use_raw = stage == "before"
    rows = []
    for name, raw_col, model_col, rule in CHECKS[source]:
        col = raw_col if use_raw else model_col
        failing = len(df) if col is None else int(rule(df[col]).sum())
        rows.append({"source": source, "check": name, "stage": stage,
                     "failing_rows": failing, "total_rows": len(df)})
    rows.append({"source": source, "check": "exact_duplicate_rows", "stage": stage,
                 "failing_rows": int(df.duplicated().sum()), "total_rows": len(df)})
    out = pd.DataFrame(rows)
    out["pct"] = (100 * out["failing_rows"] / out["total_rows"].clip(lower=1)).round(2)
    return out


def profile(df: pd.DataFrame, source: str) -> pd.DataFrame:
    """Row count, nulls and distinct values per column of a raw export."""
    return pd.DataFrame([{
        "source": source, "column": c, "rows": len(df),
        "nulls": int(blank(df[c]).sum()),
        "null_pct": round(100 * blank(df[c]).mean(), 2),
        "distinct": int(_s(df[c]).str.strip().nunique()),
    } for c in df.columns])


def unify(before: pd.DataFrame, after: pd.DataFrame) -> pd.DataFrame:
    rep = pd.concat([before, after], ignore_index=True)
    wide = rep.pivot_table(index=["source", "check"], columns="stage",
                           values="failing_rows", aggfunc="sum").reset_index()
    order = {s: [c[0] for c in CHECKS[s]] + ["exact_duplicate_rows"] for s in CHECKS}
    wide["_o"] = [order[s].index(c) for s, c in zip(wide["source"], wide["check"])]
    wide = wide.sort_values(["source", "_o"]).drop(columns="_o")
    wide.columns.name = None
    totals = rep.groupby(["source", "stage"])["total_rows"].first().unstack()
    wide["rows_before"] = wide["source"].map(totals["before"])
    wide["rows_after"] = wide["source"].map(totals["after"])
    return wide[["source", "check", "before", "after", "rows_before", "rows_after"]]

