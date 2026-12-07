
import unittest

from datetime import date, datetime, timedelta, timezone

from app.data.options import OptionContract, OptionQuote, OptionChain
from app.data.filters import (
    bid_ask_spread_pct,
    days_to_expiration,
    filter_chain,
)


class TestOptionFilters(unittest.TestCase):

    def setUp(self):
        self.today = date(2026, 12, 3)
        self.now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


        self.contracts = [
            self.make_quote(
                "SPY-CALL-600", "call", 600,
                volume=1200, open_interest=1000, dte=30
            ),
            self.make_quote(
                "SPY-PUT-590", "put", 590,
                volume=1500, open_interest=1500, dte=30
            ),
            self.make_quote(
                "SPY-CALL-610", "call", 610,
                volume=20, open_interest=1000, dte=30
            ),
            self.make_quote(
                "SPY-PUT-580", "put", 580,
                volume=1200, open_interest=1000,
                bid=1.00, ask=1.50, dte=30
            ),
            self.make_quote(
                "SPY-CALL-620", "call", 620,
                volume=1000, open_interest=1000, dte=5
            ),
            self.make_quote(
                "SPY-PUT-570", "put", 570,
                volume=1000, open_interest=1000, dte=75
            ),
            self.make_quote(
                "SPY-CALL-630", "call", 630,
                volume=1000, open_interest=1000,
                dte=30, age_seconds=60
            ),
        ]

        self.chain = OptionChain(
            underlying_symbol="SPY",
            underlying_price=605,
            as_of=self.now,
            contracts=self.contracts,
        )

    def make_quote(
        self,
        symbol,
        option_type,
        strike,
        volume,
        open_interest,
        bid=2.00,
        ask=2.10,
        dte=30,
        age_seconds=5,
    ):
        contract = OptionContract(
            underlying_symbol="SPY",
            contract_symbol=symbol,
            option_type=option_type,
            strike=strike,
            expiration=self.today + timedelta(days=dte),
        )

        return OptionQuote(
            contract=contract,
            bid=bid,
            ask=ask,
            volume=volume,
            open_interest=open_interest,
            quote_timestamp=self.now - timedelta(seconds=age_seconds),
        )

    def test_days_to_expiration(self):
        quote = self.contracts[0]
        self.assertEqual(
            days_to_expiration(quote, self.today),
            30,
        )

    def test_bid_ask_spread_percentage(self):
        quote = self.contracts[0]
        self.assertAlmostEqual(
            bid_ask_spread_pct(quote),
            4.8780487805,
            places=6,
        )

    def test_liquid_contracts_pass(self):
        result = filter_chain(
            self.chain,
            reference_date=self.today,
            now=self.now,
        )

        symbols = [q.contract.contract_symbol for q in result]

        self.assertIn("SPY-CALL-600", symbols)
        self.assertIn("SPY-PUT-590", symbols)

    def test_unknown_liquidity_rejected(self):
        for field in ("volume", "open_interest"):
            quote = self.make_quote(
                "SPY-UNKNOWN-LIQUIDITY",
                "call",
                600,
                volume=1200,
                open_interest=1000,
            )
            quote = quote.model_copy(update={field: None})

            chain = OptionChain(
                underlying_symbol="SPY",
                underlying_price=605,
                as_of=self.now,
                contracts=[quote],
            )

            result = filter_chain(
                chain,
                reference_date=self.today,
                min_volume=0,
                min_open_interest=0,
                now=self.now,
            )

            self.assertEqual(result, [], field)

    def test_low_volume_rejected(self):
        result = filter_chain(
            self.chain,
            reference_date=self.today,
            now=self.now,
        )

        symbols = [q.contract.contract_symbol for q in result]

        self.assertNotIn("SPY-CALL-610", symbols)

    def test_wide_spread_rejected(self):
        result = filter_chain(
            self.chain,
            reference_date=self.today,
            now=self.now,
        )

        symbols = [q.contract.contract_symbol for q in result]

        self.assertNotIn("SPY-PUT-580", symbols)

    def test_expiration_range(self):
        result = filter_chain(
            self.chain,
            reference_date=self.today,
            min_dte=20,
            max_dte=40,
            now=self.now,
        )

        symbols = [q.contract.contract_symbol for q in result]

        self.assertNotIn("SPY-CALL-620", symbols)
        self.assertNotIn("SPY-PUT-570", symbols)

    def test_option_type_filter(self):
        result = filter_chain(
            self.chain,
            reference_date=self.today,
            option_type="call",
            now=self.now,
        )

        self.assertTrue(
            all(q.contract.option_type == "call" for q in result)
        )

    def test_stale_quote_rejected(self):
        result = filter_chain(
            self.chain,
            reference_date=self.today,
            now=self.now,
        )

        symbols = [q.contract.contract_symbol for q in result]

        self.assertNotIn("SPY-CALL-630", symbols)

    def test_invalid_option_type(self):
        with self.assertRaises(ValueError):
            filter_chain(self.chain, option_type="stock")

    def test_invalid_dte_range(self):
        with self.assertRaises(ValueError):
            filter_chain(
                self.chain,
                min_dte=60,
                max_dte=7,
            )


if __name__ == "__main__":
    unittest.main()
