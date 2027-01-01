-- grain: loan with a loss value and exit code 02, 03, 09 or 15 | BRL-03, BRL-17
-- Zero and negative values (gains) stay. A missing value is never a loss of 0.
SELECT
    loans.loan_key,
    exits.vintage,
    IF(exits.exit_code = '15', 'code 15', 'main') AS loss_type,
    exits.exit_code,
    exits.actual_loss,
    exits.removal_upb,
    COALESCE(exits.exit_date, exits.report_month) AS loss_month,
    :run_id AS run_id
FROM silver_loan_performance AS exits
INNER JOIN dim_loan AS loans ON exits.loan_id = loans.loan_id
WHERE exits.exit_code IN ('02', '03', '09', '15') AND exits.actual_loss IS NOT NULL
