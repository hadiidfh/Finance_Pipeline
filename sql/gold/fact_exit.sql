-- grain: loan, ended or not | BRL-16
-- A row after the exit does not undo it, so the last row with an exit code counts.
WITH exits AS (
    SELECT
        loan_id,
        MAX_BY(exit_code, report_month) AS exit_code,
        MAX_BY(COALESCE(exit_date, report_month), report_month) AS exit_month
    FROM silver_loan_performance
    WHERE exit_code IS NOT NULL
    GROUP BY loan_id
)

SELECT
    loans.loan_key,
    loans.vintage,
    COALESCE(exits.exit_code, 'not ended') AS exit_code,
    exits.exit_month,
    :run_id AS run_id
FROM dim_loan AS loans
LEFT JOIN exits ON loans.loan_id = exits.loan_id
