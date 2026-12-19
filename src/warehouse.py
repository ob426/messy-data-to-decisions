"""Build the model tables, load them into SQLite and run the business queries."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd

from . import config


def _none(x):
    """Map every flavour of missing (None, NaN, NaT) to None."""
    if x is None:
        return None
    try:
        return None if pd.isna(x) else x
    except (TypeError, ValueError):     # arrays and other non-scalars
        return x


def _records(df: pd.DataFrame, cols: list[str]) -> list[tuple]:
    return [tuple(_none(v) for v in row) for row in df[cols].itertuples(index=False, name=None)]


def split_activity(linked: pd.DataFrame, raw: pd.DataFrame, source: str,
                   required: list[str]) -> tuple[pd.DataFrame, list[tuple]]:
    """Separate loadable rows from rows that go to quarantine (with a reason)."""
    reasons = []
    for rec in linked.to_dict("records"):
        r = []
        if _none(rec["customer_id"]) is None:
            r.append(f"no customer match ({rec['match_method']})")
        r += [f"unparseable {c}" for c in required if _none(rec[c]) is None]
        reasons.append("; ".join(r))
    linked = linked.assign(_reason=reasons)
    bad = linked[linked["_reason"] != ""]
    quarantine = [(source, int(rec["source_row"]), rec["_reason"],
                   json.dumps(raw.iloc[int(rec["source_row"])].to_dict()))
                  for rec in bad.to_dict("records")]
    return linked[linked["_reason"] == ""].drop(columns="_reason"), quarantine


def prepare_bookings(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["booking_id"] = [b if _none(b) else f"NOREF-{r}" for b, r in zip(out["booking_ref"], out["source_row"])]
    out["lesson_date"] = out["lesson_date"].map(lambda d: d.isoformat())
    return out


def prepare_tickets(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    fmt = lambda d: d.strftime("%Y-%m-%d %H:%M:%S") if _none(d) is not None else None  # noqa: E731
    out["opened_at"] = out["opened_at"].map(fmt)
    out["closed_at"] = out["closed_at"].map(fmt)
    return out


def load(db_path: Path, customers: pd.DataFrame, lineage: pd.DataFrame,
         bookings: pd.DataFrame, tickets: pd.DataFrame, quarantine: list[tuple],
         review: pd.DataFrame, dq: pd.DataFrame | None = None) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    try:
        con.executescript((config.SQL_DIR / "schema.sql").read_text())
        cust = customers.copy()
        cust["first_seen"] = cust["first_seen"].map(lambda d: d.isoformat() if _none(d) else None)
        cust["marketing_opt_in"] = cust["marketing_opt_in"].map(lambda b: None if _none(b) is None else int(b))
        con.executemany("INSERT INTO customer VALUES (?,?,?,?,?,?,?,?,?)", _records(cust, [
            "customer_id", "full_name", "email", "phone", "postcode", "first_seen",
            "marketing_opt_in", "crm_ids", "n_source_records"]))
        con.executemany("INSERT INTO source_record VALUES (?,?,?,?,?)", _records(lineage, [
            "source", "source_row", "source_id", "customer_id", "match_method"]))
        con.executemany("INSERT INTO booking VALUES (?,?,?,?,?,?,?)", _records(bookings, [
            "booking_id", "customer_id", "lesson_type", "lesson_date", "amount_gbp", "status",
            "source_row"]))
        con.executemany("INSERT INTO ticket VALUES (?,?,?,?,?,?,?,?,?)", _records(tickets, [
            "ticket_id", "customer_id", "opened_at", "closed_at", "category", "priority",
            "status", "subject", "source_row"]))
        con.executemany("INSERT INTO quarantine VALUES (?,?,?,?)", quarantine)
        con.executemany("INSERT INTO review_queue VALUES (?,?,?,?,?,?,?)", _records(review, [
            "pair_id", "left_source_row", "right_source_row", "left_customer_id",
            "right_customer_id", "score", "reason"]))
        if dq is not None:
            write_dq(con, dq)
        con.commit()
    finally:
        con.close()


def write_dq(con: sqlite3.Connection, dq: pd.DataFrame) -> None:
    con.execute("DELETE FROM dq_check")
    con.executemany("INSERT INTO dq_check VALUES (?,?,?,?)",
                    _records(dq, ["source", "check", "before", "after"]))


def read_table(db_path: Path, table: str) -> pd.DataFrame:
    with sqlite3.connect(db_path) as con:
        return pd.read_sql_query(f"SELECT * FROM {table}", con)


def query_params() -> dict:
    return {"as_of": config.AS_OF.isoformat(), "churn_days": config.CHURN_DAYS,
            "lost_days": config.LOST_DAYS}


def run_query(con: sqlite3.Connection, path: Path, params: dict | None = None) -> pd.DataFrame:
    return pd.read_sql_query(path.read_text(), con, params=params or query_params())


def run_all_queries(db_path: Path, out_dir: Path | None = None) -> dict[str, pd.DataFrame]:
    results = {}
    with sqlite3.connect(db_path) as con:
        for path in sorted(config.QUERY_DIR.glob("*.sql")):
            df = run_query(con, path)
            results[path.stem] = df
            if out_dir is not None:
                out_dir.mkdir(parents=True, exist_ok=True)
                df.to_csv(out_dir / f"{path.stem}.csv", index=False)
    return results
