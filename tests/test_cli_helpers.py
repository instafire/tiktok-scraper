"""CLI helper tests — no TikTokApi install or network needed.

Run: python -m unittest discover -s tests -v
"""
import argparse
import sys
import types
import unittest
from pathlib import Path

# Stub TikTokApi so importing the scraper never needs the real dependency.
sys.modules.setdefault("TikTokApi", types.SimpleNamespace(TikTokApi=object))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tiktok_scraper import build_output_path, normalize_query, positive_int  # noqa: E402


class NormalizeQueryTest(unittest.TestCase):
    def test_prefixes_stripped(self):
        self.assertEqual(normalize_query("hashtag", "#cooking"), "cooking")
        self.assertEqual(normalize_query("user", " @charlidamelio "), "charlidamelio")
        self.assertEqual(normalize_query("search", " pasta recipe "), "pasta recipe")
        self.assertEqual(normalize_query("hashtag", "#"), "")


class BuildOutputPathTest(unittest.TestCase):
    def test_slug_cannot_escape_output_dir(self):
        for query in ("../../etc/passwd", "a/b", "..\\..\\win", "..."):
            path = build_output_path("search", query)
            self.assertEqual(path.parent.name, "output", query)
            self.assertNotIn("/", path.name)
            self.assertNotIn("..", path.name)

    def test_normal_slug_kept(self):
        self.assertIn("_pasta_recipe_", build_output_path("search", "pasta recipe").name)
        self.assertIn("_feed_", build_output_path("trending", "").name)


class PositiveIntTest(unittest.TestCase):
    def test_rejects_zero_and_negative(self):
        self.assertEqual(positive_int("5"), 5)
        for bad in ("0", "-3"):
            with self.assertRaises(argparse.ArgumentTypeError):
                positive_int(bad)


if __name__ == "__main__":
    unittest.main()
