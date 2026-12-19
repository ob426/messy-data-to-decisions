"""Entity resolution: which CRM rows are the same real customer?

Four transparent steps, each easy to explain to a non-technical owner:

1. Blocking   - only compare records that share something (an e-mail, a
                phone number, or a name/postcode-district key). This cuts the
                comparisons from every pair to a small candidate set.
2. Scoring    - a weighted score in [0, 1] from three signals:
                  e-mail   exact match after normalisation   (weight 0.35)
                  phone    exact match after normalisation   (weight 0.25)
                  name     difflib similarity of the names   (weight 0.40,
                           credited only above a 0.60 floor)
                A signal missing on either side earns half credit: we do not
                know, so it neither helps nor condemns the pair.
3. Deciding   - score >= MATCH_THRESHOLD merges automatically; scores in
                [REVIEW_LOWER, MATCH_THRESHOLD) go to a human review queue with
                the reasons spelt out; anything lower is kept apart.
4. Clustering - automatic matches are joined transitively (union-find) and
                each cluster becomes one golden customer record.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from difflib import SequenceMatcher
from itertools import combinations

import pandas as pd

from . import config


def _v(x):
    """Treat NaN/None/'' as missing."""
    if x is None:
        return None
    if isinstance(x, float) and pd.isna(x):
        return None
    return x if x != "" else None


# ---------------------------------------------------------------- blocking
def blocking_keys(rec: dict) -> set[str]:
    keys = set()
    if _v(rec.get("email")):
        keys.add("email:" + rec["email"])
    if _v(rec.get("phone")):
        keys.add("phone:" + rec["phone"])
    nk, pc = _v(rec.get("name_key")), _v(rec.get("postcode"))
    if nk:
        parts = nk.split()
        district = pc.split()[0] if pc else ""
        keys.add(f"last4+district:{parts[-1][:4]}|{district}")
        keys.add(f"first+district:{parts[0]}|{district}")
    return keys


def candidate_pairs(records: pd.DataFrame, max_block: int = 60) -> set[tuple[int, int]]:
    """Index pairs (i < j) that share at least one blocking key."""
    blocks: dict[str, list[int]] = defaultdict(list)
    for i, rec in enumerate(records.to_dict("records")):
        for k in blocking_keys(rec):
            blocks[k].append(i)
    pairs = set()
    for members in blocks.values():
        if 1 < len(members) <= max_block:
            pairs.update(combinations(sorted(members), 2))
    return pairs


# ---------------------------------------------------------------- scoring
def name_similarity(a: str | None, b: str | None) -> float | None:
    if not _v(a) or not _v(b):
        return None
    return round(SequenceMatcher(None, a, b).ratio(), 3)


def name_credit(sim: float | None, floor: float = config.NAME_FLOOR) -> float | None:
    """Map raw similarity to credit: <= floor -> 0, 1.0 -> 1, linear in between.

    difflib gives unrelated names a similarity of roughly 0.4-0.6, so raw
    similarity would hand out credit to strangers. The floor removes that.
    """
    if sim is None:
        return None
    return round(max(0.0, (sim - floor) / (1 - floor)), 4)


def score_pair(a: dict, b: dict, weights: dict = config.WEIGHTS,
               missing_credit: float = config.MISSING_CREDIT) -> tuple[float, dict]:
    """Score two records and return (score, evidence)."""
    ev = {}
    for f in ("email", "phone"):
        x, y = _v(a.get(f)), _v(b.get(f))
        ev[f] = None if (x is None or y is None) else float(x == y)
    ev["name"] = name_similarity(a.get("name_key"), b.get("name_key"))
    credit = {"email": ev["email"], "phone": ev["phone"], "name": name_credit(ev["name"])}
    score = sum(weights[f] * (missing_credit if credit[f] is None else credit[f]) for f in weights)
    return round(score, 4), ev


def classify(score: float, upper: float = config.MATCH_THRESHOLD,
             lower: float = config.REVIEW_LOWER) -> str:
    if score >= upper:
        return "match"
    if score >= lower:
        return "review"
    return "non_match"


def explain(ev: dict) -> str:
    """Human-readable reason string for the review queue."""
    bits = []
    for f in ("email", "phone"):
        bits.append(f"{f} {'missing' if ev[f] is None else ('same' if ev[f] else 'different')}")
    bits.append("name missing" if ev["name"] is None else f"name similarity {ev['name']:.2f}")
    return "; ".join(bits)


def score_candidates(records: pd.DataFrame, pairs) -> pd.DataFrame:
    recs = records.to_dict("records")
    rows = []
    for i, j in sorted(pairs):
        s, ev = score_pair(recs[i], recs[j])
        rows.append({"i": i, "j": j, "score": s, "email_agree": ev["email"],
                     "phone_agree": ev["phone"], "name_sim": ev["name"],
                     "decision": classify(s), "reason": explain(ev)})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- clustering
def cluster(n: int, matched_pairs) -> list[int]:
    """Union-find: returns a cluster label (the root index) for every record."""
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, j in matched_pairs:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[max(ri, rj)] = min(ri, rj)
    return [find(i) for i in range(n)]


def _mode(values, prefer=None):
    vals = [v for v in values if _v(v) is not None]
    if not vals:
        return None
    counts = Counter(vals)
    best = max(counts.values())
    tied = [v for v in vals if counts[v] == best]
    if prefer:
        tied.sort(key=prefer, reverse=True)
    return tied[0]


def golden_records(crm: pd.DataFrame, labels: list[int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Collapse each cluster to one customer row (simple, stated survivorship rules).

    name     most common spelling; ties go to the longest (usually the formal name)
    email    most common; ties go to the most recently signed-up record
    phone    most common; ties prefer a mobile (07...)
    consent  most recent non-null answer wins
    """
    df = crm.copy()
    df["cluster"] = labels
    df = df.sort_values(["signup_date", "source_row"], na_position="last")
    order = list(dict.fromkeys(df["cluster"]))          # first-seen order -> stable keys
    key_of = {c: f"CUS-{n + 1:05d}" for n, c in enumerate(order)}
    rows = []
    for c in order:
        g = df[df["cluster"] == c]
        g_recent = g.iloc[::-1]
        consent = [v for v in g_recent["marketing_opt_in"] if _v(v) is not None]
        rows.append({
            "customer_id": key_of[c],
            "full_name": _mode(g["full_name"], prefer=len),
            "email": _mode(g_recent["email"]),
            "phone": _mode(g["phone"], prefer=lambda p: p.startswith("07")),
            "postcode": _mode(g["postcode"]),
            "first_seen": g["signup_date"].dropna().min(),
            "marketing_opt_in": bool(consent[0]) if consent else None,
            "crm_ids": ";".join(sorted({x for x in g["source_id"] if _v(x)})) or None,
            "n_source_records": len(g),
        })
    crm_map = pd.DataFrame({
        "source": "crm",
        "source_row": crm["source_row"].to_numpy(),
        "source_id": crm["source_id"].to_numpy(),
        "customer_id": [key_of[c] for c in labels],
        "match_method": ["entity_resolution"] * len(crm),
    })
    return pd.DataFrame(rows), crm_map


# ---------------------------------------------------------------- linking activity
def build_index(crm: pd.DataFrame, crm_map: pd.DataFrame) -> dict[str, dict[str, set]]:
    idx = {"email": defaultdict(set), "phone": defaultdict(set), "name_key": defaultdict(set)}
    for rec, cid in zip(crm.to_dict("records"), crm_map["customer_id"]):
        for f in idx:
            if _v(rec.get(f)):
                idx[f][rec[f]].add(cid)
    return idx


def link_activity(df: pd.DataFrame, idx) -> pd.DataFrame:
    """Attach a golden customer_id to each booking/ticket row.

    Tries e-mail, then phone, then exact (nickname-normalised) name. A key that
    points at more than one customer - for example a household landline - is
    ambiguous and is skipped rather than guessed.
    """
    out_id, out_method = [], []
    for rec in df.to_dict("records"):
        found, method = None, "unmatched"
        for f in ("email", "phone", "name_key"):
            v = _v(rec.get(f))
            if v is None or v not in idx[f]:
                continue
            hits = idx[f][v]
            if len(hits) == 1:
                found, method = next(iter(hits)), f
                break
            method = f"ambiguous_{f}"
        out_id.append(found)
        out_method.append(method)
    res = df.copy()
    res["customer_id"] = out_id
    res["match_method"] = out_method
    return res


def resolve(crm: pd.DataFrame, upper: float = config.MATCH_THRESHOLD) -> dict:
    """Run blocking -> scoring -> clustering -> golden records for the CRM."""
    pairs = candidate_pairs(crm)
    scored = score_candidates(crm, pairs)
    matched = scored.loc[scored["score"] >= upper, ["i", "j"]].itertuples(index=False)
    labels = cluster(len(crm), matched)
    customers, crm_map = golden_records(crm, labels)
    return {"pairs": pairs, "scored": scored, "labels": labels,
            "customers": customers, "crm_map": crm_map}
