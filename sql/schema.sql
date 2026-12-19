-- Riverside Swim School (synthetic) - integrated customer model
--
-- Three object types (customer, booking, ticket) joined by one key,
-- customer_id, that did not exist in any source system. Every source row is
-- also kept in source_record, so any number can be traced back to the export
-- and row it came from.

PRAGMA foreign_keys = ON;

DROP VIEW  IF EXISTS v_customer_activity;
DROP TABLE IF EXISTS dq_check;
DROP TABLE IF EXISTS review_queue;
DROP TABLE IF EXISTS quarantine;
DROP TABLE IF EXISTS ticket;
DROP TABLE IF EXISTS booking;
DROP TABLE IF EXISTS source_record;
DROP TABLE IF EXISTS customer;

-- One row per real-world customer (a "golden record" built by entity resolution).
CREATE TABLE customer (
    customer_id       TEXT PRIMARY KEY CHECK (customer_id GLOB 'CUS-[0-9][0-9][0-9][0-9][0-9]'),
    full_name         TEXT NOT NULL,
    email             TEXT,
    phone             TEXT CHECK (phone IS NULL OR phone GLOB '0[1-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]'),
    postcode          TEXT,
    first_seen        DATE,
    marketing_opt_in  INTEGER CHECK (marketing_opt_in IN (0, 1)),
    crm_ids           TEXT,                 -- the legacy CRM ids merged into this record
    n_source_records  INTEGER NOT NULL CHECK (n_source_records >= 1)
);

-- Lineage: where every source row ended up, and how it was matched.
CREATE TABLE source_record (
    source        TEXT    NOT NULL CHECK (source IN ('crm', 'bookings', 'tickets')),
    source_row    INTEGER NOT NULL,         -- 0-based data row in the raw CSV
    source_id     TEXT,                     -- the id the source system used, if any
    customer_id   TEXT REFERENCES customer (customer_id),
    match_method  TEXT    NOT NULL,         -- entity_resolution | email | phone | name_key | unmatched | ambiguous_*
    PRIMARY KEY (source, source_row)
);

CREATE TABLE booking (
    booking_id   TEXT PRIMARY KEY,
    customer_id  TEXT NOT NULL REFERENCES customer (customer_id),
    lesson_type  TEXT NOT NULL,
    lesson_date  DATE NOT NULL,
    amount_gbp   REAL CHECK (amount_gbp IS NULL OR amount_gbp >= 0),
    status       TEXT NOT NULL CHECK (status IN ('completed', 'cancelled', 'no_show', 'scheduled')),
    source_row   INTEGER NOT NULL
);

CREATE TABLE ticket (
    ticket_id    TEXT PRIMARY KEY,
    customer_id  TEXT NOT NULL REFERENCES customer (customer_id),
    opened_at    TEXT NOT NULL,
    closed_at    TEXT,
    category     TEXT CHECK (category IN ('billing', 'scheduling', 'facilities', 'instructor', 'app_login')),
    priority     TEXT CHECK (priority IN ('high', 'medium', 'low')),
    status       TEXT NOT NULL CHECK (status IN ('open', 'resolved')),
    subject      TEXT,
    source_row   INTEGER NOT NULL,
    CHECK (closed_at IS NULL OR closed_at >= opened_at)
);

-- Rows that could not be trusted into the model, with the reason. Nothing is dropped silently.
CREATE TABLE quarantine (
    source      TEXT    NOT NULL,
    source_row  INTEGER NOT NULL,
    reason      TEXT    NOT NULL,
    payload     TEXT    NOT NULL,           -- the original row as JSON
    PRIMARY KEY (source, source_row)
);

-- Possible duplicates that a person should decide on.
CREATE TABLE review_queue (
    pair_id            INTEGER PRIMARY KEY,
    left_source_row    INTEGER NOT NULL,
    right_source_row   INTEGER NOT NULL,
    left_customer_id   TEXT NOT NULL REFERENCES customer (customer_id),
    right_customer_id  TEXT NOT NULL REFERENCES customer (customer_id),
    score              REAL NOT NULL,
    reason             TEXT NOT NULL
);

CREATE TABLE dq_check (
    source        TEXT    NOT NULL,
    check_name    TEXT    NOT NULL,
    before_rows   INTEGER NOT NULL,
    after_rows    INTEGER NOT NULL,
    PRIMARY KEY (source, check_name)
);

CREATE INDEX ix_booking_customer_date ON booking (customer_id, lesson_date);
CREATE INDEX ix_ticket_customer       ON ticket  (customer_id, status);
CREATE INDEX ix_source_record_cust    ON source_record (customer_id);

-- Convenience view: one row per customer with headline activity.
CREATE VIEW v_customer_activity AS
SELECT
    c.customer_id,
    c.full_name,
    COUNT(b.booking_id) FILTER (WHERE b.status = 'completed')                AS lessons_completed,
    ROUND(COALESCE(SUM(b.amount_gbp) FILTER (WHERE b.status = 'completed'), 0), 2) AS revenue_gbp,
    MIN(b.lesson_date) FILTER (WHERE b.status = 'completed')                 AS first_lesson,
    MAX(b.lesson_date) FILTER (WHERE b.status = 'completed')                 AS last_lesson
FROM customer AS c
LEFT JOIN booking AS b ON b.customer_id = c.customer_id
GROUP BY c.customer_id, c.full_name;
