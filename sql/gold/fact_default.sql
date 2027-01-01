-- grain: defaulted loan | BRL-01, BRL-09, BRL-11, BRL-13, BRL-16, BRL-17
WITH defaults AS (
    SELECT
        loan_key,
        vintage,
        MIN(month_key) AS default_month,
        MIN_BY(loan_age_calc, month_key) AS default_loan_age,
        MIN_BY(plan_available, month_key) AS plan_available,
        MIN_BY(assistance_plan, month_key) AS assistance_plan
    FROM fact_loan_month
    WHERE months_delinquent >= 3 OR exit_code IN ('02', '03', '09')
    GROUP BY loan_key, vintage
),

last_months AS (
    SELECT
        loan_key,
        MAX_BY(status_code, month_key) AS status_code,
        MAX_BY(months_delinquent, month_key) AS months_delinquent
    FROM fact_loan_month
    GROUP BY loan_key
)

SELECT
    defaults.loan_key,
    defaults.vintage,
    defaults.default_month,
    YEAR(defaults.default_month) AS default_year,
    defaults.default_loan_age,
    CASE
        WHEN NOT defaults.plan_available THEN 'not available'
        WHEN defaults.assistance_plan = 'F' THEN 'during forbearance'
        ELSE 'outside forbearance'
    END AS forbearance_group,
    CASE
        WHEN losses.loss_type = 'main' THEN 'ended with a qualifying loss'
        WHEN exits.exit_code IN ('02', '03', '09') THEN 'ended, loss not available'
        WHEN exits.exit_code = '15' THEN 'sold (code 15)'
        WHEN exits.exit_code <> 'not ended' THEN 'ended with another code'
        WHEN last_months.status_code = 'RA' THEN 'unresolved: RA'
        WHEN last_months.status_code = 'XX' THEN 'unresolved: XX'
        WHEN last_months.months_delinquent = 0 THEN 'recovered and still active'
        ELSE 'unresolved: still delinquent'
    END AS outcome,
    COALESCE(losses.loss_type = 'main' AND losses.actual_loss > 0, FALSE) AS led_to_loss,
    :run_id AS run_id
FROM defaults
INNER JOIN fact_exit AS exits ON defaults.loan_key = exits.loan_key
INNER JOIN last_months ON defaults.loan_key = last_months.loan_key
LEFT JOIN fact_loss AS losses ON defaults.loan_key = losses.loan_key
