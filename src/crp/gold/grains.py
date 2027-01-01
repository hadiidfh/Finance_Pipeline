"""The Gold tables and the columns that name one row (Technical Design §6.3). They are built in this order."""

DIMENSIONS: dict[str, tuple[str, ...]] = {
    "dim_segment": ("segment_key",),
    "dim_month": ("month_key",),
    "dim_state": ("state_key",),
    "dim_exit_code": ("exit_code",),
    "dim_loan": ("loan_key",),
}
# fact_default reads the other three.
LOAN_FACTS: dict[str, tuple[str, ...]] = {
    "fact_loan_month": ("loan_key", "month_key"),
    "fact_exit": ("loan_key",),
    "fact_loss": ("loan_key",),
    "fact_default": ("loan_key",),
}
ECONOMY: dict[str, tuple[str, ...]] = {"fact_state_economy_month": ("state_key", "month_key")}
# The key of a measure is its grain plus the column `measure` (R1).
MEASURES: dict[str, tuple[str, ...]] = {
    "agg_delinquency_month": ("vintage", "month_key"),
    "agg_default_curve": ("vintage", "segment_key", "loan_age"),
    "agg_loss_segment": ("vintage", "segment_key", "loss_type"),
    "agg_exit": ("vintage", "exit_code"),
    "agg_default_outcome": ("vintage", "default_year", "outcome"),
    "agg_forbearance_year": ("vintage", "year", "forbearance_group"),
    "agg_state_month": ("state_key", "month_key"),
}
