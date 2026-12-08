"""Market-data quality failures during opportunity discovery."""

from app.data.market_data_quality import ChainQualityResult


class OpportunityMarketDataQualityError(RuntimeError):
    """An option chain failed discovery quality requirements."""

    def __init__(self, result: ChainQualityResult):
        if not isinstance(result, ChainQualityResult):
            raise TypeError(
                "result must be a ChainQualityResult."
            )

        if result.eligible:
            raise ValueError(
                "An eligible chain cannot produce a quality error."
            )

        self.result = result

        reasons = ", ".join(
            reason.value
            for reason in result.reasons
        )

        if not reasons:
            reasons = "no_eligible_underlying_observation"

        super().__init__(
            f"Market-data quality requirements failed: {reasons}."
        )
