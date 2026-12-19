"""Seeded generator of three deliberately messy, clearly synthetic source exports.

The fictional business is "Riverside Swim School", a small swim school that
runs its operations on three tools that do not talk to each other:

* a CRM (customer accounts, typed in by front-desk staff over several years),
* a bookings system (lessons, prices and attendance),
* a support-ticket log (complaints and questions).

Everything here is invented. Phone numbers come from Ofcom's ranges reserved
for drama (07700 900xxx, 01632 960xxx) and e-mail addresses use the reserved
example.com / example.org / example.net domains, so no row can belong to a
real person.

A hidden ground-truth map (data/ground_truth/entity_map.csv) records which
real-world customer produced every source row. The pipeline never reads it;
only the evaluation step does.
"""
from __future__ import annotations

import csv
import random
from dataclasses import dataclass, field
from datetime import date, timedelta

from . import config

# Nicknames the generator may use. A few (marked) are deliberately absent from
# the cleaner's nickname table, so the pipeline cannot simply "know the answer".
NICKNAMES = {
    "Elizabeth": ["Liz", "Beth", "Lizzie"],
    "William": ["Will", "Bill"],
    "Katherine": ["Kate", "Katie"],
    "Robert": ["Rob", "Bob"],
    "Margaret": ["Maggie", "Meg"],
    "Thomas": ["Tom"],
    "James": ["Jim", "Jamie"],
    "Alexander": ["Alex", "Sandy"],        # "Sandy" not in the cleaner's table
    "Christopher": ["Chris", "Kit"],       # "Kit" not in the cleaner's table
    "Jennifer": ["Jen", "Jenny"],
    "Rebecca": ["Becky", "Bex"],           # "Bex" not in the cleaner's table
    "Daniel": ["Dan", "Danny"],
    "Samuel": ["Sam"],
    "Matthew": ["Matt"],
    "Nicholas": ["Nick"],
    "Victoria": ["Vicky", "Tori"],
    "Benjamin": ["Ben"],
    "Jonathan": ["Jon"],
    "Abigail": ["Abi", "Abby"],
    "Joseph": ["Joe"],
    "Edward": ["Ed", "Ted"],
    "Eleanor": ["Ellie", "Nell"],          # "Nell" not in the cleaner's table
    "Michael": ["Mike"],
    "Stephanie": ["Steph"],
    "Andrew": ["Andy"],
    "Catherine": ["Cath", "Cathy"],
    "Richard": ["Rich", "Rick"],
}
OTHER_FIRST = [
    "Priya", "Aisha", "Mohammed", "Chloe", "Grace", "Hannah", "Lucy", "Amelia",
    "Oscar", "Harry", "Freya", "Sophie", "Ravi", "Zara", "Isla", "Leo", "Noah",
    "Ethan", "Ruby", "Megan", "Ffion", "Rhys", "Siobhan", "Connor", "Yusuf",
    "Mei", "Tomasz", "Anya", "Kwame", "Imogen", "Fatima", "Callum", "Niamh",
]
FIRST_NAMES = list(NICKNAMES) + OTHER_FIRST
SURNAMES = [
    "Smith", "Jones", "Taylor", "Brown", "Williams", "Wilson", "Johnson",
    "Davies", "Patel", "Robinson", "Wright", "Thompson", "Evans", "Walker",
    "White", "Roberts", "Green", "Hall", "Thomas", "Clarke", "Jackson", "Wood",
    "Harris", "Edwards", "Turner", "Martin", "Cooper", "Hill", "Ward", "Hughes",
    "Moore", "Clark", "King", "Harrison", "Lewis", "Baker", "Lee", "Allen",
    "Morris", "Khan", "Scott", "Watson", "Davis", "Parker", "James", "Bennett",
    "Young", "Phillips", "Richardson", "Mitchell", "Bailey", "Carter", "Cook",
    "Singh", "Shaw", "Bell", "Collins", "Morgan", "Kelly", "Begum", "Chen",
    "Okafor", "Nowak", "Murphy", "Campbell", "Ahmed", "Price", "Fraser",
]
DOMAINS = ["example.com", "example.org", "example.net"]

LESSONS = {  # lesson type: (list price before 2025, list price from 2025)
    "Group lesson": (14.00, 15.00),
    "Private lesson": (32.00, 34.00),
    "Adult improver": (16.00, 17.00),
    "Intensive week": (95.00, 99.00),
}
LESSON_WEIGHTS = [0.72, 0.14, 0.14]          # a customer's usual lesson; intensive weeks are occasional extras

TICKET_TEMPLATES = {
    "billing": (["Billing", "billing issue", "Payment", "charged twice", "Refund request"],
                ["Charged twice for {m}", "Refund not received", "Direct debit amount wrong"]),
    "scheduling": (["Booking", "Lesson cancellation", "reschedule", "Timetable", "slot change"],
                   ["Lesson cancelled at short notice", "Can't move my {m} slot", "Class moved without notice"]),
    "facilities": (["Pool temp", "cold pool", "Changing rooms", "Parking", "lockers"],
                   ["Pool too cold on {d}", "Changing room not cleaned", "Car park full again"]),
    "instructor": (["Instructor", "teacher feedback", "Coach"],
                   ["Instructor late", "Child not moved up a level", "Feedback on instructor"]),
    "app_login": (["Booking app", "app login", "Website", "password reset"],
                  ["Can't log in to the app", "App shows wrong balance", "Password reset email missing"]),
}
TICKET_CAT_WEIGHTS = [0.30, 0.28, 0.18, 0.12, 0.12]


@dataclass
class Entity:
    entity_id: str
    first: str
    last: str
    email: str
    phone: str            # canonical 11-digit UK number
    postcode: str
    signup: date
    in_crm: bool = True
    alt_email: str | None = None
    crm_rows: list = field(default_factory=list)


# ---------------------------------------------------------------- formatting
def fmt_phone(rng: random.Random, p: str) -> str:
    """Render a canonical 0xxxxxxxxxx number in one of the formats staff type."""
    rest = p[1:]
    styles = [
        lambda: f"{p[:5]} {p[5:]}",
        lambda: p,
        lambda: f"+44 {rest[:4]} {rest[4:]}",
        lambda: f"+44 (0){rest[:4]} {rest[4:]}",
        lambda: f"44{rest}",
        lambda: f"({p[:5]}) {p[5:8]} {p[8:]}",
        lambda: f"{p[:5]}-{p[5:]}",
    ]
    return rng.choices(styles, weights=[30, 20, 18, 8, 6, 10, 8])[0]()


def fmt_date(rng: random.Random, d: date, with_time: bool = False) -> str:
    styles = ["%Y-%m-%d", "%d/%m/%Y", "%d %b %Y", "%b %d, %Y", "%Y%m%d", "%d-%m-%Y"]
    weights = [40, 30, 12, 6, 6, 6]
    s = d.strftime(rng.choices(styles, weights=weights)[0])
    if with_time:
        hh, mm = rng.randint(8, 19), rng.choice([0, 5, 12, 20, 30, 41, 55])
        s += f" {hh:02d}:{mm:02d}"
    return s


def fmt_money(rng: random.Random, x: float) -> str:
    styles = [
        lambda: f"£{x:.2f}", lambda: f"£{x:g}", lambda: f"{x:.2f} GBP",
        lambda: f"GBP {x:.2f}", lambda: f"{x:.2f}", lambda: f"{x:.2f}gbp",
    ]
    return rng.choices(styles, weights=[35, 15, 20, 8, 15, 7])[0]()


def vary_case(rng: random.Random, email: str) -> str:
    r = rng.random()
    if r < 0.15:
        return email.upper()
    if r < 0.35:
        local, dom = email.split("@")
        return local.title() + "@" + dom
    if r < 0.42:
        return f" {email} "
    return email


def typo(rng: random.Random, s: str) -> str:
    if len(s) < 4:
        return s
    i = rng.randint(1, len(s) - 2)
    op = rng.choice(["swap", "drop", "double", "sub"])
    if op == "swap":
        return s[:i] + s[i + 1] + s[i] + s[i + 2:]
    if op == "drop":
        return s[:i] + s[i + 1:]
    if op == "double":
        return s[:i] + s[i] + s[i:]
    return s[:i] + rng.choice("aeiou") + s[i + 1:]


def fmt_name(rng: random.Random, first: str, last: str) -> str:
    r = rng.random()
    if r < 0.12:
        return f"{last.upper()}, {first}"
    if r < 0.20:
        return f"{first.lower()} {last.lower()}"
    if r < 0.24:
        return f"  {first} {last}"
    return f"{first} {last}"


# ---------------------------------------------------------------- entities
def make_entities(rng: random.Random, n_crm: int = 420, n_booking_only: int = 18):
    mobiles = rng.sample(range(900000, 901000), n_crm + n_booking_only)
    landlines = iter(rng.sample(range(960000, 961000), 200))
    emails: set[str] = set()
    entities: list[Entity] = []

    def new_email(first, last):
        while True:
            style = rng.choice(["{f}.{l}{n}", "{fi}{l}{n}", "{f}{l}", "{f}_{l}{n}"])
            local = style.format(f=first.lower(), l=last.lower(), fi=first[0].lower(),
                                 n=rng.randint(1, 99))
            e = f"{local}@{rng.choice(DOMAINS)}"
            if e not in emails:
                emails.add(e)
                return e

    def postcode():
        return f"EX{rng.randint(1, 39)} {rng.randint(1, 9)}{rng.choice('ABDEFGHJLNPQRSTUWXYZ')}{rng.choice('ABDEFGHJLNPQRSTUWXYZ')}"

    start, end = date(2023, 6, 1), date(2026, 10, 20)
    span = (end - start).days
    for i in range(n_crm + n_booking_only):
        first, last = rng.choice(FIRST_NAMES), rng.choice(SURNAMES)
        signup = start + timedelta(days=int(rng.triangular(0, span, span * 0.7)))
        entities.append(Entity(
            entity_id=f"E{i:04d}", first=first, last=last, email=new_email(first, last),
            phone=f"07700{mobiles[i]:06d}", postcode=postcode(), signup=signup,
            in_crm=i < n_crm,
        ))

    # Households: two account holders sharing surname, postcode and a landline.
    # These are the hard negatives of entity resolution: they look alike but
    # are different people with different bookings.
    crm_entities = [e for e in entities if e.in_crm]
    picked = rng.sample(crm_entities, 34)
    for a, b in zip(picked[:17], picked[17:]):
        land = f"01632{next(landlines):06d}"
        b.last, b.postcode = a.last, a.postcode
        a.phone = b.phone = land
        b.email = new_email(b.first, b.last)
    return entities


# ---------------------------------------------------------------- CRM
def make_crm(rng: random.Random, entities: list[Entity]):
    rows, truth = [], []
    next_id = 10000

    def emit(e: Entity, first: str, last: str, email: str | None, phone: str | None,
             signup: date):
        nonlocal next_id
        next_id += rng.randint(1, 3)
        cid = "" if rng.random() < 0.06 else f"C{next_id}"
        rows.append({
            "customer_id": cid,
            "full_name": fmt_name(rng, first, last),
            "email": vary_case(rng, email) if email else "",
            "phone": fmt_phone(rng, phone) if phone else "",
            "postcode": e.postcode if rng.random() > 0.05 else e.postcode.replace(" ", "").lower(),
            "signup_date": fmt_date(rng, signup),
            "marketing_opt_in": rng.choice(["Y", "yes", "1", "TRUE", "N", "no", "0", "", "false"]),
        })
        truth.append(e.entity_id)

    for e in (x for x in entities if x.in_crm):
        emit(e, e.first, e.last, e.email, e.phone if rng.random() > 0.04 else None, e.signup)
        n_dups = 0
        r = rng.random()
        if r < 0.20:
            n_dups = 1
        elif r < 0.24:
            n_dups = 2
        for _ in range(n_dups):
            first, last, email, phone = e.first, e.last, e.email, e.phone
            changes = rng.sample(["nickname", "typo_first", "typo_last", "new_email",
                                  "no_email", "no_phone", "new_phone"], k=rng.choice([1, 2, 2, 3]))
            if "nickname" in changes and first in NICKNAMES:
                first = rng.choice(NICKNAMES[first])
            if "typo_first" in changes:
                first = typo(rng, first)
            if "typo_last" in changes:
                last = typo(rng, last)
            if "new_email" in changes:
                local = f"{first.lower()}{last.lower()}{rng.randint(100, 999)}"
                email = f"{local}@{rng.choice(DOMAINS)}"
                e.alt_email = email
            elif "no_email" in changes:
                email = None
            if "no_phone" in changes and email:
                phone = None
            elif "new_phone" in changes:
                phone = f"07700{rng.randint(900000, 900999):06d}"
            later = e.signup + timedelta(days=rng.randint(20, 400))
            emit(e, first, last, email, phone, min(later, config.AS_OF))

    # A handful of legacy IDs re-used for a different person.
    ids = [r for r in rows if r["customer_id"]]
    for victim, donor in zip(rng.sample(ids, 4), rng.sample(ids, 4)):
        if victim is not donor:
            victim["customer_id"] = donor["customer_id"]

    order = list(range(len(rows)))
    rng.shuffle(order)
    rows = [rows[i] for i in order]
    truth = [truth[i] for i in order]

    # Double-exported rows (the export tool ran twice for one page).
    for i in rng.sample(range(len(rows)), 6):
        rows.append(dict(rows[i]))
        truth.append(truth[i])
    return rows, truth


# ---------------------------------------------------------------- bookings + tickets
def make_activity(rng: random.Random, entities: list[Entity]):
    bookings, b_truth, tickets, t_truth = [], [], [], []
    booking_n, ticket_n = 100000, 5000
    as_of = config.AS_OF

    def booking_identity(e: Entity):
        email = e.alt_email if (e.alt_email and rng.random() < 0.3) else e.email
        return email, e.phone

    for e in entities:
        email, phone = booking_identity(e)
        d = e.signup + timedelta(days=rng.randint(0, 21))
        cadence = 7 if rng.random() < 0.7 else 14
        base_hazard = rng.uniform(0.015, 0.06) if e.in_crm else 0.35
        bad_experience = 0.0
        lesson = rng.choices(list(LESSONS)[:3], weights=LESSON_WEIGHTS)[0]
        while d <= as_of:
            status = rng.choices(
                ["completed", "cancelled", "no_show"], weights=[86, 9, 5])[0]
            this_lesson = "Intensive week" if rng.random() < 0.02 else lesson
            price = LESSONS[this_lesson][0 if d.year < 2025 else 1]
            if rng.random() < 0.08:
                price = round(price * 0.9, 2)                      # sibling discount
            booking_n += 1
            bookings.append({
                "booking_ref": "" if rng.random() < 0.004 else f"BK-{booking_n}",
                "customer_name": fmt_name(rng, e.first, e.last),
                "customer_email": "" if rng.random() < 0.10 else vary_case(rng, email),
                "customer_phone": fmt_phone(rng, phone) if rng.random() < 0.55 else "",
                "lesson_type": this_lesson,
                "lesson_date": fmt_date(rng, d),
                "amount": "TBC" if rng.random() < 0.004 else fmt_money(rng, price),
                "status": raw_booking_status(rng, status),
            })
            b_truth.append(e.entity_id)

            # Some lessons produce a ticket. Slow handling is the planted effect:
            # a ticket that takes more than a week to close raises churn risk.
            if rng.random() < 0.055:
                cat = rng.choices(list(TICKET_TEMPLATES), weights=TICKET_CAT_WEIGHTS)[0]
                opened = d + timedelta(days=rng.randint(0, 3))
                r = rng.random()
                days_to_close = (rng.randint(1, 7) if r < 0.50 else
                                 rng.randint(8, 30) if r < 0.72 else
                                 rng.randint(31, 300) if r < 0.94 else
                                 10_000)                            # fell through the cracks
                if days_to_close > 30:
                    bad_experience += 0.08
                elif days_to_close > 7:
                    bad_experience += 0.03
                ticket_n += 1
                tickets.append(make_ticket(rng, ticket_n, e, email, phone, cat, opened, days_to_close))
                t_truth.append(e.entity_id)

            hazard = base_hazard + bad_experience
            if rng.random() < hazard:
                break
            d += timedelta(days=cadence + (rng.choice([0, 0, 0, 7]) if cadence == 7 else 0))
        else:
            # Still active at the analysis date: one or two lessons already booked.
            for k in range(rng.randint(1, 2)):
                booking_n += 1
                bookings.append({
                    "booking_ref": f"BK-{booking_n}",
                    "customer_name": fmt_name(rng, e.first, e.last),
                    "customer_email": vary_case(rng, email),
                    "customer_phone": "",
                    "lesson_type": lesson,
                    "lesson_date": fmt_date(rng, as_of + timedelta(days=3 + 7 * k)),
                    "amount": fmt_money(rng, LESSONS[lesson][1]),
                    "status": rng.choice(["Booked", "confirmed", "Upcoming"]),
                })
                b_truth.append(e.entity_id)

    # Test bookings left in the live system: orphans with no real customer.
    for _ in range(5):
        booking_n += 1
        bookings.append({
            "booking_ref": f"BK-{booking_n}", "customer_name": "TEST BOOKING",
            "customer_email": "test@example.com", "customer_phone": "",
            "lesson_type": "Group lesson",
            "lesson_date": fmt_date(rng, date(2025, rng.randint(1, 12), rng.randint(1, 28))),
            "amount": "£0.00", "status": "Completed",
        })
        b_truth.append("")

    # General enquiries from people who never became customers.
    for _ in range(14):
        ticket_n += 1
        first, last = rng.choice(FIRST_NAMES), rng.choice(SURNAMES)
        stranger = Entity("", first, last, f"{first.lower()}.{last.lower()}@example.net",
                          "", "", date(2025, 1, 1))
        opened = date(2024, 3, 1) + timedelta(days=rng.randint(0, 960))
        tickets.append(make_ticket(rng, ticket_n, stranger, stranger.email, None,
                                   rng.choice(["scheduling", "billing"]), opened,
                                   rng.randint(1, 10) if rng.random() < 0.6 else 400))
        t_truth.append("")

    # Duplicate export rows.
    for i in rng.sample(range(len(bookings)), 40):
        bookings.append(dict(bookings[i]))
        b_truth.append(b_truth[i])

    order = sorted(range(len(bookings)), key=lambda i: rng.random())
    bookings = [bookings[i] for i in order]
    b_truth = [b_truth[i] for i in order]
    return bookings, b_truth, tickets, t_truth


def raw_booking_status(rng: random.Random, status: str) -> str:
    options = {
        "completed": ["Completed", "completed", "COMPLETE", "attended", "Done", "complete "],
        "cancelled": ["Cancelled", "cancelled by customer", "Canc.", "CANCELLED - illness"],
        "no_show": ["No-show", "no show", "DNA", "did not attend"],
    }
    return rng.choice(options[status])


def make_ticket(rng, n, e: Entity, email, phone, cat, opened: date, days_to_close: int):
    """A ticket whose close date falls after the analysis date is still open."""
    labels, subjects = TICKET_TEMPLATES[cat]
    closed = opened + timedelta(days=days_to_close)
    resolved = closed <= config.AS_OF
    closed = closed if resolved else None
    status = (rng.choice(["Resolved", "resolved", "closed", "Closed - fixed", "done"])
              if resolved else
              rng.choice(["Open", "open ", "OPEN - awaiting reply", "pending", "In progress"]))
    return {
        "ticket_id": f"T-{n}",
        "opened_at": fmt_date(rng, opened, with_time=True),
        "closed_at": fmt_date(rng, closed, with_time=True) if closed else "",
        "contact_email": "" if rng.random() < 0.08 else vary_case(rng, email),
        "contact_phone": fmt_phone(rng, phone) if (phone and rng.random() < 0.3) else "",
        "contact_name": fmt_name(rng, e.first, e.last),
        "category": rng.choice(labels),
        "priority": rng.choice(["P1", "High", "high", "P2", "Normal", "medium", "2", "P3", "Low", ""]),
        "status": status,
        "subject": rng.choice(subjects).format(m=opened.strftime("%B"), d=opened.strftime("%A")),
    }


# ---------------------------------------------------------------- main
def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def generate(seed: int = config.SEED) -> dict:
    rng = random.Random(seed)
    entities = make_entities(rng)
    crm, crm_truth = make_crm(rng, entities)
    bookings, b_truth, tickets, t_truth = make_activity(rng, entities)

    write_csv(config.RAW_FILES["crm"], crm)
    write_csv(config.RAW_FILES["bookings"], bookings)
    write_csv(config.RAW_FILES["tickets"], tickets)

    truth = ([{"source": "crm", "source_row": i, "entity_id": t} for i, t in enumerate(crm_truth)]
             + [{"source": "bookings", "source_row": i, "entity_id": t} for i, t in enumerate(b_truth)]
             + [{"source": "tickets", "source_row": i, "entity_id": t} for i, t in enumerate(t_truth)])
    write_csv(config.TRUTH_FILE, truth)
    return {"crm": len(crm), "bookings": len(bookings), "tickets": len(tickets),
            "true_customers": sum(e.in_crm for e in entities)}


if __name__ == "__main__":
    print(generate())
