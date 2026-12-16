import unittest

from market_universe import infer_market, market_currency, normalize_symbol


class MarketUniverseTests(unittest.TestCase):
    def test_us_symbol_stays_unsuffixed(self):
        self.assertEqual(normalize_symbol("msft", "US"), "MSFT")

    def test_international_suffixes(self):
        self.assertEqual(normalize_symbol("7203", "JP"), "7203.T")
        self.assertEqual(normalize_symbol("0700", "HK"), "0700.HK")
        self.assertEqual(normalize_symbol("600519", "CN-SH"), "600519.SS")
        self.assertEqual(normalize_symbol("SHOP", "CA"), "SHOP.TO")

    def test_suffix_market_inference(self):
        self.assertEqual(infer_market("7203.T").code, "JP")
        self.assertEqual(infer_market("0700.HK").code, "HK")
        self.assertEqual(infer_market("600519.SS").code, "CN-SH")
        self.assertEqual(infer_market("MSFT").code, "US")

    def test_currency_resolution(self):
        self.assertEqual(market_currency("7203.T"), "JPY")
        self.assertEqual(market_currency("0700.HK"), "HKD")
        self.assertEqual(market_currency("MSFT"), "USD")

    def test_mismatched_explicit_market_rejected(self):
        with self.assertRaises(ValueError):
            normalize_symbol("7203.T", "US")

    def test_unknown_market_rejected(self):
        with self.assertRaises(ValueError):
            normalize_symbol("ABC", "ZZ")

    def test_empty_symbol_rejected(self):
        with self.assertRaises(ValueError):
            normalize_symbol(" ", "US")


if __name__ == "__main__":
    unittest.main()
