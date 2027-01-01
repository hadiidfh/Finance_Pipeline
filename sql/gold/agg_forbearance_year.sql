-- grain: vintage, year, forbearance group, measure | BRL-11, BRL-12, BRL-13, BRL-17
-- Defaults and losses belong to the year of the default month. Loans in forbearance belong to the calendar year.
WITH years AS (
    SELECT
        months.vintage,
        YEAR(months.month_key) AS year,
        BOOL_OR(months.plan_available) AS plan_available,
        COUNT(DISTINCT IF(months.assistance_plan = 'F', months.loan_key, NULL)) AS loans,
        COUNT(
            DISTINCT IF(months.assistance_plan = 'F' AND calendar.in_covid_policy_period, months.loan_key, NULL)
        ) AS covid_loans
    FROM fact_loan_month AS months
    INNER JOIN dim_month AS calendar ON months.month_key = calendar.month_key
    GROUP BY months.vintage, YEAR(months.month_key)
),

forbearance_groups AS (
    SELECT forbearance_group
    FROM
        VALUES ('during forbearance'), ('outside forbearance'), ('not available')
            AS forbearance_groups (forbearance_group)
),

defaults_per_group AS (
    SELECT
        years.vintage,
        years.year,
        forbearance_groups.forbearance_group,
        CAST(COUNT(defaults.loan_key) AS DECIMAL(18, 2)) AS defaults,
        CAST(COUNT_IF(defaults.led_to_loss) AS DECIMAL(18, 2)) AS defaults_led_to_loss,
        CAST(COALESCE(SUM(losses.actual_loss), 0) AS DECIMAL(18, 2)) AS net_loss,
        CAST(COUNT(losses.loan_key) AS DECIMAL(18, 2)) AS loans_with_loss
    FROM years
    CROSS JOIN forbearance_groups
    LEFT JOIN fact_default AS defaults
        ON
            years.vintage = defaults.vintage
            AND years.year = defaults.default_year
            AND forbearance_groups.forbearance_group = defaults.forbearance_group
    LEFT JOIN fact_loss AS losses ON defaults.loan_key = losses.loan_key AND losses.loss_type = 'main'
    GROUP BY years.vintage, years.year, forbearance_groups.forbearance_group
),

-- Before 2014 the plan was not published. Denominator 0 keeps the value empty, because "0 loans" would be wrong.
loans_per_year AS (
    SELECT
        vintage,
        year,
        IF(plan_available, 'in forbearance', 'not available') AS forbearance_group,
        CAST(IF(plan_available, 1, 0) AS DECIMAL(18, 2)) AS one_if_available,
        CAST(IF(plan_available, loans, 0) AS DECIMAL(18, 2)) AS loans,
        CAST(IF(plan_available, covid_loans, 0) AS DECIMAL(18, 2)) AS covid_loans
    FROM years
),

measures AS (
    SELECT
        vintage,
        year,
        forbearance_group,
        STACK(
            3,
            'defaults', 'count', defaults, CAST(1 AS DECIMAL(18, 2)), defaults,
            'defaults_led_to_loss', 'count', defaults_led_to_loss, CAST(1 AS DECIMAL(18, 2)), defaults_led_to_loss,
            'net_loss', 'total', net_loss, CAST(1 AS DECIMAL(18, 2)), loans_with_loss
        ) AS (measure, measure_type, numerator, denominator, loans_behind)
    FROM defaults_per_group
    UNION ALL
    SELECT
        vintage,
        year,
        forbearance_group,
        STACK(
            2,
            'loans_in_forbearance', 'count', loans, one_if_available, loans,
            'loans_in_forbearance_covid_period', 'count', covid_loans, one_if_available, covid_loans
        ) AS (measure, measure_type, numerator, denominator, loans_behind)
    FROM loans_per_year
)

SELECT
    vintage,
    year,
    forbearance_group,
    measure,
    measure_type,
    numerator,
    denominator,
    CAST(loans_behind AS INT) AS loans_behind,
    CAST(numerator / NULLIF(denominator, 0) AS DECIMAL(18, 6)) AS value,
    FALSE AS low_observations,
    :run_id AS run_id,
    :release AS release,
    :data_cut_off AS data_cut_off
FROM measures
