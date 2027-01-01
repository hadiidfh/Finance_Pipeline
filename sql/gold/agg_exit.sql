-- grain: vintage, exit code, measure | BRL-16, FR-16: ended loans per code and loans that have not ended
WITH vintages AS (
    SELECT DISTINCT vintage FROM dim_loan
)

SELECT
    vintages.vintage,
    codes.exit_code,
    'loans' AS measure,
    'count' AS measure_type,
    CAST(COUNT(exits.loan_key) AS DECIMAL(18, 2)) AS numerator,
    CAST(1 AS DECIMAL(18, 2)) AS denominator,
    CAST(COUNT(exits.loan_key) AS INT) AS loans_behind,
    CAST(COUNT(exits.loan_key) AS DECIMAL(18, 6)) AS value,
    FALSE AS low_observations,
    :run_id AS run_id,
    :release AS release,
    :data_cut_off AS data_cut_off
FROM vintages
CROSS JOIN dim_exit_code AS codes
LEFT JOIN fact_exit AS exits ON vintages.vintage = exits.vintage AND codes.exit_code = exits.exit_code
GROUP BY vintages.vintage, codes.exit_code
