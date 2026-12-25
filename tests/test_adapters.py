# -*- coding: utf-8 -*-
"""四个站点适配器的离线回归测试。

跑法（在项目根目录）：
    python -m unittest tests.test_adapters -v

所有样本都在 tests/fixtures 下，不访问网络；回退用例用 monkeypatch 让
adapter.parse 直接抛异常，验证 core.scraper 会退回通用解析结果。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import adapters, scraper  # noqa: E402
from core.adapters import ao3, novelbin, readnovelfull, webnovel  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def read_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


WEBNOVEL_TOC = "https://www.webnovel.com/book/1234567890"
WEBNOVEL_CH = "https://www.webnovel.com/book/1234567890/100000003"
AO3_TOC = "https://archiveofourown.org/works/1234567"
AO3_CH = "https://archiveofourown.org/works/1234567/chapters/7654322"
NOVELBIN_TOC = "https://novelbin.com/book/the-last-cartographer"
NOVELBIN_CH = "https://novelbin.com/book/the-last-cartographer/chapter-4"
RNF_TOC = "https://readnovelfull.com/the-ninth-archive.html"
RNF_CH = "https://readnovelfull.com/the-ninth-archive/chapter-5.html"

WEBNOVEL_TITLES = [
    "Chapter 1: The Boy at the Gate",
    "Chapter 2: The Ash Cart",
    "Chapter 3: The Ashen Road",
    "Chapter 4: A Debt of Salt",
    "Chapter 5: The Hollow Bell",
    "Chapter 6: What the Crows Kept",
    "Chapter 7: The Ninth Mile",
    "Chapter 8: A Lantern Without Oil",
    "Chapter 9: The Broken Compass",
    "Chapter 10: The Road That Remembers",
    "Chapter 11: The City Under Smoke",
    "Chapter 12: The Fallen Star",
]

AO3_TITLES = [
    "Chapter 1: First Snow",
    "Chapter 2: The Long Night",
    "Chapter 3: A Map of Small Things",
    "Chapter 4: The Kettle and the Knife",
    "Chapter 5: What the River Took",
    "Chapter 6: Letters Never Sent",
    "Chapter 7: The Weight of Winter",
    "Chapter 8: A Door Left Open",
    "Chapter 9: The Thaw",
    "Chapter 10: Spring, Eventually",
]

NOVELBIN_TITLES = [
    "Chapter 1: The Mapmaker's Daughter",
    "Chapter 2: A Town With No Name",
    "Chapter 3: The Salt Marsh",
    "Chapter 4: The Salt Road",
    "Chapter 5: The Man Who Drew Stars",
    "Chapter 6: The Empty Frame",
    "Chapter 7: North by Nothing",
    "Chapter 8: The Cartographer's Wife",
    "Chapter 9: A Compass That Lies",
    "Chapter 10: The Last Blank Page",
]

RNF_TITLES = [
    "Chapter 1: The Locked Stacks",
    "Chapter 2: A Language of Dust",
    "Chapter 3: The Ninth Shelf",
    "Chapter 4: The Archivist's Debt",
    "Chapter 5: The Ninth Door",
    "Chapter 6: What the Shelves Remember",
    "Chapter 7: A Book With No Author",
    "Chapter 8: The Reading Room",
    "Chapter 9: The Silence Between Pages",
    "Chapter 10: The Archive Closes",
]


class RegistryTest(unittest.TestCase):
    def test_four_new_adapters_are_registered(self):
        names = [m.NAME for m in adapters.MODULES]
        for name in ("webnovel", "ao3", "novelbin", "readnovelfull"):
            self.assertIn(name, names)
        self.assertEqual(len(names), len(set(names)))

    def test_for_url_routes_each_new_host(self):
        cases = [
            (WEBNOVEL_TOC, "webnovel"),
            (AO3_TOC, "ao3"),
            (NOVELBIN_TOC, "novelbin"),
            (NOVELBIN_CH, "novelbin"),
            (RNF_TOC, "readnovelfull"),
            (RNF_CH, "readnovelfull"),
        ]
        for url, name in cases:
            with self.subTest(url=url):
                adapter = adapters.for_url(url)
                self.assertIsNotNone(adapter)
                self.assertEqual(adapter.NAME, name)

    def test_list_adapters_exposes_hosts(self):
        by_name = {item["name"]: item["hosts"] for item in adapters.list_adapters()}
        self.assertIn("archiveofourown.org", by_name["ao3"])
        self.assertIn("novelbin.me", by_name["novelbin"])
        self.assertIn("novelfull.com", by_name["readnovelfull"])
        self.assertIn("webnovel.com", by_name["webnovel"])


class WebnovelAdapterTest(unittest.TestCase):
    def test_match(self):
        for url in (
            WEBNOVEL_TOC,
            WEBNOVEL_CH,
            "https://webnovel.com/book/1234567890",
            "http://m.webnovel.com/book/123/456",
            "https://www.webnovel.com/book/1234567890/100000003?page=2",
        ):
            with self.subTest(url=url):
                self.assertTrue(webnovel.match(url))
        for url in (
            "https://www.webnovel.com/",
            "https://www.webnovel.com/book",
            "https://www.royalroad.com/fiction/1",
            "https://notwebnovel.com/book/1",
            "https://webnovel.com.evil.example/book/1",
            "https://www.webnovel.com/book/123/reviews",
        ):
            with self.subTest(url=url):
                self.assertFalse(webnovel.match(url))

    def test_toc_count_and_order(self):
        out = webnovel.parse(read_fixture("webnovel_toc.html"), WEBNOVEL_TOC, {})
        chapters = out["chapters"]
        self.assertEqual(len(chapters), 12)
        self.assertEqual([c["title"] for c in chapters], WEBNOVEL_TITLES)
        self.assertEqual(chapters[0]["url"], WEBNOVEL_TOC + "/100000001")
        self.assertEqual(chapters[-1]["url"], WEBNOVEL_TOC + "/100000012")
        self.assertEqual(len({c["url"] for c in chapters}), 12)
        self.assertEqual(out["book_name"], "Shadow of the Fallen Star")

    def test_chapter_content_and_fields(self):
        out = webnovel.parse(read_fixture("webnovel_chapter.html"), WEBNOVEL_CH, {})
        self.assertEqual(out["heading"], "Chapter 3: The Ashen Road")
        content = out["content"]
        self.assertGreaterEqual(len(content), 800)
        self.assertIn("The ash had been falling for three days", content)
        self.assertIn('"That is not funny," he said.', content)
        self.assertIn("the name that came up was his own", content)
        self.assertEqual(content.count("Chapter 3: The Ashen Road"), 0)
        for noise in ("Advertisement", "Previous Chapter", "Next Chapter",
                      "Chapter List", "Add to Library", "Webnovel"):
            self.assertNotIn(noise, content)
        self.assertEqual(out["index_url"], WEBNOVEL_TOC)
        self.assertEqual(out["next_url"], WEBNOVEL_TOC + "/100000004")

    def test_content_keeps_prose_starting_with_nav_word(self):
        html = ('<html><body><div class="chapter_content">'
                '<p>Home was a word he had stopped using.</p>'
                '<p>Next Chapter</p>'
                '</div></body></html>')
        out = webnovel.parse(html, "https://www.webnovel.com/book/1/2", {})
        self.assertIn("Home was a word he had stopped using.", out["content"])
        self.assertNotIn("Next Chapter", out["content"])

    def test_scraper_uses_adapter(self):
        info = scraper.parse_page(read_fixture("webnovel_chapter.html"), WEBNOVEL_CH)
        self.assertEqual(info["adapter"], "webnovel")
        self.assertNotIn("adapter_error", info)
        self.assertEqual(info["heading"], "Chapter 3: The Ashen Road")
        self.assertIn("The ash had been falling for three days", info["content"])
        self.assertNotIn("Advertisement", info["content"])


class Ao3AdapterTest(unittest.TestCase):
    def test_match(self):
        for url in (
            AO3_TOC,
            AO3_CH,
            "https://archiveofourown.org/works/1234567?view_full_work=true",
            "http://archiveofourown.org/works/1/chapters/2",
        ):
            with self.subTest(url=url):
                self.assertTrue(ao3.match(url))
        for url in (
            "https://archiveofourown.org/tags/Foo",
            "https://archiveofourown.org/",
            "https://archiveofknown.org/works/1234567",
            "https://www.royalroad.com/fiction/1",
            "https://example.com/works/1234567",
        ):
            with self.subTest(url=url):
                self.assertFalse(ao3.match(url))

    def test_toc_count_order_book_and_author(self):
        out = ao3.parse(read_fixture("ao3_toc.html"), AO3_TOC, {})
        chapters = out["chapters"]
        self.assertEqual(len(chapters), 10)
        self.assertEqual([c["title"] for c in chapters], AO3_TITLES)
        self.assertEqual(chapters[0]["url"], AO3_TOC + "/chapters/7654321")
        self.assertEqual(chapters[-1]["url"], AO3_TOC + "/chapters/7654330")
        self.assertEqual(out["book_name"], "The Weight of Winter")
        self.assertEqual(out["author"], "winterbird")

    def test_toc_option_fallback(self):
        html = ('<html><body><select id="selected_id" name="selected_id">'
                '<option value="/works/999/chapters/1">Chapter 1: Start</option>'
                '<option value="/works/999/chapters/2" selected>Chapter 2: End</option>'
                '</select></body></html>')
        out = ao3.parse(html, "https://archiveofourown.org/works/999", {})
        self.assertEqual([c["title"] for c in out["chapters"]],
                         ["Chapter 1: Start", "Chapter 2: End"])
        self.assertEqual(out["chapters"][1]["url"],
                         "https://archiveofourown.org/works/999/chapters/2")

    def test_chapter_content_excludes_notes_and_nav(self):
        out = ao3.parse(read_fixture("ao3_chapter.html"), AO3_CH, {})
        self.assertEqual(out["heading"], "Chapter 2: The Long Night")
        self.assertEqual(out["book_name"], "The Weight of Winter")
        content = out["content"]
        self.assertGreaterEqual(len(content), 800)
        self.assertIn("The inn at the bottom of the valley had no name", content)
        self.assertIn('"I\'ll take the room," he said.', content)
        # 作者注也用了 .userstuff，必须按 .notes 容器排除
        self.assertNotIn("beta reader", content)
        self.assertNotIn("Updates every Sunday", content)
        for noise in ("Next Chapter", "Chapter Index", "Kudos", "Comments",
                      "Archive of Our Own", "Download EPUB"):
            self.assertNotIn(noise, content)
        self.assertEqual(out["index_url"], AO3_TOC)
        self.assertEqual(out["next_url"], AO3_TOC + "/chapters/7654323")

    def test_scraper_uses_adapter(self):
        info = scraper.parse_page(read_fixture("ao3_chapter.html"), AO3_CH)
        self.assertEqual(info["adapter"], "ao3")
        self.assertNotIn("adapter_error", info)
        self.assertEqual(info["heading"], "Chapter 2: The Long Night")
        self.assertIn("The inn at the bottom of the valley", info["content"])
        self.assertNotIn("beta reader", info["content"])


class NovelbinAdapterTest(unittest.TestCase):
    def test_match(self):
        for url in (
            NOVELBIN_TOC,
            NOVELBIN_CH,
            "https://www.novelbin.com/book/x",
            "https://novelbin.me/book/x/chapter-2",
        ):
            with self.subTest(url=url):
                self.assertTrue(novelbin.match(url))
        for url in (
            "https://novelbin.com/",
            "https://novelbin.com/book-list",
            "https://novelbinx.com/book/x",
            "https://readnovelfull.com/the-ninth-archive.html",
            "https://example.com/book/x",
        ):
            with self.subTest(url=url):
                self.assertFalse(novelbin.match(url))

    def test_toc_skips_read_first_links(self):
        out = novelbin.parse(read_fixture("novelbin_toc.html"), NOVELBIN_TOC, {})
        chapters = out["chapters"]
        self.assertEqual(len(chapters), 10)
        self.assertEqual([c["title"] for c in chapters], NOVELBIN_TITLES)
        self.assertNotIn("Read First Chapter", [c["title"] for c in chapters])
        self.assertEqual(chapters[0]["url"], NOVELBIN_TOC + "/chapter-1")
        self.assertEqual(chapters[-1]["url"], NOVELBIN_TOC + "/chapter-10")
        self.assertEqual(out["book_name"], "The Last Cartographer")

    def test_toc_nav_link_with_chapter_title_attr_is_skipped(self):
        html = ('<html><body><div class="list-chapter">'
                '<a href="/book/x/chapter-1" title="Chapter 1: Real">Read First Chapter</a>'
                '<a href="/book/x/chapter-2" title="Chapter 2: Two">Chapter 2: Two</a>'
                '</div></body></html>')
        out = novelbin.parse(html, "https://novelbin.com/book/x", {})
        self.assertEqual([c["url"] for c in out["chapters"]],
                         ["https://novelbin.com/book/x/chapter-2"])

    def test_chapter_content_and_fields(self):
        out = novelbin.parse(read_fixture("novelbin_chapter.html"), NOVELBIN_CH, {})
        self.assertEqual(out["heading"], "Chapter 4: The Salt Road")
        content = out["content"]
        self.assertGreaterEqual(len(content), 800)
        self.assertIn("The salt road began where the marsh ended", content)
        self.assertIn('"Wait," she said, from behind him.', content)
        self.assertIn("The last place that will have you.", content)
        for noise in ("Advertisement", "Previous Chapter", "Next Chapter",
                      "Chapter List", "Report Chapter", "NovelBin"):
            self.assertNotIn(noise, content)
        self.assertEqual(out["index_url"], NOVELBIN_TOC)
        self.assertEqual(out["next_url"], NOVELBIN_TOC + "/chapter-5")

    def test_scraper_uses_adapter(self):
        info = scraper.parse_page(read_fixture("novelbin_chapter.html"), NOVELBIN_CH)
        self.assertEqual(info["adapter"], "novelbin")
        self.assertNotIn("adapter_error", info)
        self.assertEqual(info["heading"], "Chapter 4: The Salt Road")
        self.assertIn("The salt road began", info["content"])
        self.assertNotIn("Advertisement", info["content"])


class ReadnovelfullAdapterTest(unittest.TestCase):
    def test_match(self):
        for url in (
            RNF_TOC,
            RNF_CH,
            "https://www.readnovelfull.com/the-ninth-archive.html",
            "https://novelfull.com/the-ninth-archive/chapter-5.html",
        ):
            with self.subTest(url=url):
                self.assertTrue(readnovelfull.match(url))
        for url in (
            "https://readnovelfull.com/",
            "https://readnovelfull.com/novel-list.html",
            "https://readnovelfull.com/genre.html",
            "https://novelbin.com/book/the-last-cartographer",
            "https://example.com/the-ninth-archive.html",
        ):
            with self.subTest(url=url):
                self.assertFalse(readnovelfull.match(url))

    def test_toc_count_order_and_book_name(self):
        out = readnovelfull.parse(read_fixture("readnovelfull_toc.html"), RNF_TOC, {})
        chapters = out["chapters"]
        self.assertEqual(len(chapters), 10)
        self.assertEqual([c["title"] for c in chapters], RNF_TITLES)
        self.assertNotIn("Read First Chapter", [c["title"] for c in chapters])
        self.assertEqual(chapters[0]["url"], RNF_TOC[:-5] + "/chapter-1.html")
        self.assertEqual(chapters[-1]["url"], RNF_TOC[:-5] + "/chapter-10.html")
        self.assertEqual(out["book_name"], "The Ninth Archive")

    def test_chapter_content_and_fields(self):
        out = readnovelfull.parse(read_fixture("readnovelfull_chapter.html"), RNF_CH, {})
        self.assertEqual(out["heading"], "Chapter 5: The Ninth Door")
        content = out["content"]
        self.assertGreaterEqual(len(content), 800)
        self.assertIn("The ninth door was not in the archive", content)
        self.assertIn('"Now," the archivist said, and put the key in the lock.', content)
        self.assertIn("This is the ninth time", content)
        for noise in ("Advertisement", "Previous Chapter", "Next Chapter",
                      "Chapter List", "Report Error", "ReadNovelFull"):
            self.assertNotIn(noise, content)
        self.assertEqual(out["index_url"], RNF_TOC)
        self.assertEqual(out["next_url"], RNF_TOC[:-5] + "/chapter-6.html")

    def test_scraper_uses_adapter(self):
        info = scraper.parse_page(read_fixture("readnovelfull_chapter.html"), RNF_CH)
        self.assertEqual(info["adapter"], "readnovelfull")
        self.assertNotIn("adapter_error", info)
        self.assertEqual(info["heading"], "Chapter 5: The Ninth Door")
        self.assertIn("The ninth door was not in the archive", info["content"])
        self.assertNotIn("Advertisement", info["content"])


class AdapterFallbackTest(unittest.TestCase):
    CASES = [
        (webnovel, "webnovel_chapter.html", WEBNOVEL_CH),
        (ao3, "ao3_chapter.html", AO3_CH),
        (novelbin, "novelbin_chapter.html", NOVELBIN_CH),
        (readnovelfull, "readnovelfull_chapter.html", RNF_CH),
    ]

    def test_parse_exception_falls_back_to_generic(self):
        for module, fixture, url in self.CASES:
            with self.subTest(adapter=module.NAME):
                html = read_fixture(fixture)
                with mock.patch.object(module, "parse", side_effect=RuntimeError("boom")):
                    info = scraper.parse_page(html, url)
                self.assertEqual(info.get("adapter_error"), "boom")
                self.assertNotIn("adapter", info)
                self.assertTrue(info["content"].strip())
                self.assertGreater(info["chars"], 0)

    def test_parse_returns_dict_on_empty_input(self):
        for module, _, url in self.CASES:
            with self.subTest(adapter=module.NAME):
                out = module.parse("", url, {})
                self.assertIsInstance(out, dict)
                self.assertNotIn("content", out)

    def test_parse_tolerates_missing_info(self):
        for module, fixture, url in self.CASES:
            with self.subTest(adapter=module.NAME):
                out = module.parse(read_fixture(fixture), url, None)
                self.assertIsInstance(out, dict)


if __name__ == "__main__":
    unittest.main()
