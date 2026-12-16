import os
import unittest
from unittest.mock import patch
from bridge import load_origins


class OriginTests(unittest.TestCase):
    def test_exact_https_and_local_origins_are_allowed(self):
        with patch.dict(
            os.environ,
            {
                "COMPANION_ALLOWED_ORIGINS": "https://applypilot.example,http://localhost:5173"
            },
        ):
            self.assertEqual(
                load_origins(), {"https://applypilot.example", "http://localhost:5173"}
            )

    def test_insecure_or_wildcard_origins_rejected(self):
        for origin in (
            "*",
            "http://example.com",
            "https://example.com/path",
            "https://*.example.com",
            "https://user@example.com",
        ):
            with (
                self.subTest(origin=origin),
                patch.dict(os.environ, {"COMPANION_ALLOWED_ORIGINS": origin}),
            ):
                with self.assertRaises(ValueError):
                    load_origins()


if __name__ == "__main__":
    unittest.main()
