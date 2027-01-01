# Commands of the README, section "Run it with made-up data", second block
# ---- Run it with made-up data, block 2
cp .env.example .env                         # then choose your own two storage keys in .env
set -a; source .env; set +a
python tools/get_jars.py                     # now all Java libraries, about 665 MB
docker compose -f compose.yaml -f compose.dev.yaml up --detach --wait
python -m crp add-raw --env dev --from ~/made-up-data
python -m crp run --env dev
docker compose -f compose.yaml -f compose.dev.yaml down

# Steps of the run, from its log
check-files       succeeded  rows in   6548  rows out   6548   13.6 s
produce           succeeded  rows in   6548  rows out   6548    8.1 s
load-bronze       succeeded  rows in      -  rows out   6548   13.5 s
fetch-bls         succeeded  rows in      -  rows out  11934    0.1 s
load-economic     succeeded  rows in  12951  rows out  12951    2.3 s
build-silver      succeeded  rows in   6548  rows out   6515   14.1 s
check-silver      succeeded  rows in      -  rows out      -   16.3 s
build-dimensions  succeeded  rows in    570  rows out    570    4.5 s
build-facts       succeeded  rows in   5945  rows out   5945    5.8 s
build-measures    succeeded  rows in   5945  rows out   6653   12.7 s
check-gold        succeeded  rows in      -  rows out      -   19.4 s
build-public      succeeded  rows in   6653  rows out   6653   12.2 s
export            succeeded  rows in  14615  rows out  14615   23.0 s
close-run         succeeded  rows in      -  rows out      -    1.7 s

# KPIs
KPI-01 passed: 100.0%: 56 of 56 critical checks passed. Target 100%
KPI-02 no result: Not measured: no earlier run with the same files
KPI-03 passed: 3 of 3 vintages are loaded and reconciled (2007, 2015, 2020)
KPI-04 passed: 3 of 3 vintages have all measures (2007, 2015, 2020)
KPI-05 passed: 100.00%: 5345 of 5345 active loan-months with a published rate have it. 35 have none: no series for PR; nothing published for 2025-10

run_finished: succeeded, 14 steps
