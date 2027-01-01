-- grain: vintage, segment, loan age, measure | BRL-18, AC-36
-- hidden_values holds the rows that the public filter hides. A hidden row keeps its name and loses every number.
WITH marked AS (
    SELECT
        agg.*,
        hidden.measure IS NOT NULL AS is_hidden
    FROM agg_default_curve AS agg
    LEFT JOIN hidden_values AS hidden
        ON
            agg.vintage = hidden.vintage
            AND agg.segment_key = hidden.segment_key
            AND agg.loan_age = hidden.loan_age
            AND agg.measure = hidden.measure
)

SELECT
    vintage,
    segment_key,
    loan_age,
    measure,
    measure_type,
    IF(is_hidden, NULL, numerator) AS numerator,
    IF(is_hidden, NULL, denominator) AS denominator,
    IF(is_hidden, NULL, loans_behind) AS loans_behind,
    IF(is_hidden, NULL, value) AS value,
    IF(is_hidden, NULL, low_observations) AS low_observations,
    age_complete,
    IF(is_hidden, NULL, loans_below_age) AS loans_below_age,
    IF(is_hidden, NULL, late_entry_loans) AS late_entry_loans,
    IF(is_hidden, NULL, unresolved_defaults) AS unresolved_defaults,
    is_hidden,
    run_id,
    release,
    data_cut_off
FROM marked
