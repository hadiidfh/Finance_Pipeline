-- grain: month | BRL-12: the COVID-19 policy period is a historical reference, not a cause.
WITH used_months AS (
    SELECT report_month AS month_key FROM silver_loan_performance
    UNION ALL
    SELECT exit_date AS month_key FROM silver_loan_performance
    UNION ALL
    SELECT month AS month_key FROM silver_state_unemployment
    UNION ALL
    SELECT TRUNC(week_date, 'month') AS month_key FROM silver_mortgage_rate_week
),

all_months AS (
    SELECT EXPLODE(SEQUENCE(MIN(month_key), MAX(month_key), INTERVAL 1 MONTH)) AS month_key
    FROM used_months
)

SELECT
    month_key,
    YEAR(month_key) AS year,
    MONTH(month_key) AS month,
    month_key BETWEEN :covid_start AND :covid_end AS in_covid_policy_period
FROM all_months
