
import unittest

from datetime import date, datetime, timezone

from pydantic import ValidationError

from app.data.options import OptionContract, OptionQuote, OptionChain


class TestOptionData(unittest.TestCase):

    def setUp(self):
        self.contract = OptionContract(
            underlying_symbol="spy",
            contract_symbol="spy-test-call",
            option_type="call",
            strike=600,
            expiration=date(2027, 1, 15),
        )

        self.quote = OptionQuote(
            contract=self.contract,
            bid=4.50,
            ask=4.70,
            last=4.60,
            bid_size=20,
            ask_size=15,
            volume=1200,
            open_interest=8500,
            implied_volatility=0.22,
            underlying_price=605.00,
            quote_timestamp=datetime.now(timezone.utc),
            source="test",
        )

    def test_contract_symbol_normalization(self):
        self.assertEqual(self.contract.underlying_symbol, "SPY")
        self.assertEqual(self.contract.contract_symbol, "SPY-TEST-CALL")

    def test_valid_quote(self):
        self.assertAlmostEqual(self.quote.bid, 4.50)
        self.assertAlmostEqual(self.quote.ask, 4.70)
        self.assertEqual(self.quote.volume, 1200)

    def test_missing_liquidity_defaults_to_unknown(self):
        quote = OptionQuote(
            contract=self.contract,
            bid=1.00,
            ask=1.10,
            quote_timestamp=datetime.now(timezone.utc),
        )

        self.assertIsNone(quote.volume)
        self.assertIsNone(quote.open_interest)

    def test_reject_negative_volume(self):
        with self.assertRaises(ValidationError):
            OptionQuote(
                contract=self.contract,
                bid=1.00,
                ask=1.10,
                volume=-1,
                quote_timestamp=datetime.now(timezone.utc),
            )

    def test_reject_negative_open_interest(self):
        with self.assertRaises(ValidationError):
            OptionQuote(
                contract=self.contract,
                bid=1.00,
                ask=1.10,
                open_interest=-1,
                quote_timestamp=datetime.now(timezone.utc),
            )

    def test_reject_negative_bid(self):
        with self.assertRaises(ValidationError):
            OptionQuote(
                contract=self.contract,
                bid=-1,
                ask=1,
                quote_timestamp=datetime.now(timezone.utc),
            )

    def test_reject_crossed_market(self):
        with self.assertRaises(ValidationError):
            OptionQuote(
                contract=self.contract,
                bid=5.00,
                ask=4.00,
                quote_timestamp=datetime.now(timezone.utc),
            )

    def test_reject_naive_timestamp(self):
        with self.assertRaises(ValidationError):
            OptionQuote(
                contract=self.contract,
                bid=4.50,
                ask=4.70,
                quote_timestamp=datetime.now(),
            )

    def test_valid_chain(self):
        chain = OptionChain(
            underlying_symbol="SPY",
            underlying_price=605.00,
            as_of=datetime.now(timezone.utc),
            contracts=[self.quote],
        )

        self.assertEqual(chain.underlying_symbol, "SPY")
        self.assertEqual(len(chain.contracts), 1)

    def test_reject_wrong_underlying(self):
        with self.assertRaises(ValidationError):
            OptionChain(
                underlying_symbol="QQQ",
                underlying_price=500.00,
                as_of=datetime.now(timezone.utc),
                contracts=[self.quote],
            )

    def test_reject_duplicate_contracts(self):
        with self.assertRaises(ValidationError):
            OptionChain(
                underlying_symbol="SPY",
                underlying_price=605.00,
                as_of=datetime.now(timezone.utc),
                contracts=[self.quote, self.quote],
            )


if __name__ == "__main__":
    unittest.main()
