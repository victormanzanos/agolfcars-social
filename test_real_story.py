#!/usr/bin/env python3
"""Tests for the real-photo story and the published-copy filter. Run: DRY=1 python3 test_real_story.py"""
import os, tempfile, unittest
os.environ["DRY"] = "1"
import daily_engine as e

class RealStoryTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.old = (e.TDIR, e.REAL_STORY_DIR)
        e.TDIR = self.d.name; e.REAL_STORY_DIR = os.path.join(self.d.name, "stories")
        os.makedirs(e.REAL_STORY_DIR)
    def tearDown(self):
        e.TDIR, e.REAL_STORY_DIR = self.old; self.d.cleanup()
    def touch(self, *parts):
        open(os.path.join(self.d.name, *parts), "w").close()

    def test_story_found_only_when_same_name_exists(self):
        self.touch("a.jpg"); self.touch("b.jpg"); self.touch("stories", "a.jpg")
        self.assertEqual(e.real_story_for(os.path.join(e.TDIR, "a.jpg")), os.path.join(e.REAL_STORY_DIR, "a.jpg"))
        self.assertIsNone(e.real_story_for(os.path.join(e.TDIR, "b.jpg")))

    def test_story_folder_and_published_copies_are_not_posts(self):
        self.touch("a.jpg"); self.touch("a-ee95b3c2.jpg"); self.touch("stories", "a.jpg")
        self.assertEqual([os.path.basename(p) for p, _ in e.real_collect()], ["a.jpg"])

if __name__ == "__main__":
    unittest.main()
