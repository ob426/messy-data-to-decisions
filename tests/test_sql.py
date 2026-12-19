"""Business queries on a tiny, hand-built fixture database with known answers."""
import sqlite3

import pandas as pd
import pytest

from src import config, warehouse

PARAMS = {"as_of": "2026-11-30", "churn_days": 60, "lost_days": 180}


@pytest.fixture()
def db(tmp_path):
    con = sqlite3.connect(tmp_path / "fixture.db")
    con.executescript((config.SQL_DIR / "schema.sql").read_text())
    con.executemany("INSERT INTO customer VALUES (?,?,?,?,?,?,?,?,?)", [
        ("CUS-00001", "Ada Active", "ada@example.com", "07700900001", "EX1 1AA", "2026-01-01", 1, "C1", 1),
        ("CUS-00002", "Lapsed Lee", "lee@example.com", "07700900002", "EX2 2BB", "2026-01-01", 0, "C2", 2),
        ("CUS-00003", "Long-gone Lou", "lou@example.com", "07700900003", "EX3 3CC", "2025-01-01", None, None, 1),
    ])
    bookings = [
        # Ada: Jan and Feb 2026, plus a lesson booked ahead -> active, not at risk.
        ("B1", "CUS-00001", "Group lesson", "2026-01-05", 15.0, "completed"),
        ("B2", "CUS-00001", "Group lesson", "2026-02-02", 15.0, "completed"),
        ("B3", "CUS-00001", "Group lesson", "2026-12-07", 15.0, "scheduled"),
        # Lee: weekly in Jan 2026, last lesson 2026-08-31 (91 days before as_of) -> at risk.
        ("B4", "CUS-00002", "Private lesson", "2026-01-12", 34.0, "completed"),
        ("B5", "CUS-00002", "Private lesson", "2026-01-19", 34.0, "completed"),
        ("B6", "CUS-00002", "Private lesson", "2026-08-31", 34.0, "completed"),
        ("B7", "CUS-00002", "Private lesson", "2026-09-07", 34.0, "cancelled"),
        # Lou: last lesson over a year ago -> lost, not "at risk".
        ("B8", "CUS-00003", "Group lesson", "2025-01-06", 14.0, "completed"),
        ("B9", "CUS-00003", "Group lesson", "2025-01-13", 14.0, "completed"),
    ]
    con.executemany("INSERT INTO booking VALUES (?,?,?,?,?,?,?)", [b + (i,) for i, b in enumerate(bookings)])
    con.executemany("INSERT INTO ticket VALUES (?,?,?,?,?,?,?,?,?)", [
        ("T1", "CUS-00002", "2026-01-20 10:00:00", None, "billing", "high", "open", "Charged twice", 0),
        ("T2", "CUS-00001", "2026-01-06 09:00:00", "2026-01-08 09:00:00", "facilities", "low", "resolved", "Cold pool", 1),
    ])
    con.commit()
    yield con
    con.close()


def q(con, name):
    return warehouse.run_query(con, config.QUERY_DIR / f"{name}.sql", PARAMS)


def test_lifetime_value(db):
    df = q(db, "01_customer_lifetime_value")
    assert df["customer_id"].tolist() == ["CUS-00002", "CUS-00001", "CUS-00003"]
    assert df["lifetime_value_gbp"].tolist() == [102.0, 30.0, 28.0]   # cancelled and scheduled excluded
    assert df["cumulative_revenue_pct"].iloc[-1] == 100.0
    assert df["value_rank"].tolist() == [1, 2, 3]


def test_churn_risk_flags_only_the_lapsed_customer_with_a_reason(db):
    df = q(db, "02_churn_risk")
    assert df["customer_id"].tolist() == ["CUS-00002"]
    row = df.iloc[0]
    assert row["days_since_last_lesson"] == 91
    assert row["open_tickets"] == 1
    assert row["reason"] == "No lesson for 91 days (usually every 116 days); 1 unresolved ticket(s): billing"


def test_churn_window_is_parameterised(db):
    df = warehouse.run_query(db, config.QUERY_DIR / "02_churn_risk.sql", {**PARAMS, "churn_days": 100})
    assert df.empty


def test_cohort_retention(db):
    df = q(db, "04_cohort_retention").set_index(["cohort", "month_number"])
    assert df.loc[("2026-01", 0), "cohort_size"] == 2
    assert df.loc[("2026-01", 1), "retention_pct"] == 50.0     # only Ada in February
    assert df.loc[("2026-01", 7), "retention_pct"] == 50.0     # Lee back in August
    assert df.loc[("2025-01", 0), "retention_pct"] == 100.0
    assert ("2025-01", 1) not in df.index


def test_tickets_vs_repeat_bookings(db):
    df = q(db, "03_tickets_vs_repeat_bookings").set_index(["lens", "customer_group"])
    assert df.loc[("ticket_volume", "0 tickets"), "customers"] == 1
    assert df.loc[("ticket_volume", "1 ticket"), "customers"] == 2
    # Ada rebooked within 30 days of her quickly closed ticket; Lee did not rebook after his open one.
    assert df.loc[("first_ticket_speed", "closed within 7 days"), "rebooked_within_30d_pct"] == 100.0
    assert df.loc[("first_ticket_speed", "still open"), "rebooked_within_30d_pct"] == 0.0


def test_top_unresolved_issues(db):
    df = q(db, "05_top_unresolved_issues")
    assert df["category"].tolist() == ["billing"]
    row = df.iloc[0]
    assert row["open_tickets"] == 1 and row["high_priority"] == 1
    assert row["value_of_affected_customers_gbp"] == 102.0
    assert row["oldest_open_ticket"] == "Charged twice (313 days)"


def test_schema_rejects_bad_data(db):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO booking VALUES ('X', 'CUS-00001', 'Group lesson', '2026-01-01', 15, 'done', 0)")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO booking VALUES ('B1', 'CUS-00001', 'Group lesson', '2026-01-01', 15, 'completed', 0)")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO ticket VALUES ('T9', 'CUS-00001', '2026-02-01 00:00:00', '2026-01-01 00:00:00', "
                   "'billing', 'low', 'resolved', 'x', 0)")
    with pytest.raises(sqlite3.IntegrityError):    # foreign key to customer
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("INSERT INTO booking VALUES ('B99', 'CUS-09999', 'Group lesson', '2026-01-01', 15, 'completed', 0)")


def test_pipeline_outputs_exist_and_agree():
    """Smoke test on the committed run: results are internally consistent."""
    summary = config.RESULTS_DIR / "run_summary.json"
    if not summary.exists():
        pytest.skip("run scripts/run_pipeline.py first")
    clv = pd.read_csv(config.RESULTS_DIR / "01_customer_lifetime_value.csv")
    churn = pd.read_csv(config.RESULTS_DIR / "02_churn_risk.csv")
    assert clv["customer_id"].is_unique
    assert set(churn["customer_id"]) <= set(clv["customer_id"])
    assert (churn["days_since_last_lesson"] >= config.CHURN_DAYS).all()
