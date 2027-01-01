"""config/columns.yaml follows the published layout (build specification §5.1 and rule T-03)."""

from crp.common.layout import field_position, load_layout

ORIGINATION = """
    fico first_payment_date first_time_homebuyer maturity_date msa mi_pct units occupancy cltv dti orig_upb ltv
    orig_rate channel prepay_penalty amortization_type state property_type postal_code loan_id loan_purpose
    orig_term num_borrowers seller_name super_conforming pre_harp_loan_id special_program harp_indicator
    valuation_method interest_only vantage_score""".split()
PERFORMANCE = """
    loan_id report_month current_upb status_code source_loan_age remaining_months defect_settlement_date
    modification_flag exit_code exit_date current_rate non_interest_upb last_paid_due_date mi_recoveries
    net_sales_proceeds non_mi_recoveries total_expenses legal_costs maintenance_costs taxes_insurance
    misc_expenses actual_loss cum_mod_cost step_rate_flag payment_deferral_flag eltv removal_upb
    accrued_interest disaster_flag assistance_plan current_mod_cost interest_bearing_upb mi_cancel_flag
    servicer_name cramdown_cost""".split()
# T-03: only these columns have a code for "not available".
MISSING_CODES = {
    "fico": "9999",
    "vantage_score": "9999",
    **dict.fromkeys(("mi_pct", "cltv", "dti", "ltv", "eltv"), "999"),
    **dict.fromkeys(("units", "property_type", "num_borrowers"), "99"),
    **dict.fromkeys(("first_time_homebuyer", "occupancy", "channel", "loan_purpose"), "9"),
    "postal_code": "000",
}


def test_the_columns_are_in_the_published_order() -> None:
    layout = load_layout()
    assert [column.name for column in layout["origination"]] == ORIGINATION
    assert [column.name for column in layout["performance"]] == PERFORMANCE
    assert (len(ORIGINATION), len(PERFORMANCE)) == (31, 35)


def test_the_codes_for_missing_values() -> None:
    columns = [column for kind in load_layout().values() for column in kind]
    assert {column.name: column.missing_code for column in columns if column.missing_code} == MISSING_CODES


def test_only_the_vantage_score_is_left_out() -> None:
    assert [column.name for column in load_layout()["origination"] if column.leave_out] == ["vantage_score"]
    assert not any(column.leave_out for column in load_layout()["performance"])


def test_amounts_are_decimals_and_codes_stay_text() -> None:
    types = {column.name: column.type for kind in load_layout().values() for column in kind}
    assert {types[name] for name in ("actual_loss", "removal_upb", "current_upb", "orig_upb")} == {"money"}
    assert {types[name] for name in ("status_code", "exit_code", "postal_code", "property_type")} == {"text"}


def test_positions_count_from_zero() -> None:
    assert field_position("performance", "loan_id") == 0
    assert field_position("origination", "loan_id") == 19
