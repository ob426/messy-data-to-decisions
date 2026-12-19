-- Q5. Top unresolved issues: what is still open, how old is it, and how much
-- customer value is sitting behind it?
-- Parameter: :as_of
WITH open_tickets AS (
    SELECT t.*,
           CAST(julianday(:as_of) - julianday(t.opened_at) AS INTEGER) AS age_days
    FROM ticket AS t
    WHERE t.status = 'open'
),
customer_value AS (
    SELECT customer_id, SUM(amount_gbp) AS lifetime_value_gbp
    FROM booking
    WHERE status = 'completed'
    GROUP BY customer_id
),
value_at_risk AS (            -- count each affected customer once per category
    SELECT category, ROUND(SUM(COALESCE(v.lifetime_value_gbp, 0)), 2) AS customer_value_gbp
    FROM (SELECT DISTINCT category, customer_id FROM open_tickets) AS d
    LEFT JOIN customer_value AS v USING (customer_id)
    GROUP BY category
),
oldest AS (
    SELECT category, subject, age_days,
           ROW_NUMBER() OVER (PARTITION BY category ORDER BY age_days DESC, ticket_id) AS rn
    FROM open_tickets
),
by_category AS (
    SELECT
        category,
        COUNT(*)                                  AS open_tickets,
        COUNT(DISTINCT customer_id)               AS customers_affected,
        SUM(priority = 'high')                    AS high_priority,
        CAST(ROUND(AVG(age_days)) AS INTEGER)     AS avg_age_days,
        SUM(age_days > 30)                        AS older_than_30_days
    FROM open_tickets
    GROUP BY category
)
SELECT
    RANK() OVER (ORDER BY b.open_tickets DESC, v.customer_value_gbp DESC) AS issue_rank,
    b.category,
    b.open_tickets,
    b.customers_affected,
    b.high_priority,
    b.avg_age_days,
    b.older_than_30_days,
    v.customer_value_gbp                           AS value_of_affected_customers_gbp,
    o.subject || ' (' || o.age_days || ' days)'    AS oldest_open_ticket
FROM by_category AS b
JOIN value_at_risk AS v ON v.category = b.category
JOIN oldest AS o        ON o.category = b.category AND o.rn = 1
ORDER BY issue_rank;
