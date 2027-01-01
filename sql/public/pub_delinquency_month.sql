-- grain: vintage, month, measure | BRL-18, AC-36
-- hidden_values holds the rows that the public filter hides. A hidden row keeps its name and loses every number.
-- public_months holds the months of the public version: it starts when enough loans are active (D31).
-- A balance rate never shows its dollars: with them a reader could work out the balance of a few loans.
WITH marked AS (
    SELECT
        agg.*,
        hidden.measure IS NOT NULL AS is_hidden,
        agg.measure IN ('rate_30_plus_balance', 'rate_90_plus_balance') AS is_balance_rate
    FROM agg_delinquency_month AS agg
    LEFT SEMI JOIN public_months AS months ON agg.month_key = months.month_key
    LEFT JOIN hidden_values AS hidden
        ON
            agg.vintage = hidden.vintage
            AND agg.month_key = hidden.month_key
            AND agg.measure = hidden.measure
)

SELECT
    vintage,
    month_key,
    measure,
    measure_type,
    IF(is_hidden OR is_balance_rate, NULL, numerator) AS numerator,
    IF(is_hidden OR is_balance_rate, NULL, denominator) AS denominator,
    IF(is_hidden, NULL, loans_behind) AS loans_behind,
    IF(is_hidden, NULL, value) AS value,
    IF(is_hidden, NULL, low_observations) AS low_observations,
    is_hidden,
    run_id,
    release,
    data_cut_off
FROM marked
