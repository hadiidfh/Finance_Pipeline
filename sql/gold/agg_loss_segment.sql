-- grain: vintage, segment, loss type, measure | BRL-03, BRL-04, BRL-10, BRL-17
-- Only loans with a loss value count. Credit exits without one are shown on their own and never as a loss of 0.
WITH members AS (
    SELECT
        loans.loan_key,
        loans.vintage,
        exits.exit_code,
        -- A loan counts in its own segment and in All (0).
        EXPLODE(ARRAY(0, loans.segment_key)) AS segment_key
    FROM dim_loan AS loans
    INNER JOIN fact_exit AS exits ON loans.loan_key = exits.loan_key
),

vintages AS (
    SELECT DISTINCT vintage FROM dim_loan
),

totals AS (
    SELECT
        vintages.vintage,
        segments.segment_key,
        CAST(1 AS DECIMAL(18, 2)) AS one,
        CAST(COUNT_IF(losses.loss_type = 'main') AS DECIMAL(18, 2)) AS main_loans,
        CAST(SUM(IF(losses.loss_type = 'main', losses.actual_loss, 0)) AS DECIMAL(18, 2)) AS main_loss,
        CAST(SUM(IF(losses.loss_type = 'main', losses.removal_upb, 0)) AS DECIMAL(18, 2)) AS main_balance,
        CAST(
            COUNT_IF(members.exit_code IN ('02', '03', '09') AND losses.loan_key IS NULL) AS DECIMAL(18, 2)
        ) AS exits_without_loss,
        CAST(COUNT_IF(losses.loss_type = 'code 15') AS DECIMAL(18, 2)) AS code_15_loans,
        CAST(SUM(IF(losses.loss_type = 'code 15', losses.actual_loss, 0)) AS DECIMAL(18, 2)) AS code_15_loss
    FROM vintages
    CROSS JOIN dim_segment AS segments
    LEFT JOIN members ON vintages.vintage = members.vintage AND segments.segment_key = members.segment_key
    LEFT JOIN fact_loss AS losses ON members.loan_key = losses.loan_key
    GROUP BY vintages.vintage, segments.segment_key
),

measures AS (
    SELECT
        vintage,
        segment_key,
        STACK(
            7,
            'main', 'total_loss', 'total', main_loss, one, main_loans,
            'main', 'average_loss', 'average', main_loss, main_loans, main_loans,
            'main', 'severity', 'severity', main_loss, main_balance, main_loans,
            'main', 'loans_with_loss', 'count', main_loans, one, main_loans,
            'main', 'credit_exits_without_loss', 'count', exits_without_loss, one, exits_without_loss,
            'code 15', 'total_loss', 'total', code_15_loss, one, code_15_loans,
            'code 15', 'loans_with_loss', 'count', code_15_loans, one, code_15_loans
        ) AS (loss_type, measure, measure_type, numerator, denominator, loans_behind)
    FROM totals
)

SELECT
    vintage,
    segment_key,
    loss_type,
    measure,
    measure_type,
    numerator,
    denominator,
    CAST(loans_behind AS INT) AS loans_behind,
    CAST(numerator / NULLIF(denominator, 0) AS DECIMAL(18, 6)) AS value,
    measure_type IN ('average', 'severity') AND loans_behind < :low_observations AS low_observations,
    :run_id AS run_id,
    :release AS release,
    :data_cut_off AS data_cut_off
FROM measures
