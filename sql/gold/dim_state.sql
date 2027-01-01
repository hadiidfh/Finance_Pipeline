-- grain: state or territory | T-16. listed_states comes from config/state_fips.yaml.
SELECT
    state_key,
    state_name,
    has_unemployment_series
FROM listed_states
UNION ALL
-- A code that is not in the list keeps its loans in every total.
SELECT DISTINCT
    COALESCE(loans.state, 'not available') AS state_key,
    'not in the list of states' AS state_name,
    FALSE AS has_unemployment_series
FROM silver_loan_origination AS loans
LEFT ANTI JOIN listed_states ON loans.state = listed_states.state_key
