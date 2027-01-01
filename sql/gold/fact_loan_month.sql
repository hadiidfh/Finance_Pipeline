-- grain: loan, month | BRL-02, BRL-11, BRL-14
SELECT
    loans.loan_key,
    months.report_month AS month_key,
    months.vintage,
    months.status_code,
    months.months_delinquent,
    months.loan_age_calc,
    months.current_upb AS upb,
    months.assistance_plan,
    months.plan_available,
    months.exit_code,
    :run_id AS run_id
FROM silver_loan_performance AS months
INNER JOIN dim_loan AS loans ON months.loan_id = loans.loan_id
