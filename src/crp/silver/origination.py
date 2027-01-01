"""silver.loan_origination: one clean row per loan, with the tags of the data quality rules."""

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

from crp.common.layout import load_layout
from crp.common.settings import CONFIG_FOLDER, read_yaml
from crp.silver.companies import company_group
from crp.silver.parse import ORIGIN, checked_rate, months_from, without_codes
from crp.silver.rules import error_tags, find_rule, max_severity

KIND = "origination"


def clean_origination(rows: DataFrame) -> DataFrame:
    """Return the Silver table for rows that passed the quarantine."""
    rate_limit = find_rule("RATE_INVALID").limit["highest"]
    rows = without_codes(rows, KIND).withColumns(
        {
            **checked_rate("orig_rate", rate_limit),
            "is_harp": F.coalesce(F.col("harp_indicator") == "Y", F.lit(False)),
            "msa_missing_reason": F.when(F.col("msa").isNull(), F.lit("not_msa_or_unknown")),
            "seller_group": company_group("seller_name"),
        }
    )
    # Income is never published for loans of the relief program HARP, so their DTI is not "missing" (T-04).
    not_applicable = F.col("is_harp") & F.col("dti_missing_reason").isNotNull()
    rows = rows.withColumn(
        "dti_missing_reason",
        F.when(not_applicable, F.lit("not_applicable_harp")).otherwise(F.col("dti_missing_reason")),
    )
    tagged = rows.withColumn("error_tags", error_tags(KIND, conditions())).withColumn(
        "max_severity", max_severity(KIND)
    )
    return tagged.select(*_column_names(), "error_tags", "max_severity", *ORIGIN)


def conditions() -> dict[str, Column]:
    """Return one condition per tag. The limits come from config/dq_rules.yaml."""
    ltv, cltv, dti, harp = F.col("ltv"), F.col("cltv"), F.col("dti"), F.col("is_harp")
    limit = find_rule("LTV_OUT_OF_RANGE").limit
    from_quarter = F.concat(F.col("vintage"), F.substring("loan_id", 4, 2)) >= limit["wide_from"]
    wide = ~ltv.between(*limit["wide"]) | ~cltv.between(*limit["wide"])
    narrow = ~ltv.between(*limit["ltv"]) | ~cltv.between(*limit["cltv"])
    year_in_id = F.substring("loan_id", 2, 2)
    return {
        "INVALID_LOAN_ID": ~F.col("loan_id").rlike(r"^[FA]\d{2}Q[1-4]\d{7}$")
        | (year_in_id != F.format_string("%02d", F.col("vintage") % 100)),
        "FICO_MISSING": F.col("fico").isNull(),
        "DTI_MISSING": dti.isNull() & ~harp,
        "DTI_NOT_APPLICABLE": dti.isNull() & harp,
        "LTV_MISSING": ltv.isNull(),
        "CLTV_MISSING": cltv.isNull(),
        "LTV_OUT_OF_RANGE": F.when(harp | from_quarter, wide).otherwise(narrow),
        "RATE_INVALID": F.col("orig_rate_missing_reason") == "out_of_range",
        "UPB_NEGATIVE": F.col("orig_upb") < 0,
        "CATEGORY_MISMATCH": not_in_list(find_rule("CATEGORY_MISMATCH").limit[KIND]),
        "STATE_NO_SERIES": ~F.col("state").isin(states_with_series()),
        "NAME_VARIANT": F.col("seller_group") != F.col("seller_name"),
        "TERM_DATE_MISMATCH": (F.col("first_payment_month") >= F.col("maturity_month"))
        | (F.col("orig_term") != months_from("first_payment_month", "maturity_month") + 1),
        "CLTV_BELOW_LTV": cltv < ltv,
        "MI_EXPECTED": (ltv > find_rule("MI_EXPECTED").limit["ltv_above"]) & (F.col("mi_pct") == 0) & ~harp,
    }


def not_in_list(lists: dict[str, list]) -> Column:
    """Return whether any of the columns holds a value that is not published. Empty values are not compared."""
    wrong = [F.coalesce(~F.col(name).isin(values), F.lit(False)) for name, values in lists.items()]
    return F.greatest(*wrong)


def states_with_series() -> list[str]:
    return [entry["state"] for entry in read_yaml(CONFIG_FOLDER / "state_fips.yaml") if entry["unemployment_series"]]


def _column_names() -> list[str]:
    """Return the columns of the layout, each followed by its raw value and its reason."""
    names = []
    for column in load_layout()[KIND]:
        if column.leave_out:
            continue
        name = column.silver_name
        names += [name]
        names += [f"{name}_raw"] if name == "orig_rate" else []
        names += [f"{name}_missing_reason"] if column.missing_code or name in ("orig_rate", "msa") else []
        names += ["seller_group"] if name == "seller_name" else []
    return names
