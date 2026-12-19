"""Cleaning and standardisation.

Every parser is a small pure function that returns a canonical value or
``None`` when it cannot be sure. Nothing is guessed silently: unparseable
values become explicit nulls and are counted by the data-quality report.
"""
from __future__ import annotations

import re
from datetime import date, datetime

import pandas as pd

# ---------------------------------------------------------------- phones
def parse_phone(raw) -> str | None:
    """Return a UK number as 11 digits starting with 0, e.g. '07700900123'.

    Handles '+44 7700 900123', '+44 (0)7700 900123', '447700900123',
    '(07700) 900 123' and '07700-900123'. Anything that is not a plausible
    UK number returns None.
    """
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    s = str(raw).strip()
    if not s:
        return None
    s = s.replace("(0)", "")
    digits = re.sub(r"\D", "", s)
    if digits.startswith("0044"):
        digits = digits[4:]
    elif digits.startswith("44"):
        digits = digits[2:]
    if not digits.startswith("0"):
        digits = "0" + digits
    return digits if re.fullmatch(r"0[1-9]\d{9}", digits) else None


# ---------------------------------------------------------------- money
def parse_gbp(raw) -> float | None:
    """Parse '£45', '45.00 GBP', 'GBP 45', '45.00gbp', '£1,200.50' to a float.

    Other currencies and placeholders such as 'TBC' return None rather than
    being treated as pounds.
    """
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    s = str(raw).strip().lower()
    if not s or any(sym in s for sym in ("€", "$", "eur", "usd")):
        return None
    s = s.replace("£", "").replace("gbp", "").replace(",", "").strip()
    if not re.fullmatch(r"-?\d+(\.\d{1,2})?", s):
        return None
    return round(float(s), 2)


# ---------------------------------------------------------------- dates
DATE_FORMATS = [
    "%Y-%m-%d", "%d/%m/%Y", "%d %b %Y", "%b %d, %Y", "%Y%m%d", "%d-%m-%Y",
    "%d %B %Y", "%Y/%m/%d",
]
DATETIME_FORMATS = [f + " %H:%M" for f in DATE_FORMATS] + ["%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"]


def parse_datetime(raw) -> datetime | None:
    """Parse any of the formats seen in the sources.

    Slashed dates are read the British way (day first): '03/04/2025' is
    3 April. None of the sources uses US ordering, and the test-suite pins
    this assumption so it cannot change by accident.
    """
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    s = " ".join(str(raw).split())
    if not s:
        return None
    for fmt in DATETIME_FORMATS + DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def parse_date(raw) -> date | None:
    dt = parse_datetime(raw)
    return dt.date() if dt else None


# ---------------------------------------------------------------- text fields
EMAIL_RE = re.compile(r"^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$")


def parse_email(raw) -> str | None:
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    s = str(raw).strip().lower()
    return s if EMAIL_RE.match(s) else None


# A small, standard nickname table. It is intentionally not exhaustive.
NICKNAME_TO_FORMAL = {
    "liz": "elizabeth", "beth": "elizabeth", "lizzie": "elizabeth",
    "will": "william", "bill": "william", "kate": "katherine", "katie": "katherine",
    "rob": "robert", "bob": "robert", "maggie": "margaret", "meg": "margaret",
    "tom": "thomas", "jim": "james", "jamie": "james", "alex": "alexander",
    "chris": "christopher", "jen": "jennifer", "jenny": "jennifer",
    "becky": "rebecca", "dan": "daniel", "danny": "daniel", "sam": "samuel",
    "matt": "matthew", "nick": "nicholas", "vicky": "victoria", "tori": "victoria",
    "ben": "benjamin", "jon": "jonathan", "abi": "abigail", "abby": "abigail",
    "joe": "joseph", "ed": "edward", "ted": "edward", "ellie": "eleanor",
    "mike": "michael", "steph": "stephanie", "andy": "andrew", "cath": "catherine",
    "cathy": "catherine", "rich": "richard", "rick": "richard",
}


def parse_name(raw) -> str | None:
    """Tidy a display name: handles 'SMITH, Jane', stray spaces and case."""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    s = " ".join(str(raw).split())
    if not s:
        return None
    if "," in s:
        last, first = [p.strip() for p in s.split(",", 1)]
        s = f"{first} {last}"
    # Fix ALL-CAPS and all-lower words; leave mixed case such as "McKay" alone.
    return " ".join(w.capitalize() if (w.isupper() or w.islower()) else w for w in s.split())


def name_key(name: str | None) -> str | None:
    """Comparison form of a name: lower case, letters only, formal first name."""
    if not name:
        return None
    parts = re.sub(r"[^a-z ]", "", name.lower()).split()
    if not parts:
        return None
    parts[0] = NICKNAME_TO_FORMAL.get(parts[0], parts[0])
    return " ".join(parts)


def parse_postcode(raw) -> str | None:
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    s = re.sub(r"\s", "", str(raw)).upper()
    if not re.fullmatch(r"[A-Z]{1,2}\d{1,2}[A-Z]?\d[A-Z]{2}", s):
        return None
    return f"{s[:-3]} {s[-3:]}"


def parse_bool(raw) -> bool | None:
    s = str(raw).strip().lower() if raw is not None and not pd.isna(raw) else ""
    if s in {"y", "yes", "1", "true"}:
        return True
    if s in {"n", "no", "0", "false"}:
        return False
    return None


# ---------------------------------------------------------------- free-text categories
def _keyword_map(rules: list[tuple[str, tuple[str, ...]]]):
    def mapper(raw) -> str | None:
        if raw is None or (isinstance(raw, float) and pd.isna(raw)):
            return None
        s = str(raw).strip().lower()
        for label, keys in rules:
            if any(k in s for k in keys):
                return label
        return None
    return mapper


# Order matters: "did not attend" must be tested before "attend".
parse_booking_status = _keyword_map([
    ("no_show", ("no show", "no-show", "noshow", "dna", "did not attend")),
    ("cancelled", ("canc",)),
    ("completed", ("complete", "attended", "done")),
    ("scheduled", ("booked", "confirmed", "upcoming", "scheduled")),
])
parse_ticket_status = _keyword_map([
    ("open", ("open", "pending", "awaiting", "in progress", "new")),
    ("resolved", ("resolved", "closed", "fixed", "done")),
])
parse_ticket_category = _keyword_map([
    ("billing", ("bill", "payment", "charge", "refund", "invoice")),
    ("app_login", ("app", "login", "password", "website")),
    ("scheduling", ("cancel", "resched", "timetable", "booking", "slot")),
    ("facilities", ("pool", "temp", "cold", "changing", "parking", "locker")),
    ("instructor", ("instructor", "teacher", "coach")),
])
parse_priority = _keyword_map([
    ("high", ("p1", "high", "urgent", "1")),
    ("medium", ("p2", "med", "normal", "2")),
    ("low", ("p3", "low", "3")),
])

BOOKING_STATUSES = {"completed", "cancelled", "no_show", "scheduled"}
TICKET_STATUSES = {"open", "resolved"}
TICKET_CATEGORIES = {"billing", "scheduling", "facilities", "instructor", "app_login"}


# ---------------------------------------------------------------- whole sources
def _blank_to_none(df: pd.DataFrame) -> pd.DataFrame:
    return df.astype(object).map(lambda x: None if x is None or str(x).strip() == "" else x)


def clean_crm(raw: pd.DataFrame) -> pd.DataFrame:
    df = _blank_to_none(raw).reset_index(names="source_row")
    df = df[~raw.duplicated(keep="first").to_numpy()].copy()
    out = pd.DataFrame({
        "source_row": df["source_row"],
        "source_id": df["customer_id"].map(lambda x: str(x).strip() if pd.notna(x) else None),
        "full_name": df["full_name"].map(parse_name),
        "email": df["email"].map(parse_email),
        "phone": df["phone"].map(parse_phone),
        "postcode": df["postcode"].map(parse_postcode),
        "signup_date": df["signup_date"].map(parse_date),
        "marketing_opt_in": df["marketing_opt_in"].map(parse_bool),
    })
    out["name_key"] = out["full_name"].map(name_key)
    return out.reset_index(drop=True)


def clean_bookings(raw: pd.DataFrame) -> pd.DataFrame:
    df = _blank_to_none(raw).reset_index(names="source_row")
    df = df[~raw.duplicated(keep="first").to_numpy()].copy()
    out = pd.DataFrame({
        "source_row": df["source_row"],
        "booking_ref": df["booking_ref"],
        "full_name": df["customer_name"].map(parse_name),
        "email": df["customer_email"].map(parse_email),
        "phone": df["customer_phone"].map(parse_phone),
        "lesson_type": df["lesson_type"].map(lambda x: " ".join(str(x).split()) if pd.notna(x) else None),
        "lesson_date": df["lesson_date"].map(parse_date),
        "amount_gbp": df["amount"].map(parse_gbp),
        "status": df["status"].map(parse_booking_status),
    })
    out["name_key"] = out["full_name"].map(name_key)
    return out.reset_index(drop=True)


def clean_tickets(raw: pd.DataFrame) -> pd.DataFrame:
    df = _blank_to_none(raw).reset_index(names="source_row")
    df = df[~raw.duplicated(keep="first").to_numpy()].copy()
    out = pd.DataFrame({
        "source_row": df["source_row"],
        "ticket_id": df["ticket_id"],
        "full_name": df["contact_name"].map(parse_name),
        "email": df["contact_email"].map(parse_email),
        "phone": df["contact_phone"].map(parse_phone),
        "opened_at": df["opened_at"].map(parse_datetime),
        "closed_at": df["closed_at"].map(parse_datetime),
        "category": df["category"].map(parse_ticket_category),
        "priority": df["priority"].map(parse_priority),
        "status": df["status"].map(parse_ticket_status),
        "subject": df["subject"],
    })
    out["name_key"] = out["full_name"].map(name_key)
    return out.reset_index(drop=True)
