-- Q1. Customer lifetime value: who generates the revenue, and how concentrated is it?
-- Revenue counts completed lessons only. Window functions rank customers,
-- assign value deciles and compute the cumulative share of revenue (Pareto curve).
WITH customer_value AS (
    SELECT
        c.customer_id,
        c.full_name,
        COUNT(b.booking_id) FILTER (WHERE b.status = 'completed')                    AS lessons_completed,
        ROUND(COALESCE(SUM(b.amount_gbp) FILTER (WHERE b.status = 'completed'), 0), 2) AS lifetime_value_gbp,
        MIN(b.lesson_date) FILTER (WHERE b.status = 'completed')                     AS first_lesson,
        MAX(b.lesson_date) FILTER (WHERE b.status = 'completed')                     AS last_lesson
    FROM customer AS c
    LEFT JOIN booking AS b ON b.customer_id = c.customer_id
    GROUP BY c.customer_id, c.full_name
),
ranked AS (
    SELECT
        *,
        RANK()    OVER (ORDER BY lifetime_value_gbp DESC)                            AS value_rank,
        NTILE(10) OVER (ORDER BY lifetime_value_gbp DESC, customer_id)              AS value_decile,
        SUM(lifetime_value_gbp) OVER (
            ORDER BY lifetime_value_gbp DESC, customer_id
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) / SUM(lifetime_value_gbp) OVER ()                                          AS cumulative_share
    FROM customer_value
)
SELECT
    value_rank,
    customer_id,
    full_name,
    lessons_completed,
    lifetime_value_gbp,
    value_decile,
    ROUND(100.0 * cumulative_share, 1) AS cumulative_revenue_pct,
    first_lesson,
    last_lesson
FROM ranked
ORDER BY value_rank, customer_id;
