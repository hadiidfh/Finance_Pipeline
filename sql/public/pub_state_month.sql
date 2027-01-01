-- grain: state, month, measure | BRL-18, AC-36
-- hidden_values holds the rows that the public filter hides. A hidden row keeps its name and loses every number.
-- public_months holds the months of the public version: it starts when enough loans are active (D31).
WITH marked AS (
    SELECT
        agg.*,
        hidden.measure IS NOT NULL AS is_hidden
    FROM agg_state_month AS agg
    LEFT SEMI JOIN public_months AS months ON agg.month_key = months.month_key
    LEFT JOIN hidden_values AS hidden
        ON
            agg.state_key = hidden.state_key
            AND agg.month_key = hidden.month_key
            AND agg.measure = hidden.measure
)

SELECT
    state_key,
    month_key,
    measure,
    measure_type,
    IF(is_hidden, NULL, numerator) AS numerator,
    IF(is_hidden, NULL, denominator) AS denominator,
    IF(is_hidden, NULL, loans_behind) AS loans_behind,
    IF(is_hidden, NULL, value) AS value,
    IF(is_hidden, NULL, low_observations) AS low_observations,
    is_hidden,
    run_id,
    release,
    data_cut_off
FROM marked
