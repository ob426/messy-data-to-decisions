"""Data-quality checks: the same rule must give the right counts before and after."""
import pandas as pd

from src import quality


def raw_crm():
    return pd.DataFrame({
        "customer_id": ["C1", "", "C1", "C3"],
        "full_name": ["A", "B", "C", "D"],
        "email": ["a@example.com", "B@Example.com", "", "d@example"],
        "phone": ["07700900001", "+44 7700 900002", "", "07700900004"],
        "postcode": ["EX4 4QJ", "ex44qj", "EX1 1AA", "EX2 2BB"],
        "signup_date": ["2025-01-02", "02/01/2025", "2025-01-03", "Jan 05, 2025"],
        "marketing_opt_in": ["1", "yes", "", "0"],
    })


def counts(df, source, stage):
    rep = quality.run_checks(df, source, stage)
    return dict(zip(rep["check"], rep["failing_rows"]))


def test_raw_crm_violations_are_counted():
    c = counts(raw_crm(), "crm", "before")
    assert c["missing_id"] == 1
    assert c["duplicate_id"] == 2                  # both rows sharing C1
    assert c["email_missing"] == 1
    assert c["email_not_canonical"] == 2           # upper case, and no top-level domain
    assert c["phone_not_canonical"] == 1
    assert c["date_not_iso"] == 2
    assert c["postcode_not_canonical"] == 1
    assert c["consent_not_boolean"] == 1           # "yes"; blank counts as missing, not invalid
    assert c["exact_duplicate_rows"] == 0


def test_clean_model_table_passes():
    model = pd.DataFrame({
        "customer_id": ["CUS-00001", "CUS-00002"], "email": ["a@example.com", None],
        "phone": ["07700900001", "07700900002"], "first_seen": ["2025-01-02", "2025-01-03"],
        "postcode": ["EX4 4QJ", "EX1 1AA"], "marketing_opt_in": [1.0, 0.0],   # floats as pandas reads them
    })
    c = counts(model, "crm", "after")
    assert c["email_missing"] == 1
    assert sum(v for k, v in c.items() if k != "email_missing") == 0


def test_bookings_without_a_customer_key_all_fail_before():
    raw = pd.DataFrame({"booking_ref": ["BK-1", "BK-1"], "lesson_date": ["2025-01-01", "1/1/25"],
                        "amount": ["£15", "15.00"], "status": ["Done", "completed"]})
    c = counts(raw, "bookings", "before")
    assert c["no_customer_key"] == 2
    assert c["duplicate_id"] == 2 and c["exact_duplicate_rows"] == 0
    assert c["amount_not_numeric"] == 1 and c["status_not_canonical"] == 1 and c["date_not_iso"] == 1


def test_unify_and_profile():
    before = quality.run_checks(raw_crm(), "crm", "before")
    after = before.assign(stage="after", failing_rows=0)
    wide = quality.unify(before, after)
    assert list(wide.columns) == ["source", "check", "before", "after", "rows_before", "rows_after"]
    assert wide["after"].sum() == 0 and wide["before"].sum() == before["failing_rows"].sum()
    prof = quality.profile(raw_crm(), "crm")
    assert prof.set_index("column").loc["email", "nulls"] == 1
    assert (prof["rows"] == 4).all()
