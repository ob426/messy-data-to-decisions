"""End-to-end pipeline: raw exports -> quality report -> clean -> resolve -> warehouse -> answers."""
from __future__ import annotations

import json
import sqlite3
import time

import pandas as pd

from . import clean, config, evaluate, quality, resolve, warehouse
from .generate import generate


def read_raw() -> dict[str, pd.DataFrame]:
    return {k: pd.read_csv(p, dtype=str, keep_default_na=False) for k, p in config.RAW_FILES.items()}


def log(msg: str) -> None:
    print(f"  - {msg}")


def run(regenerate: bool = False, figures: bool = True, dashboard: bool = True) -> dict:
    t0 = time.perf_counter()
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    if regenerate or not all(p.exists() for p in config.RAW_FILES.values()):
        print("[0/6] Generating synthetic source exports")
        log(str(generate()))

    # 1. Validate the raw exports -------------------------------------------
    print("[1/6] Validating raw exports")
    raw = read_raw()
    prof = pd.concat([quality.profile(df, s) for s, df in raw.items()], ignore_index=True)
    prof.to_csv(config.RESULTS_DIR / "dq_profile.csv", index=False)
    before = pd.concat([quality.run_checks(df, s, "before") for s, df in raw.items()], ignore_index=True)
    for s, df in raw.items():
        log(f"{s}: {len(df):,} rows, {int(before.query('source == @s')['failing_rows'].sum()):,} rule violations")

    # 2. Clean and standardise ------------------------------------------------
    print("[2/6] Cleaning and standardising")
    crm = clean.clean_crm(raw["crm"])
    bookings = clean.clean_bookings(raw["bookings"])
    tickets = clean.clean_tickets(raw["tickets"])
    log(f"exact duplicate rows removed: crm {len(raw['crm']) - len(crm)}, "
        f"bookings {len(raw['bookings']) - len(bookings)}, tickets {len(raw['tickets']) - len(tickets)}")

    # 3. Entity resolution ----------------------------------------------------
    print("[3/6] Resolving customers across records")
    res = resolve.resolve(crm)
    customers, crm_map = res["customers"], res["crm_map"]
    scored = res["scored"]
    labels = res["labels"]
    key_of_row = dict(zip(range(len(crm)), crm_map["customer_id"]))
    band = scored[scored["decision"] == "review"].copy()
    band["left_customer_id"] = band["i"].map(key_of_row)
    band["right_customer_id"] = band["j"].map(key_of_row)
    band = band[band["left_customer_id"] != band["right_customer_id"]]     # already merged via another link
    review = band.assign(
        left_source_row=band["i"].map(crm["source_row"]),
        right_source_row=band["j"].map(crm["source_row"]),
        left_name=band["i"].map(crm["full_name"]), right_name=band["j"].map(crm["full_name"]),
    ).sort_values("score", ascending=False).reset_index(drop=True)
    review["pair_id"] = range(1, len(review) + 1)
    review[["pair_id", "score", "left_source_row", "left_name", "left_customer_id",
            "right_source_row", "right_name", "right_customer_id", "reason"]].to_csv(
        config.RESULTS_DIR / "review_queue.csv", index=False)
    log(f"{len(crm)} CRM rows -> {len(customers)} customers; {len(review)} pairs for human review")

    # Link bookings and tickets to the golden customers.
    idx = resolve.build_index(crm, crm_map)
    b_linked = resolve.link_activity(bookings, idx)
    t_linked = resolve.link_activity(tickets, idx)

    # Evaluate against the hidden ground truth (only this step reads it).
    truth = evaluate.load_truth()
    crm_truth = evaluate.truth_for("crm", crm["source_row"], truth)
    sweep = evaluate.threshold_sweep(len(crm), scored, crm_truth)
    sweep.to_csv(config.RESULTS_DIR / "er_threshold_sweep.csv", index=False)
    metrics = {
        "thresholds": {"auto_match": config.MATCH_THRESHOLD, "review_lower": config.REVIEW_LOWER,
                       "weights": config.WEIGHTS, "name_floor": config.NAME_FLOOR},
        "records": {"crm_rows_raw": len(raw["crm"]), "crm_rows_after_exact_dedup": len(crm),
                    "true_customers": len(set(crm_truth)), "resolved_customers": len(customers)},
        "blocking": evaluate.blocking_stats(len(crm), res["pairs"], crm_truth),
        "at_auto_threshold": evaluate.pairwise_metrics(labels, crm_truth),
        "review_band": evaluate.review_band_stats(scored, crm_truth, len(crm)),
        "best_f1_in_sweep": sweep.loc[sweep["f1"].idxmax()].to_dict(),
        "linkage": {
            "bookings": evaluate.linkage_accuracy(b_linked, crm_map, crm_truth, "bookings", truth),
            "tickets": evaluate.linkage_accuracy(t_linked, crm_map, crm_truth, "tickets", truth),
        },
        "link_methods": {"bookings": b_linked["match_method"].value_counts().to_dict(),
                         "tickets": t_linked["match_method"].value_counts().to_dict()},
    }
    m = metrics["at_auto_threshold"]
    log(f"pairwise precision {m['precision']:.3f}, recall {m['recall']:.3f}, F1 {m['f1']:.3f}")

    # 4. Build and load the warehouse ------------------------------------------
    print("[4/6] Loading the SQLite warehouse")
    b_ok, b_q = warehouse.split_activity(b_linked, raw["bookings"], "bookings",
                                         ["lesson_date", "status", "lesson_type"])
    t_ok, t_q = warehouse.split_activity(t_linked, raw["tickets"], "tickets", ["opened_at", "status"])
    b_ok, t_ok = warehouse.prepare_bookings(b_ok), warehouse.prepare_tickets(t_ok)
    lineage = pd.concat([
        crm_map,
        pd.DataFrame({"source": "bookings", "source_row": b_linked["source_row"],
                      "source_id": b_linked["booking_ref"], "customer_id": b_linked["customer_id"],
                      "match_method": b_linked["match_method"]}),
        pd.DataFrame({"source": "tickets", "source_row": t_linked["source_row"],
                      "source_id": t_linked["ticket_id"], "customer_id": t_linked["customer_id"],
                      "match_method": t_linked["match_method"]}),
    ], ignore_index=True)
    warehouse.load(config.DB_PATH, customers, lineage, b_ok, t_ok, b_q + t_q, review)
    log(f"customer {len(customers)}, booking {len(b_ok):,}, ticket {len(t_ok)}, "
        f"quarantine {len(b_q) + len(t_q)}, review_queue {len(review)}")

    # 5. Quality after ----------------------------------------------------------
    print("[5/6] Re-running the same quality rules on the warehouse")
    after_frames = {
        "crm": warehouse.read_table(config.DB_PATH, "customer").drop(columns=["crm_ids"]),
        "bookings": warehouse.read_table(config.DB_PATH, "booking").drop(columns=["source_row"]),
        "tickets": warehouse.read_table(config.DB_PATH, "ticket").drop(columns=["source_row"]),
    }
    after = pd.concat([quality.run_checks(df, s, "after") for s, df in after_frames.items()],
                      ignore_index=True)
    dq = quality.unify(before, after)
    dq.to_csv(config.RESULTS_DIR / "dq_report.csv", index=False)
    with sqlite3.connect(config.DB_PATH) as con:
        warehouse.write_dq(con, dq)
    log(f"rule violations: {int(dq['before'].sum()):,} before -> {int(dq['after'].sum()):,} after")

    # 6. Answer the business questions -------------------------------------------
    print("[6/6] Running business queries")
    answers = warehouse.run_all_queries(config.DB_PATH, config.RESULTS_DIR)
    for name, df in answers.items():
        log(f"{name}: {len(df)} rows")

    unattributed = sum(1 for q in b_q if q[2].startswith("no customer match"))
    orphans = b_linked[b_linked["customer_id"].isna() & (b_linked["status"] == "completed")]
    unattributed_gbp = round(float(orphans["amount_gbp"].dropna().sum()), 2)
    summary = build_summary(metrics, dq, answers, customers, b_ok, t_ok,
                            quarantine=len(b_q) + len(t_q), review=len(review),
                            unattributed_bookings=unattributed, unattributed_gbp=unattributed_gbp)
    (config.RESULTS_DIR / "er_metrics.json").write_text(json.dumps(metrics, indent=2, default=str))
    (config.RESULTS_DIR / "run_summary.json").write_text(json.dumps(summary, indent=2, default=str))

    if figures:
        from . import figures as fig
        fig.make_all(dq, sweep, answers["04_cohort_retention"])
    if dashboard:
        from . import dashboard as dash
        dash.build(summary, dq, answers, metrics)
    print(f"Done in {time.perf_counter() - t0:.1f}s")
    return summary


def build_summary(metrics, dq, answers, customers, bookings, tickets, **extra) -> dict:
    as_of = pd.Timestamp(config.AS_OF)
    done = bookings[bookings["status"] == "completed"]
    dates = pd.to_datetime(done["lesson_date"])
    last_12m = done[dates > as_of - pd.DateOffset(months=12)]
    recent = bookings[(pd.to_datetime(bookings["lesson_date"]) > as_of - pd.Timedelta(days=config.CHURN_DAYS))
                      & bookings["status"].isin(["completed", "scheduled"])]
    clv = answers["01_customer_lifetime_value"]
    top_decile_share = round(100 * clv.loc[clv["value_decile"] == 1, "lifetime_value_gbp"].sum()
                             / clv["lifetime_value_gbp"].sum(), 1)
    churn = answers["02_churn_risk"]
    return {
        "as_of": config.AS_OF.isoformat(),
        "customers": len(customers),
        "active_customers": int(recent["customer_id"].nunique()),
        "revenue_total_gbp": round(float(done["amount_gbp"].sum()), 2),
        "revenue_last_12m_gbp": round(float(last_12m["amount_gbp"].sum()), 2),
        "lessons_completed": len(done),
        "top_decile_revenue_share_pct": top_decile_share,
        "at_risk_customers": len(churn),
        "at_risk_value_gbp": round(float(churn["lifetime_value_gbp"].sum()), 2),
        "at_risk_with_open_tickets": int((churn["open_tickets"] > 0).sum()),
        "open_tickets": int((tickets["status"] == "open").sum()),
        "dq_violations_before": int(dq["before"].sum()),
        "dq_violations_after": int(dq["after"].sum()),
        "er_precision": metrics["at_auto_threshold"]["precision"],
        "er_recall": metrics["at_auto_threshold"]["recall"],
        "er_f1": metrics["at_auto_threshold"]["f1"],
        "booking_link_accuracy": metrics["linkage"]["bookings"]["accuracy"],
        **extra,
    }
