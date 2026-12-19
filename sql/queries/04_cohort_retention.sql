-- Q4. Cohort retention: of the customers who started in a given month,
-- what share were still taking lessons N months later?
-- A customer is "active" in a month if they had a completed or no-show lesson in it.
-- Parameter: :as_of
WITH active_months AS (
    SELECT DISTINCT customer_id, strftime('%Y-%m', lesson_date) AS month
    FROM booking
    WHERE status IN ('completed', 'no_show') AND lesson_date <= :as_of
),
with_cohort AS (
    SELECT customer_id,
           month,
           MIN(month) OVER (PARTITION BY customer_id) AS cohort
    FROM active_months
),
indexed AS (
    SELECT customer_id,
           cohort,
           (CAST(substr(month, 1, 4) AS INTEGER) * 12 + CAST(substr(month, 6, 2) AS INTEGER))
         - (CAST(substr(cohort, 1, 4) AS INTEGER) * 12 + CAST(substr(cohort, 6, 2) AS INTEGER)) AS month_number
    FROM with_cohort
),
cohort_size AS (
    SELECT cohort, COUNT(*) AS customers
    FROM indexed
    WHERE month_number = 0
    GROUP BY cohort
),
observable AS (   -- how many whole months each cohort has had time to show
    SELECT cohort,
           (CAST(substr(:as_of, 1, 4) AS INTEGER) * 12 + CAST(substr(:as_of, 6, 2) AS INTEGER))
         - (CAST(substr(cohort, 1, 4) AS INTEGER) * 12 + CAST(substr(cohort, 6, 2) AS INTEGER)) AS max_month
    FROM cohort_size
)
SELECT
    i.cohort,
    s.customers                                           AS cohort_size,
    i.month_number,
    COUNT(*)                                              AS active_customers,
    ROUND(100.0 * COUNT(*) / s.customers, 1)              AS retention_pct
FROM indexed AS i
JOIN cohort_size AS s ON s.cohort = i.cohort
JOIN observable  AS o ON o.cohort = i.cohort
WHERE i.month_number <= o.max_month
GROUP BY i.cohort, s.customers, i.month_number
ORDER BY i.cohort, i.month_number;
