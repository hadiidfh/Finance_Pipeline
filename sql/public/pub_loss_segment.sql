-- grain: vintage, segment, loss type, measure | BRL-18, AC-36
-- hidden_values holds the rows that the public filter hides. A hidden row keeps its name and loses every number.
WITH marked AS (
    SELECT
        agg.*,
        hidden.measure IS NOT NULL AS is_hidden
    FROM agg_loss_segment AS agg
    LEFT JOIN hidden_values AS hidden
        ON
            agg.vintage = hidden.vintage
            AND agg.segment_key = hidden.segment_key
            AND agg.loss_type = hidden.loss_type
            AND agg.measure = hidden.measure
)

SELECT
    vintage,
    segment_key,
    loss_type,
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
