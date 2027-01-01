-- grain: vintage, segment, loan age, measure | BRL-05, BRL-10, BRL-15, TR-05 with the decisions O1 and O2
-- Every loan of the group stays in the denominator at every age, also after it has ended.
WITH members AS (
    SELECT
        loan_key,
        vintage,
        is_late_entry,
        CAST(MONTHS_BETWEEN(TRUNC(:data_cut_off, 'month'), first_payment_month) AS INT) + 1 AS age_at_cut_off,
        -- A loan counts in its own segment and in All (0).
        EXPLODE(ARRAY(0, segment_key)) AS segment_key
    FROM dim_loan
),

original_loans AS (
    SELECT
        vintage,
        segment_key,
        COUNT(*) AS loans,
        COUNT_IF(is_late_entry) AS late_entry_loans
    FROM members
    GROUP BY vintage, segment_key
),

-- The first age at which something changes for a loan: it defaults, or it cannot be that old yet.
changes AS (
    SELECT
        members.vintage,
        members.segment_key,
        GREATEST(defaults.default_loan_age, 1) AS loan_age,
        1 AS defaults,
        IF(defaults.outcome LIKE 'unresolved%', 1, 0) AS unresolved_defaults,
        0 AS loans_below_age
    FROM members
    INNER JOIN fact_default AS defaults ON members.loan_key = defaults.loan_key
    UNION ALL
    SELECT
        vintage,
        segment_key,
        GREATEST(age_at_cut_off + 1, 1) AS loan_age,
        0 AS defaults,
        0 AS unresolved_defaults,
        1 AS loans_below_age
    FROM members
),

changes_per_age AS (
    SELECT
        vintage,
        segment_key,
        loan_age,
        SUM(defaults) AS defaults,
        SUM(unresolved_defaults) AS unresolved_defaults,
        SUM(loans_below_age) AS loans_below_age
    FROM changes
    GROUP BY vintage, segment_key, loan_age
),

-- An age without a change needs a row too.
ages AS (
    SELECT
        vintage,
        EXPLODE(SEQUENCE(1, GREATEST(MAX(loan_age_calc), 1))) AS loan_age
    FROM fact_loan_month
    GROUP BY vintage
),

curve AS (
    SELECT
        ages.vintage,
        segments.segment_key,
        ages.loan_age,
        COALESCE(SUM(changes_per_age.defaults) OVER up_to_age, 0) AS defaults,
        COALESCE(SUM(changes_per_age.unresolved_defaults) OVER up_to_age, 0) AS unresolved_defaults,
        COALESCE(SUM(changes_per_age.loans_below_age) OVER up_to_age, 0) AS loans_below_age
    FROM ages
    CROSS JOIN dim_segment AS segments
    LEFT JOIN changes_per_age
        ON
            ages.vintage = changes_per_age.vintage
            AND segments.segment_key = changes_per_age.segment_key
            AND ages.loan_age = changes_per_age.loan_age
    WINDOW up_to_age AS (PARTITION BY ages.vintage, segments.segment_key ORDER BY ages.loan_age)
)

SELECT
    curve.vintage,
    curve.segment_key,
    curve.loan_age,
    'cumulative_default_rate' AS measure,
    'rate' AS measure_type,
    CAST(curve.defaults AS DECIMAL(18, 2)) AS numerator,
    CAST(COALESCE(original_loans.loans, 0) AS DECIMAL(18, 2)) AS denominator,
    CAST(COALESCE(original_loans.loans, 0) AS INT) AS loans_behind,
    CAST(curve.defaults / NULLIF(original_loans.loans, 0) AS DECIMAL(18, 6)) AS value,
    COALESCE(original_loans.loans, 0) < :low_observations AS low_observations,
    -- TR-05 asks for every loan of the vintage, so All (0) decides for every segment.
    MAX(curve.loans_below_age) OVER (PARTITION BY curve.vintage, curve.loan_age) = 0 AS age_complete,
    CAST(curve.loans_below_age AS INT) AS loans_below_age,
    CAST(COALESCE(original_loans.late_entry_loans, 0) AS INT) AS late_entry_loans,
    CAST(curve.unresolved_defaults AS INT) AS unresolved_defaults,
    :run_id AS run_id,
    :release AS release,
    :data_cut_off AS data_cut_off
FROM curve
LEFT JOIN original_loans
    ON curve.vintage = original_loans.vintage AND curve.segment_key = original_loans.segment_key
