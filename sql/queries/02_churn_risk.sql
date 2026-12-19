-- Q2. Churn risk: who has stopped booking, and who should we call this week?
-- At risk = at least two completed lessons, no completed lesson for between
-- :churn_days and :lost_days days, and nothing booked in the future.
-- The reason column says in plain English why each customer is flagged.
-- Parameters: :as_of (YYYY-MM-DD), :churn_days, :lost_days
WITH completed AS (
    SELECT customer_id, lesson_date
    FROM booking
    WHERE status = 'completed' AND lesson_date <= :as_of
),
gaps AS (
    SELECT
        customer_id,
        lesson_date,
        julianday(lesson_date)
          - julianday(LAG(lesson_date) OVER (PARTITION BY customer_id ORDER BY lesson_date)) AS gap_days
    FROM completed
),
rhythm AS (
    SELECT
        customer_id,
        COUNT(*)                     AS lessons_completed,
        MAX(lesson_date)             AS last_lesson,
        CAST(ROUND(AVG(gap_days)) AS INTEGER) AS usual_gap_days
    FROM gaps
    GROUP BY customer_id
),
future_bookings AS (
    SELECT DISTINCT customer_id
    FROM booking
    WHERE status = 'scheduled' AND lesson_date > :as_of
),
open_tickets AS (
    SELECT customer_id, COUNT(*) AS open_tickets, GROUP_CONCAT(DISTINCT category) AS open_categories
    FROM ticket
    WHERE status = 'open'
    GROUP BY customer_id
),
value AS (
    SELECT customer_id, ROUND(SUM(amount_gbp), 2) AS lifetime_value_gbp
    FROM booking
    WHERE status = 'completed'
    GROUP BY customer_id
),
at_risk AS (
    SELECT
        c.customer_id,
        c.full_name,
        c.email,
        c.phone,
        r.lessons_completed,
        r.last_lesson,
        CAST(julianday(:as_of) - julianday(r.last_lesson) AS INTEGER) AS days_since_last_lesson,
        r.usual_gap_days,
        COALESCE(o.open_tickets, 0)                                   AS open_tickets,
        o.open_categories,
        v.lifetime_value_gbp
    FROM rhythm AS r
    JOIN customer AS c        ON c.customer_id = r.customer_id
    LEFT JOIN open_tickets AS o ON o.customer_id = r.customer_id
    LEFT JOIN value AS v        ON v.customer_id = r.customer_id
    WHERE r.lessons_completed >= 2
      AND julianday(:as_of) - julianday(r.last_lesson) >= :churn_days
      AND julianday(:as_of) - julianday(r.last_lesson) <  :lost_days
      AND r.customer_id NOT IN (SELECT customer_id FROM future_bookings)
)
SELECT
    ROW_NUMBER() OVER (ORDER BY (open_tickets > 0) DESC, lifetime_value_gbp DESC, customer_id) AS contact_priority,
    customer_id,
    full_name,
    email,
    phone,
    lessons_completed,
    lifetime_value_gbp,
    last_lesson,
    days_since_last_lesson,
    usual_gap_days,
    open_tickets,
    'No lesson for ' || days_since_last_lesson || ' days (usually every '
        || usual_gap_days || ' days)'
        || CASE WHEN open_tickets > 0
                THEN '; ' || open_tickets || ' unresolved ticket(s): ' || REPLACE(open_categories, ',', ', ')
                ELSE '' END                                            AS reason
FROM at_risk
ORDER BY contact_priority;
