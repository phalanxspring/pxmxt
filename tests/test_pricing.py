import unittest

from app.analytics.pricing import (
    black_scholes,
    implied_volatility,
    combine_greeks,
)


class TestBlackScholes(unittest.TestCase):

    def test_known_call_price(self):
        result = black_scholes(
            "call", 100, 100, 1, 0.20, 0.05
        )

        self.assertAlmostEqual(result.price, 10.4506, places=3)
        self.assertAlmostEqual(result.delta, 0.6368, places=3)
        self.assertGreater(result.gamma, 0)
        self.assertGreater(result.vega, 0)

    def test_known_put_price(self):
        result = black_scholes(
            "put", 100, 100, 1, 0.20, 0.05
        )

        self.assertAlmostEqual(result.price, 5.5735, places=3)
        self.assertAlmostEqual(result.delta, -0.3632, places=3)
        self.assertGreater(result.gamma, 0)
        self.assertLess(result.theta, 0)

    def test_implied_volatility_round_trip(self):
        original = 0.25

        option = black_scholes(
            "call", 100, 105, 0.5, original, 0.04, 0.01
        )

        recovered = implied_volatility(
            "call",
            option.price,
            100,
            105,
            0.5,
            0.04,
            0.01,
        )

        self.assertAlmostEqual(recovered, original, places=8)

    def test_put_call_parity(self):
        call = black_scholes(
            "call", 100, 100, 1, 0.20, 0.05
        )

        put = black_scholes(
            "put", 100, 100, 1, 0.20, 0.05
        )

        expected = 100 - 100 * (2.718281828459045 ** -0.05)

        self.assertAlmostEqual(
            call.price - put.price,
            expected,
            places=6,
        )

    def test_combined_greeks(self):
        long_call = black_scholes(
            "call", 100, 100, 1, 0.20, 0.05
        )

        short_call = black_scholes(
            "call", 100, 105, 1, 0.20, 0.05
        )

        spread = combine_greeks([
            (long_call, 1, 1),
            (short_call, -1, 1),
        ])

        self.assertGreater(spread["delta"], 0)
        self.assertGreater(spread["price"], 0)

    def test_invalid_option_type(self):
        with self.assertRaises(ValueError):
            black_scholes(
                "invalid", 100, 100, 1, 0.20
            )


if __name__ == "__main__":
    unittest.main()
