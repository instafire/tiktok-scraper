"""Partial-save / empty-result / atomic-write / dedupe tests.

A fake TikTokApi is injected via sys.modules, so no install or network
is needed. Run: python -m unittest discover -s tests -v
"""
import asyncio
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class FakeVideo:
    def __init__(self, vid, fail=False):
        self.id = vid
        self.fail = fail
        self.as_dict = {"id": vid, "createTime": 1700000000, "desc": f"v{vid}"}


async def _gen(videos):
    for v in videos:
        if v.fail:
            raise RuntimeError("blocked mid-scrape")
        yield v


class _Source:
    def __init__(self, videos):
        self._videos = videos

    def videos(self, count=None, **kw):
        return _gen(self._videos[:count] if count else self._videos)


class FakeApi:
    videos = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def create_sessions(self, **kw):
        pass

    def hashtag(self, name=None):
        return _Source(FakeApi.videos)

    def user(self, username=None):
        return _Source(FakeApi.videos)

    @property
    def trending(self):
        return _Source(FakeApi.videos)

    @property
    def search(self):
        return _Source(FakeApi.videos)


sys.modules["TikTokApi"] = types.SimpleNamespace(TikTokApi=FakeApi)

from tiktok_scraper import (  # noqa: E402
    EmptyResultError, dedupe_videos, scrape, write_output,
)


class ScrapeBehaviourTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "out.json"

    def tearDown(self):
        self.tmp.cleanup()

    def run_scrape(self, videos):
        FakeApi.videos = videos
        return asyncio.run(scrape("hashtag", "cooking", 30, None, self.out))

    def test_partial_save_on_mid_scrape_exception(self):
        with self.assertRaises(RuntimeError):
            self.run_scrape([FakeVideo("1"), FakeVideo("2"), FakeVideo("3", fail=True)])
        saved = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual([v["id"] for v in saved], ["1", "2"])

    def test_no_partial_file_when_nothing_collected(self):
        with self.assertRaises(RuntimeError):
            self.run_scrape([FakeVideo("1", fail=True)])
        self.assertFalse(self.out.exists())

    def test_empty_result_raises_and_writes_nothing(self):
        with self.assertRaises(EmptyResultError):
            self.run_scrape([])
        self.assertFalse(self.out.exists())

    def test_dedupe_by_video_id_during_scrape(self):
        self.run_scrape([FakeVideo("1"), FakeVideo("2"), FakeVideo("1")])
        saved = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual([v["id"] for v in saved], ["1", "2"])


class DedupeTest(unittest.TestCase):
    def test_keeps_first_and_idless(self):
        videos = [{"id": "a"}, {"id": "b"}, {"id": "a"}, {"id": None}, {}]
        self.assertEqual(dedupe_videos(videos),
                         [{"id": "a"}, {"id": "b"}, {"id": None}, {}])


class AtomicWriteTest(unittest.TestCase):
    def test_write_output_is_complete_and_leaves_no_tmp(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "sub" / "out.json"
            write_output([{"id": "1"}], out)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8")), [{"id": "1"}])
            self.assertFalse(out.with_name(out.name + ".tmp").exists())
            # A second write fully replaces the first.
            write_output([{"id": "2"}], out)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8")), [{"id": "2"}])


if __name__ == "__main__":
    unittest.main()
