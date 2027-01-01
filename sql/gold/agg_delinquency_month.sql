-- grain: vintage, month, measure | BRL-02, BRL-10, BRL-14
-- Status XX and RA are no number of days, so they are outside the denominator and shown on their own.
WITH totals AS (
    SELECT
        vintage,
        month_key,
        CAST(1 AS DECIMAL(18, 2)) AS one,
        CAST(COUNT(*) AS DECIMAL(18, 2)) AS active_loans,
        CAST(COALESCE(SUM(upb), 0) AS DECIMAL(18, 2)) AS active_balance,
        CAST(COUNT_IF(status_code = 'XX') AS DECIMAL(18, 2)) AS loans_xx,
        CAST(COUNT_IF(status_code = 'RA') AS DECIMAL(18, 2)) AS loans_ra,
        CAST(COUNT(months_delinquent) AS DECIMAL(18, 2)) AS rated_loans,
        CAST(COUNT_IF(months_delinquent >= 1) AS DECIMAL(18, 2)) AS loans_30_plus,
        CAST(COUNT_IF(months_delinquent >= 3) AS DECIMAL(18, 2)) AS loans_90_plus,
        CAST(COALESCE(SUM(upb) FILTER (WHERE months_delinquent >= 0), 0) AS DECIMAL(18, 2)) AS rated_balance,
        CAST(COALESCE(SUM(upb) FILTER (WHERE months_delinquent >= 1), 0) AS DECIMAL(18, 2)) AS balance_30_plus,
        CAST(COALESCE(SUM(upb) FILTER (WHERE months_delinquent >= 3), 0) AS DECIMAL(18, 2)) AS balance_90_plus
    FROM fact_loan_month
    WHERE exit_code IS NULL
    GROUP BY vintage, month_key
),

measures AS (
    SELECT
        vintage,
        month_key,
        STACK(
            8,
            'active_loans', 'count', active_loans, one, active_loans,
            'active_balance', 'total', active_balance, one, active_loans,
            'loans_xx', 'count', loans_xx, one, loans_xx,
            'loans_ra', 'count', loans_ra, one, loans_ra,
            'rate_30_plus_loans', 'rate', loans_30_plus, rated_loans, rated_loans,
            'rate_90_plus_loans', 'rate', loans_90_plus, rated_loans, rated_loans,
            'rate_30_plus_balance', 'rate', balance_30_plus, rated_balance, rated_loans,
            'rate_90_plus_balance', 'rate', balance_90_plus, rated_balance, rated_loans
        ) AS (measure, measure_type, numerator, denominator, loans_behind)
    FROM totals
)

SELECT
    vintage,
    month_key,
    measure,
    measure_type,
    numerator,
    denominator,
    CAST(loans_behind AS INT) AS loans_behind,
    CAST(numerator / NULLIF(denominator, 0) AS DECIMAL(18, 6)) AS value,
    measure_type = 'rate' AND loans_behind < :low_observations AS low_observations,
    :run_id AS run_id,
    :release AS release,
    :data_cut_off AS data_cut_off
FROM measures
