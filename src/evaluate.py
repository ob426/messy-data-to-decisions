"""Score entity resolution and record linkage against the hidden ground truth.

This is the only module that reads data/ground_truth/. Keeping it separate
makes the point that the pipeline itself never sees the answers.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations

import numpy as np
import pandas as pd

from . import config
from .resolve import cluster


def load_truth() -> pd.DataFrame:
    return pd.read_csv(config.TRUTH_FILE, dtype={"entity_id": str}, keep_default_na=False)


def truth_for(source: str, rows, truth: pd.DataFrame) -> list[str]:
    t = truth[truth["source"] == source].set_index("source_row")["entity_id"]
    return [t.loc[r] for r in rows]


def pair_set(labels) -> set[tuple[int, int]]:
    groups = defaultdict(list)
    for i, lab in enumerate(labels):
        if lab not in ("", None):
            groups[lab].append(i)
    return {p for members in groups.values() for p in combinations(sorted(members), 2)}


def pairwise_metrics(pred_labels, true_labels) -> dict:
    pred, true = pair_set(pred_labels), pair_set(true_labels)
    tp = len(pred & true)
    precision = tp / len(pred) if pred else 1.0
    recall = tp / len(true) if true else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"true_pairs": len(true), "predicted_pairs": len(pred), "tp": tp,
            "fp": len(pred) - tp, "fn": len(true) - tp,
            "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4)}


def threshold_sweep(n: int, scored: pd.DataFrame, true_labels,
                    thresholds=None) -> pd.DataFrame:
    thresholds = thresholds if thresholds is not None else np.round(np.arange(0.40, 1.001, 0.05), 2)
    rows = []
    for t in thresholds:
        matched = scored.loc[scored["score"] >= t - 1e-9, ["i", "j"]].itertuples(index=False)
        m = pairwise_metrics(cluster(n, matched), true_labels)
        rows.append({"threshold": float(t), **m})
    return pd.DataFrame(rows)


def review_band_stats(scored: pd.DataFrame, true_labels, n: int) -> dict:
    """What is in the human-review band, and what would perfect review add?"""
    same = scored.apply(lambda r: true_labels[r.i] == true_labels[r.j] and true_labels[r.i] != "", axis=1)
    band = scored["decision"] == "review"
    auto = scored["decision"] == "match"
    auto_only = pairwise_metrics(cluster(n, scored.loc[auto, ["i", "j"]].itertuples(index=False)), true_labels)
    with_review = scored.loc[auto | (band & same), ["i", "j"]].itertuples(index=False)
    reviewed = pairwise_metrics(cluster(n, with_review), true_labels)
    return {
        "pairs_in_review_band": int(band.sum()),
        "true_matches_in_band": int((band & same).sum()),
        "share_true_in_band": round(float((band & same).sum() / band.sum()), 3) if band.any() else None,
        "true_match_rate_above_band": round(float((auto & same).sum() / auto.sum()), 3) if auto.any() else None,
        "true_match_rate_below_band": round(float(((~auto & ~band) & same).sum() / (~auto & ~band).sum()), 3),
        "f1_auto_only": auto_only["f1"],
        "f1_if_band_reviewed": reviewed["f1"],
        "recall_if_band_reviewed": reviewed["recall"],
        "precision_if_band_reviewed": reviewed["precision"],
    }


def blocking_stats(n: int, pairs, true_labels) -> dict:
    true = pair_set(true_labels)
    all_pairs = n * (n - 1) // 2
    return {"all_possible_pairs": all_pairs, "candidate_pairs": len(pairs),
            "reduction": round(1 - len(pairs) / all_pairs, 4),
            "blocking_recall": round(len(true & set(pairs)) / len(true), 4)}


def linkage_accuracy(linked: pd.DataFrame, crm_map: pd.DataFrame, crm_truth,
                     source: str, truth: pd.DataFrame) -> dict:
    """Is each booking/ticket attached to the right person (or correctly left as an orphan)?

    A golden customer "is" whichever real person contributed most of its CRM rows.
    """
    owner = {}
    for cid, g in pd.DataFrame({"cid": crm_map["customer_id"], "t": crm_truth}).groupby("cid"):
        owner[cid] = Counter(g["t"]).most_common(1)[0][0]
    true_ent = truth_for(source, linked["source_row"], truth)
    crm_entities = set(crm_truth)
    correct = linked_ok = orphan_ok = 0
    true_orphans = sum(1 for e in true_ent if e not in crm_entities)
    for cid, ent in zip(linked["customer_id"], true_ent):
        is_orphan = ent not in crm_entities
        if cid is None or (isinstance(cid, float) and pd.isna(cid)):
            if is_orphan:
                correct += 1
                orphan_ok += 1
        elif owner.get(cid) == ent:
            correct += 1
            linked_ok += 1
    n_linked = int(linked["customer_id"].notna().sum())
    return {"rows": len(linked), "linked": n_linked, "unlinked": len(linked) - n_linked,
            "true_orphans": true_orphans, "orphans_correctly_left_unlinked": orphan_ok,
            "link_precision": round(linked_ok / n_linked, 4) if n_linked else None,
            "accuracy": round(correct / len(linked), 4)}
