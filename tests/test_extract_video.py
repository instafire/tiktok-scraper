"""extract_video tests — no TikTokApi install or network needed.

Run: python -m unittest discover -s tests -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tiktok_scraper import extract_video  # noqa: E402


class FakeVideo:
    def __init__(self, as_dict):
        self.as_dict = as_dict


FULL = {
    "id": "123",
    "createTime": 1700000000,
    "desc": "hi",
    "challenges": [{"hashtagName": "cooking"}, {"hashtagName": ""}, {}, None],
    "stats": {"playCount": 10, "diggCount": 2, "commentCount": 1, "shareCount": 3},
    "author": {"uniqueId": "u", "nickname": "U", "verified": True},
    "authorStats": {"followerCount": 5, "followingCount": 6},
    "video": {"downloadAddr": "https://x/v", "cover": "https://x/c", "duration": 9},
    "music": {"title": "song"},
}


class ExtractVideoTest(unittest.TestCase):
    def test_full_payload(self):
        out = extract_video(FakeVideo(FULL))
        self.assertEqual(out["created_at"], "2023-11-14T22:13:20Z")
        self.assertEqual(out["hashtags"], ["cooking"])
        self.assertEqual(out["views"], 10)
        self.assertEqual(out["author_following"], 6)
        self.assertEqual(out["music_title"], "song")

    def test_missing_create_time_is_none_not_1970(self):
        self.assertIsNone(extract_video(FakeVideo({}))["created_at"])
        self.assertIsNone(extract_video(FakeVideo({"createTime": "soon"}))["created_at"])
        self.assertIsNone(extract_video(FakeVideo({"createTime": 0}))["created_at"])

    def test_string_create_time_accepted(self):
        out = extract_video(FakeVideo({"createTime": "1700000000"}))
        self.assertEqual(out["created_at"], "2023-11-14T22:13:20Z")

    def test_none_nested_fields_do_not_crash(self):
        payload = {"author": None, "stats": None, "authorStats": None,
                   "video": None, "music": None, "challenges": None}
        out = extract_video(FakeVideo(payload))
        self.assertEqual(out["author_username"], "")
        self.assertEqual(out["views"], 0)
        self.assertEqual(out["hashtags"], [])
        self.assertEqual(out["video_url"], "")


if __name__ == "__main__":
    unittest.main()
