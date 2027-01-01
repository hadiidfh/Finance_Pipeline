"""Choose 20 defaults for the owner's hand check (AC-14, docs/hand-checks.md) and write them to a private file.

    python tools/choose_defaults.py --env prod --out FILE.csv

The same data always gives the same choice, so nobody can pick the easy cases. The file holds loan IDs. That is why it
is refused inside the repository, and why nothing about a loan is printed.
"""

import argparse
import csv
import sys
from pathlib import Path

from pyspark.sql import Row, Window
from pyspark.sql import functions as F

from crp.common.context import SOURCES, Context
from crp.common.settings import ENVIRONMENTS, REPOSITORY, load_settings

NUMBER = 20
FROM_PIPELINE = ("vintage", "loan_id", "default_month", "forbearance_group", "outcome", "led_to_loss")
BY_HAND = ("default_month_by_hand", "outcome_by_hand", "same")


def choose(ctx: Context) -> list[Row]:
    """Take the vintages in turn, and the loans of each vintage in the order of a checksum."""
    loans = ctx.tables.read("gold.dim_loan").select("loan_key", "loan_id")
    place = F.row_number().over(Window.partitionBy("vintage").orderBy(F.sha2("loan_id", 256)))
    defaults = ctx.tables.read("gold.fact_default").join(loans, "loan_key").withColumn("place", place)
    return defaults.orderBy("place", "vintage").select(*FROM_PIPELINE).limit(NUMBER).collect()


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Choose 20 defaults for the hand check. Prints no loan.")
    parser.add_argument("--env", choices=ENVIRONMENTS, default="dev")
    parser.add_argument("--source", choices=SOURCES, default="kafka")
    parser.add_argument("--out", type=Path, required=True, help="a new CSV file in your private folder")
    options = parser.parse_args(arguments)
    target = options.out.expanduser().resolve()
    if target.is_relative_to(REPOSITORY.resolve()):
        parser.error("the file will hold loan IDs, so it must be outside the repository")
    if target.exists():
        parser.error("the file is already there, and it may hold your results")
    settings = load_settings(options.env)
    rows = choose(Context(settings, "hand-check", settings.vintages, source=options.source))
    with target.open("x", encoding="utf-8", newline="") as file:
        form = csv.writer(file)
        form.writerow((*FROM_PIPELINE, *BY_HAND))
        form.writerows((*row, *("" for _ in BY_HAND)) for row in rows)
    print(f"{len(rows)} defaults written to {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
