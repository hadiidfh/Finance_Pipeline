-- grain: exit code | BRL-16. Names: Freddie Mac user guide, Zero Balance Code.
WITH listed_codes AS (
    SELECT
        exit_code,
        exit_name
    FROM VALUES
        ('01', 'Prepaid or matured'),
        ('02', 'Third party sale'),
        ('03', 'Short sale or charge-off'),
        ('09', 'Property taken over (REO)'),
        ('15', 'Whole loan sale'),
        ('16', 'Reperforming loan securitization'),
        ('96', 'Defect confirmed before a credit event'),
        ('not ended', 'Not ended')
        AS codes (exit_code, exit_name)
)

SELECT
    exit_code,
    exit_name
FROM listed_codes
UNION ALL
-- A code that is not in the user guide keeps its loans in every total.
SELECT DISTINCT
    months.exit_code,
    'not in the user guide' AS exit_name
FROM silver_loan_performance AS months
LEFT ANTI JOIN listed_codes ON months.exit_code = listed_codes.exit_code
WHERE months.exit_code IS NOT NULL
