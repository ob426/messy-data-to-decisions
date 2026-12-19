-- Q3. How do support tickets relate to repeat bookings?
--
-- Two lenses in one result:
--   ticket_volume       customers grouped by how many tickets they raised
--   first_ticket_speed  customers grouped by how fast their FIRST ticket was closed
--
-- Raw ticket counts are confounded with tenure: loyal customers take more
-- lessons, so they have more chances to raise a ticket. The fairer measure is
-- what happens AFTER a ticket, so both lenses report the share of customers who
-- booked again within 30 days of their first ticket.
-- Parameters: :as_of, :churn_days
WITH ticket_ranked AS (
    SELECT customer_id,
           opened_at,
           COALESCE(julianday(closed_at), julianday(:as_of)) - julianday(opened_at) AS days_open,
           status,
           ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY opened_at) AS nth_ticket,
           COUNT(*)     OVER (PARTITION BY customer_id)                     AS tickets
    FROM ticket
),
first_ticket AS (
    SELECT * FROM ticket_ranked WHERE nth_ticket = 1
),
activity AS (
    SELECT customer_id,
           COUNT(*) FILTER (WHERE status = 'completed')                         AS lessons_completed,
           MAX(lesson_date) FILTER (WHERE status IN ('completed', 'scheduled')) AS latest_activity
    FROM booking
    GROUP BY customer_id
),
customer_view AS (
    SELECT
        a.customer_id,
        a.lessons_completed,
        COALESCE(f.tickets, 0)                                              AS tickets,
        f.days_open                                                         AS first_ticket_days_open,
        f.status                                                            AS first_ticket_status,
        julianday(:as_of) - julianday(a.latest_activity) < :churn_days      AS active_now,
        CASE WHEN f.customer_id IS NULL THEN NULL ELSE EXISTS (
            SELECT 1 FROM booking AS b
            WHERE b.customer_id = a.customer_id
              AND b.status IN ('completed', 'scheduled')
              AND julianday(b.lesson_date) >  julianday(f.opened_at)
              AND julianday(b.lesson_date) <= julianday(f.opened_at) + 30)
        END                                                                 AS rebooked_30d
    FROM activity AS a
    LEFT JOIN first_ticket AS f ON f.customer_id = a.customer_id
    WHERE f.opened_at IS NULL OR julianday(f.opened_at) <= julianday(:as_of) - 30   -- full 30-day window
),
labelled AS (
    SELECT 'ticket_volume' AS lens,
           CASE WHEN tickets = 0 THEN '0 tickets'
                WHEN tickets = 1 THEN '1 ticket'
                ELSE '2+ tickets' END AS grp,
           *
    FROM customer_view
    UNION ALL
    SELECT 'first_ticket_speed',
           CASE WHEN first_ticket_status = 'open'   THEN 'still open'
                WHEN first_ticket_days_open <= 7    THEN 'closed within 7 days'
                WHEN first_ticket_days_open <= 30   THEN 'closed in 8-30 days'
                ELSE 'closed after 30+ days' END,
           *
    FROM customer_view
    WHERE tickets > 0
)
SELECT
    lens,
    grp                                                     AS customer_group,
    COUNT(*)                                                AS customers,
    ROUND(AVG(lessons_completed), 1)                        AS avg_lessons_completed,
    ROUND(100.0 * AVG(rebooked_30d), 1)                     AS rebooked_within_30d_pct,
    ROUND(100.0 * AVG(active_now), 1)                       AS still_active_pct
FROM labelled
GROUP BY lens, grp
ORDER BY lens DESC,
         CASE grp WHEN '0 tickets' THEN 1 WHEN '1 ticket' THEN 2 WHEN '2+ tickets' THEN 3
                  WHEN 'closed within 7 days' THEN 1 WHEN 'closed in 8-30 days' THEN 2
                  WHEN 'closed after 30+ days' THEN 3 ELSE 4 END;
