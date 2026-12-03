
import unittest

from app.analytics.spreads import analyze_spread


class TestSpreadCalculations(unittest.TestCase):

    def test_bull_put_credit(self):
        result = analyze_spread(
            "bull_put", 95, 100, 0.50, 2.00
        )

        self.assertAlmostEqual(result.max_profit, 150)
        self.assertAlmostEqual(result.max_loss, 350)
        self.assertAlmostEqual(result.breakeven, 98.50)

        self.assertAlmostEqual(result.expiration_pnl(100), 150)
        self.assertAlmostEqual(result.expiration_pnl(95), -350)

    def test_bear_call_credit(self):
        result = analyze_spread(
            "bear_call", 105, 100, 0.50, 2.00
        )

        self.assertAlmostEqual(result.max_profit, 150)
        self.assertAlmostEqual(result.max_loss, 350)
        self.assertAlmostEqual(result.breakeven, 101.50)

        self.assertAlmostEqual(result.expiration_pnl(100), 150)
        self.assertAlmostEqual(result.expiration_pnl(105), -350)

    def test_bull_call_debit(self):
        result = analyze_spread(
            "bull_call", 100, 105, 2.00, 0.50
        )

        self.assertAlmostEqual(result.max_profit, 350)
        self.assertAlmostEqual(result.max_loss, 150)
        self.assertAlmostEqual(result.breakeven, 101.50)

        self.assertAlmostEqual(result.expiration_pnl(105), 350)
        self.assertAlmostEqual(result.expiration_pnl(100), -150)

    def test_bear_put_debit(self):
        result = analyze_spread(
            "bear_put", 105, 100, 2.00, 0.50
        )

        self.assertAlmostEqual(result.max_profit, 350)
        self.assertAlmostEqual(result.max_loss, 150)
        self.assertAlmostEqual(result.breakeven, 103.50)

        self.assertAlmostEqual(result.expiration_pnl(100), 350)
        self.assertAlmostEqual(result.expiration_pnl(105), -150)

    def test_invalid_credit_spread(self):
        with self.assertRaises(ValueError):
            analyze_spread(
                "bull_put", 95, 100, 2.00, 0.50
            )

    def test_invalid_strike_order(self):
        with self.assertRaises(ValueError):
            analyze_spread(
                "bull_put", 105, 100, 0.50, 2.00
            )


if __name__ == "__main__":
    unittest.main()

