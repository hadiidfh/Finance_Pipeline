-- grain: state, month | FR-08, T-16, T-17. Percent, as published. Empty means that nothing was published.
WITH mortgage_rates AS (
    SELECT
        TRUNC(week_date, 'month') AS month_key,
        CAST(AVG(mortgage_rate) AS DECIMAL(8, 4)) AS mortgage_rate
    FROM silver_mortgage_rate_week
    GROUP BY TRUNC(week_date, 'month')
)

SELECT
    states.state_key,
    months.month_key,
    unemployment.unemployment_rate,
    mortgage_rates.mortgage_rate,
    :run_id AS run_id
FROM dim_state AS states
CROSS JOIN dim_month AS months
LEFT JOIN silver_state_unemployment AS unemployment
    ON states.state_key = unemployment.state_code AND months.month_key = unemployment.month
LEFT JOIN mortgage_rates ON months.month_key = mortgage_rates.month_key
