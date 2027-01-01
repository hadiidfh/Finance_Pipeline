-- grain: segment | BRL-08: six groups by LTV and FICO. All and Unknown make the totals complete.
WITH names AS (
    SELECT
        CONCAT('LTV up to ', :ltv_limit) AS low_ltv,
        CONCAT('LTV above ', :ltv_limit) AS high_ltv,
        CONCAT('FICO below ', :fico_middle) AS low_fico,
        CONCAT('FICO ', :fico_middle, ' to ', :fico_high - 1) AS middle_fico,
        CONCAT('FICO ', :fico_high, ' and above') AS high_fico
)

SELECT
    STACK(
        8,
        0, 'All',
        1, CONCAT(low_ltv, ', ', low_fico),
        2, CONCAT(low_ltv, ', ', middle_fico),
        3, CONCAT(low_ltv, ', ', high_fico),
        4, CONCAT(high_ltv, ', ', low_fico),
        5, CONCAT(high_ltv, ', ', middle_fico),
        6, CONCAT(high_ltv, ', ', high_fico),
        7, 'Unknown (FICO or LTV missing)'
    ) AS (segment_key, segment_name)
FROM names
