"""Central configuration: paths, the analysis date and every tunable threshold.

Keeping these in one place means a reviewer can see (and change) every
judgement call the pipeline makes without hunting through the code.
"""
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

RAW_DIR = ROOT / "data" / "raw"
TRUTH_DIR = ROOT / "data" / "ground_truth"
PROCESSED_DIR = ROOT / "data" / "processed"
DB_PATH = PROCESSED_DIR / "warehouse.db"
SQL_DIR = ROOT / "sql"
QUERY_DIR = SQL_DIR / "queries"
RESULTS_DIR = ROOT / "results"
FIGURES_DIR = ROOT / "figures"
DASHBOARD_DIR = ROOT / "dashboard"

RAW_FILES = {
    "crm": RAW_DIR / "crm_customers.csv",
    "bookings": RAW_DIR / "bookings_export.csv",
    "tickets": RAW_DIR / "support_tickets.csv",
}
TRUTH_FILE = TRUTH_DIR / "entity_map.csv"

# Reproducibility
SEED = 2026

# The "today" of the analysis. Fixed so every run gives identical numbers.
AS_OF = date(2026, 11, 30)

# Churn risk: lapsed for at least CHURN_DAYS but fewer than LOST_DAYS
# (beyond that a customer is treated as already lost, not "at risk").
CHURN_DAYS = 60
LOST_DAYS = 180

# Entity resolution
WEIGHTS = {"email": 0.35, "phone": 0.25, "name": 0.40}
NAME_FLOOR = 0.60             # name similarity at or below this earns no credit
MISSING_CREDIT = 0.5          # a field missing on either side counts as "unknown"
MATCH_THRESHOLD = 0.65        # at or above: merge automatically
REVIEW_LOWER = 0.45           # [REVIEW_LOWER, MATCH_THRESHOLD): send to a human
