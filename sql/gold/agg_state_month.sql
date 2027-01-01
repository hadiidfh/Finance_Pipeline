-- grain: state, month, measure; all vintages together | BRL-02, BRL-10, BRL-14, FR-08
WITH totals AS (
    SELECT
        loans.state_key,
        months.month_key,
        CAST(1 AS DECIMAL(18, 2)) AS one,
        CAST(COUNT(*) AS DECIMAL(18, 2)) AS active_loans,
        CAST(COUNT(months.months_delinquent) AS DECIMAL(18, 2)) AS rated_loans,
        CAST(COUNT_IF(months.months_delinquent >= 1) AS DECIMAL(18, 2)) AS loans_30_plus,
        CAST(COUNT_IF(months.months_delinquent >= 3) AS DECIMAL(18, 2)) AS loans_90_plus
    FROM fact_loan_month AS months
    INNER JOIN dim_loan AS loans ON months.loan_key = loans.loan_key
    WHERE months.exit_code IS NULL
    GROUP BY loans.state_key, months.month_key
),

-- The economy has one row per state and month, so this join keeps the number of loan-months (AC-18).
totals_with_economy AS (
    SELECT
        totals.*,
        CAST(economy.unemployment_rate / 100 AS DECIMAL(18, 6)) AS unemployment_rate,
        CAST(economy.mortgage_rate / 100 AS DECIMAL(18, 6)) AS mortgage_rate
    FROM totals
    LEFT JOIN fact_state_economy_month AS economy
        ON totals.state_key = economy.state_key AND totals.month_key = economy.month_key
),

-- An economic value does not come from loans: it has no numerator and no denominator, only a value.
measures AS (
    SELECT
        state_key,
        month_key,
        STACK(
            5,
            'active_loans', 'count', active_loans, one, active_loans, NULL,
            'rate_30_plus_loans', 'rate', loans_30_plus, rated_loans, rated_loans, NULL,
            'rate_90_plus_loans', 'rate', loans_90_plus, rated_loans, rated_loans, NULL,
            'unemployment_rate', 'economic', NULL, NULL, CAST(0 AS DECIMAL(18, 2)), unemployment_rate,
            'mortgage_rate', 'economic', NULL, NULL, CAST(0 AS DECIMAL(18, 2)), mortgage_rate
        ) AS (measure, measure_type, numerator, denominator, loans_behind, economic_value)
    FROM totals_with_economy
)

SELECT
    state_key,
    month_key,
    measure,
    measure_type,
    numerator,
    denominator,
    CAST(loans_behind AS INT) AS loans_behind,
    CAST(COALESCE(numerator / NULLIF(denominator, 0), economic_value) AS DECIMAL(18, 6)) AS value,
    measure_type = 'rate' AND loans_behind < :low_observations AS low_observations,
    :run_id AS run_id,
    :release AS release,
    :data_cut_off AS data_cut_off
FROM measures
