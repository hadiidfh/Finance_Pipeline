-- grain: vintage, default year, outcome, measure | BRL-13, BRL-16
WITH years AS (
    SELECT DISTINCT
        vintage,
        YEAR(month_key) AS default_year
    FROM fact_loan_month
),

outcomes AS (
    SELECT outcome
    FROM VALUES
        ('ended with a qualifying loss'),
        ('ended, loss not available'),
        ('sold (code 15)'),
        ('ended with another code'),
        ('recovered and still active'),
        ('unresolved: still delinquent'),
        ('unresolved: RA'),
        ('unresolved: XX')
        AS outcomes (outcome)
)

SELECT
    years.vintage,
    years.default_year,
    outcomes.outcome,
    'defaults' AS measure,
    'count' AS measure_type,
    CAST(COUNT(defaults.loan_key) AS DECIMAL(18, 2)) AS numerator,
    CAST(1 AS DECIMAL(18, 2)) AS denominator,
    CAST(COUNT(defaults.loan_key) AS INT) AS loans_behind,
    CAST(COUNT(defaults.loan_key) AS DECIMAL(18, 6)) AS value,
    FALSE AS low_observations,
    :run_id AS run_id,
    :release AS release,
    :data_cut_off AS data_cut_off
FROM years
CROSS JOIN outcomes
LEFT JOIN fact_default AS defaults
    ON
        years.vintage = defaults.vintage
        AND years.default_year = defaults.default_year
        AND outcomes.outcome = defaults.outcome
GROUP BY years.vintage, years.default_year, outcomes.outcome
