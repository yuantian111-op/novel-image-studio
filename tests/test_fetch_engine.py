# -*- coding: utf-8 -*-
"""抓取引擎：语言无关判定、英文/日文章节号、适配器分派与回退。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import scraper
from core import adapters


EN_TOC = """<html><head><title>Mother of Learning | Royal Road</title></head><body>
<div class="nav">Home Fiction Best Rated</div>
<h1 class="font-white">Mother of Learning</h1>
<table class="table">
<tbody>
<tr><td><a href="/fiction/21220/mother-of-learning/chapter/301778/1">1. Good Morning Brother</a></td></tr>
<tr><td><a href="/fiction/21220/mother-of-learning/chapter/301779/2">2. The Train</a></td></tr>
<tr><td><a href="/fiction/21220/mother-of-learning/chapter/301780/3">3. Novice Mage</a></td></tr>
</tbody></table>
</body></html>"""

EN_CHAP = """<html><head><title>1. Good Morning Brother | Royal Road</title></head><body>
<div class="nav"><a href="/">Home</a> <a href="/fictions">Fictions</a></div>
<h1>1. Good Morning Brother</h1>
<div class="chapter-inner">
  <div class="chapter-content">
    <p>Zorian was jolted awake by a loud noise coming from downstairs.</p>
    <p>He blinked at the ceiling for a moment, trying to remember what day it was.</p>
    <p>It was the first day of the school year, and his sister was already screaming at someone.</p>
  </div>
</div>
<div class="chapter-nav"><a href="/chapter/301779/2">Next Chapter</a></div>
</body></html>"""

JP_CHAP = """<html><head><title>第1話 兄は敵 - カクヨム</title></head><body>
<div class="widget-episode">
  <div class="widget-episodeBody">
    <p id="p1">大国グランカルスト。</p>
    <p id="p2">大陸のおよそ三分の一の領土を持ち、先々代国王が野心溢れる性格だった。</p>
    <p id="p3">それが先代国王に代替わりすると、軍事力は内に向けられた。</p>
  </div>
</div>
</body></html>"""


class TestCounting(unittest.TestCase):
    def test_count_chars_ignores_whitespace(self):
        self.assertEqual(scraper.count_chars("  a b\n c "), 3)

    def test_text_weight_prefers_cjk(self):
        self.assertGreater(scraper.text_weight("中文字"), scraper.text_weight("abc"))
        self.assertGreater(scraper.text_weight("hello world"), 0)

    def test_english_is_not_empty(self):
        info = scraper.parse_page(EN_CHAP, "https://www.royalroad.com/fiction/1/x/chapter/2/y")
        self.assertGreater(scraper.text_weight(info["content"]), 100)
        self.assertIn("Zorian", info["content"])


class TestChapterNumber(unittest.TestCase):
    def test_english(self):
        self.assertEqual(scraper.chapter_number("Chapter 12: The End"), 12)
        self.assertEqual(scraper.chapter_number("Ch. 5"), 5)
        self.assertEqual(scraper.chapter_number("Episode 07"), 7)

    def test_japanese(self):
        self.assertEqual(scraper.chapter_number("第12話 兄は敵"), 12)
        self.assertEqual(scraper.chapter_number("第 3 話"), 3)

    def test_chinese_still_works(self):
        self.assertEqual(scraper.chapter_number("第 12 章"), 12)
        self.assertEqual(scraper.chapter_number("第十二节"), 12)
        self.assertEqual(scraper.chapter_number("序章"), -1)


class TestChapterPattern(unittest.TestCase):
    def test_matches_three_languages(self):
        for text in ("第12章 起风", "第3話 序章", "Chapter 4", "Prologue"):
            self.assertTrue(scraper.CHAP_PAT.search(text), text)

    def test_rejects_nav(self):
        for text in ("Chapter List", "Table of Contents", "小说目录"):
            self.assertFalse(scraper.CHAP_PAT.search(text), text)


class TestAdapters(unittest.TestCase):
    def test_dispatch(self):
        self.assertEqual(getattr(adapters.for_url("https://kakuyomu.jp/works/1"), "NAME", ""), "kakuyomu")
        self.assertEqual(getattr(adapters.for_url("https://www.royalroad.com/fiction/1/x"), "NAME", ""), "royalroad")
        self.assertIsNone(adapters.for_url("https://example.com/novel/1"))

    def test_japanese_episode_body(self):
        info = scraper.parse_page(JP_CHAP, "https://kakuyomu.jp/works/1/episodes/2")
        self.assertIn("グランカルスト", info["content"])
        self.assertNotIn("<p", info["content"])
        self.assertNotIn("&quot;", info["content"])

    def test_english_toc(self):
        info = scraper.parse_page(EN_TOC, "https://www.royalroad.com/fiction/21220/mother-of-learning")
        self.assertGreaterEqual(len(info["chapters"]), 3)
        self.assertEqual(info["chapters"][0]["title"], "1. Good Morning Brother")
        self.assertIn("/chapter/301778/", info["chapters"][0]["url"])

    def test_adapter_crash_falls_back(self):
        ad = adapters.for_url("https://kakuyomu.jp/works/1")
        old = ad.parse
        ad.parse = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            info = scraper.parse_page(JP_CHAP, "https://kakuyomu.jp/works/1/episodes/2")
            self.assertIn("adapter_error", info)
            self.assertGreater(scraper.text_weight(info["content"]), 10)
        finally:
            ad.parse = old


class TestConfig(unittest.TestCase):
    def test_configure_roundtrip(self):
        old = dict(scraper.CONFIG)
        try:
            scraper.configure(proxy="http://127.0.0.1:7890", retries=5)
            self.assertEqual(scraper.CONFIG["proxy"], "http://127.0.0.1:7890")
            self.assertEqual(scraper.CONFIG["retries"], 5)
            scraper.configure(proxy="")
            self.assertEqual(scraper.CONFIG["proxy"], "")
        finally:
            scraper.configure(**old)


if __name__ == "__main__":
    unittest.main()
