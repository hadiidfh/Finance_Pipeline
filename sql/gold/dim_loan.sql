-- grain: loan | BRL-08: segment by FICO and LTV at origination. R8: the key depends on the loan only.
WITH late_loans AS (
    SELECT DISTINCT loan_id
    FROM silver_loan_performance
    WHERE ARRAY_CONTAINS(error_tags, 'LATE_ENTRY')
)

SELECT
    XXHASH64(loans.loan_id) AS loan_key,
    loans.loan_id,
    loans.vintage,
    CASE
        WHEN loans.fico IS NULL OR loans.ltv IS NULL THEN 7
        ELSE
            IF(loans.ltv <= :ltv_limit, 0, 3)
            + CASE WHEN loans.fico < :fico_middle THEN 1 WHEN loans.fico < :fico_high THEN 2 ELSE 3 END
    END AS segment_key,
    COALESCE(loans.state, 'not available') AS state_key,
    loans.first_payment_month,
    -- O2: these loans may have defaulted before their first record.
    late_loans.loan_id IS NOT NULL AS is_late_entry
FROM silver_loan_origination AS loans
LEFT JOIN late_loans ON loans.loan_id = late_loans.loan_id
