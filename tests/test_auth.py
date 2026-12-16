import unittest

from auth import hash_password, verify_password


class AdminAuthTests(unittest.TestCase):
    def test_password_hash_verifies(self):
        password = "Long-Unique-Admin-Passphrase-2026!"
        encoded = hash_password(password, iterations=100_000)
        self.assertTrue(verify_password(password, encoded))
        self.assertFalse(verify_password("wrong-password", encoded))

    def test_hash_is_salted(self):
        password = "Long-Unique-Admin-Passphrase-2026!"
        self.assertNotEqual(
            hash_password(password, iterations=100_000),
            hash_password(password, iterations=100_000),
        )

    def test_short_password_rejected(self):
        with self.assertRaises(ValueError):
            hash_password("short")

    def test_malformed_hash_rejected(self):
        self.assertFalse(verify_password("password", "not-a-valid-hash"))


if __name__ == "__main__":
    unittest.main()
