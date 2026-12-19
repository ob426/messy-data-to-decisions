"""Entity resolution: scoring, the review band, clustering, linking and metrics."""
import pandas as pd
import pytest

from src import config, evaluate, resolve
from src.clean import name_key


def rec(name, email=None, phone=None, postcode="EX4 4QJ"):
    return {"full_name": name, "name_key": name_key(name), "email": email,
            "phone": phone, "postcode": postcode}


def test_identical_records_score_one():
    a = rec("Jane Smith", "jane@example.com", "07700900001")
    score, ev = resolve.score_pair(a, dict(a))
    assert score == 1.0
    assert ev == {"email": 1.0, "phone": 1.0, "name": 1.0}


def test_nickname_with_same_email_is_an_automatic_match():
    a = rec("Elizabeth Smith", "liz@example.com", "07700900001")
    b = rec("Liz Smith", "liz@example.com", None)
    score, _ = resolve.score_pair(a, b)
    assert resolve.classify(score) == "match"


def test_household_members_are_not_merged():
    # Same surname, postcode and landline but different people.
    a = rec("James Patel", "james.p@example.com", "01632960001")
    b = rec("Priya Patel", "priya.p@example.com", "01632960001")
    score, ev = resolve.score_pair(a, b)
    assert ev["phone"] == 1.0 and ev["email"] == 0.0
    assert resolve.classify(score) == "non_match"


def test_uncertain_pair_goes_to_review():
    # Same phone and name, but a different e-mail: probably the same person, not certain.
    a = rec("Thomas Hughes", "tom.h@example.com", "07700900002")
    b = rec("Tom Hughs", "thughes@example.org", "07700900002")
    score, _ = resolve.score_pair(a, b)
    assert config.REVIEW_LOWER <= score < config.MATCH_THRESHOLD
    assert resolve.classify(score) == "review"


def test_missing_fields_get_half_credit():
    a = rec("Jane Smith", None, "07700900001")
    b = rec("Jane Smith", "jane@example.com", "07700900001")
    score, ev = resolve.score_pair(a, b)
    assert ev["email"] is None
    w = config.WEIGHTS
    assert score == pytest.approx(w["email"] * config.MISSING_CREDIT + w["phone"] + w["name"])


@pytest.mark.parametrize("score,expected", [
    (config.MATCH_THRESHOLD, "match"), (config.MATCH_THRESHOLD - 0.001, "review"),
    (config.REVIEW_LOWER, "review"), (config.REVIEW_LOWER - 0.001, "non_match"), (1.0, "match"),
])
def test_band_boundaries(score, expected):
    assert resolve.classify(score) == expected


def test_name_credit_floor():
    assert resolve.name_credit(config.NAME_FLOOR) == 0
    assert resolve.name_credit(0.3) == 0
    assert resolve.name_credit(1.0) == 1
    assert resolve.name_credit(None) is None


def test_explanation_is_readable():
    _, ev = resolve.score_pair(rec("Jane Smith", "a@example.com"), rec("Jane Smyth", "b@example.com"))
    assert resolve.explain(ev).startswith("email different; phone missing; name similarity 0.")


def test_blocking_only_pairs_records_that_share_something():
    df = pd.DataFrame([
        rec("Jane Smith", "jane@example.com", "07700900001"),
        rec("J Smith", None, "07700900001", postcode="EX1 1AA"),        # shares phone
        rec("Omar Khan", "omar@example.com", "07700900999", postcode="EX9 9ZZ"),
    ])
    assert resolve.candidate_pairs(df) == {(0, 1)}


def test_clustering_is_transitive():
    assert resolve.cluster(5, [(0, 1), (1, 2), (3, 4)]) == [0, 0, 0, 3, 3]


def test_linking_skips_ambiguous_keys():
    crm = pd.DataFrame([rec("James Patel", "j@example.com", "01632960001"),
                        rec("Priya Patel", "p@example.com", "01632960001")])
    crm_map = pd.DataFrame({"customer_id": ["CUS-00001", "CUS-00002"]})
    idx = resolve.build_index(crm, crm_map)
    activity = pd.DataFrame([
        {"email": "p@example.com", "phone": None, "name_key": None},
        {"email": None, "phone": "01632960001", "name_key": None},          # shared landline
        {"email": None, "phone": "01632960001", "name_key": "james patel"},
    ])
    out = resolve.link_activity(activity, idx)
    assert out["customer_id"].tolist()[0] == "CUS-00002"
    assert pd.isna(out["customer_id"].iloc[1]) and out["match_method"].iloc[1] == "ambiguous_phone"
    assert out["customer_id"].iloc[2] == "CUS-00001" and out["match_method"].iloc[2] == "name_key"


def test_pairwise_metrics():
    truth = ["a", "a", "a", "b", "b"]          # true pairs: 01 02 12 34
    pred = [0, 0, 2, 3, 3]                     # predicted pairs: 01 34
    m = evaluate.pairwise_metrics(pred, truth)
    assert (m["tp"], m["fp"], m["fn"]) == (2, 0, 2)
    assert m["precision"] == 1.0 and m["recall"] == 0.5
    assert m["f1"] == pytest.approx(2 / 3, abs=1e-4)
