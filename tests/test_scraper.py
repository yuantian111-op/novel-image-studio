# -*- coding: utf-8 -*-
"""core/scraper.py 的离线回归测试。

跑法（在项目根目录）：
    python -m unittest discover -s tests -v

全部样本在 tests/fixtures 下，不访问网络；涉及 fetch 的用例统一用 mock。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import scraper  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def read_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def make_page(body: str, charset: str = "") -> str:
    meta = '<meta charset="%s">' % charset if charset else ""
    return ('<!DOCTYPE html><html><head>%s<title>编码测试</title></head>'
            '<body><div id="content"><p>%s</p></div></body></html>' % (meta, body))


class DecodeHtmlTest(unittest.TestCase):
    BODY = "他站在山门前，看见云海翻涌，松涛如潮。少年握紧木剑，一步一步走上石阶。" * 2

    def test_utf8_bytes(self):
        raw = make_page(self.BODY, "utf-8").encode("utf-8")
        text = scraper.decode_html(raw)
        self.assertIn("云海翻涌", text)
        self.assertNotIn("\ufffd", text)

    def test_gb18030_bytes_with_declared_gbk(self):
        raw = make_page(self.BODY, "gbk").encode("gb18030")
        text = scraper.decode_html(raw)
        self.assertIn("云海翻涌", text)
        self.assertNotIn("\ufffd", text)

    def test_gb18030_bytes_without_declaration(self):
        raw = make_page(self.BODY).encode("gb18030")
        text = scraper.decode_html(raw)
        self.assertIn("云海翻涌", text)
        self.assertNotIn("\ufffd", text)

    def test_wrong_gbk_declaration_on_utf8_page(self):
        # 站点把 charset 写成 gbk，实际是 utf-8：不能整页乱码。
        raw = make_page(self.BODY, "gbk").encode("utf-8")
        self.assertIn("云海翻涌", scraper.decode_html(raw))

    def test_utf8_bom(self):
        raw = b"\xef\xbb\xbf" + make_page("山门开了。", "utf-8").encode("utf-8")
        self.assertTrue(scraper.decode_html(raw).startswith("<!DOCTYPE"))

    def test_empty_bytes(self):
        self.assertEqual(scraper.decode_html(b""), "")


class ContentFixtureTest(unittest.TestCase):
    def test_common_content_div(self):
        info = scraper.parse_page(read_fixture("content_div.html"),
                                  "https://example.com/books/1/1.html")
        content = info["content"]
        self.assertEqual(info["book_name"], "剑起长歌")
        self.assertEqual(info["author"], "青山客")
        self.assertTrue(info["heading"].startswith("第一章"))
        self.assertGreaterEqual(info["chars"], 150)

        self.assertIn("山门开了", content)
        self.assertIn("你迟了三年", content)
        self.assertIn("所以我走得更快", content)
        self.assertIn("雨声忽然停了", content)

        # 行内链接只摘链接文字，正文不整行丢
        self.assertNotIn("云海", content)
        self.assertIn("翻涌", content)

        # 章节标题不重复
        self.assertEqual(content.count("第一章 风起"), 0)

        # 导航 / 广告 / 脚本残留全部清掉
        for bad in ("笔趣阁", "请记住", "www.", "上一章", "下一章", "目录", "var _hmt"):
            self.assertNotIn(bad, content)

        # 被广告隔开的两段没有粘连
        lines = [ln for ln in content.split("\n") if ln]
        self.assertGreaterEqual(len(lines), 4)
        self.assertTrue(any(ln.startswith("他笑了一下") for ln in lines))

    def test_xbiquge_word_read_base64(self):
        html = read_fixture("xbiquge_word_read.html")
        info = scraper.parse_page(html, "https://www.xbiquge.bz/books/1/2.html")
        content = info["content"]
        self.assertIn("雨下了一夜", content)
        self.assertIn("上面刻着一个字", content)
        self.assertGreaterEqual(info["chars"], 120)
        for bad in ("qsbs.bb", "document.writeln", "var _hmt", "第二章 雨夜"):
            self.assertNotIn(bad, content)
        lines = [ln for ln in content.split("\n") if ln]
        self.assertGreaterEqual(len(lines), 4)

    def test_decode_site_hooks_direct(self):
        html = read_fixture("xbiquge_word_read.html")
        decoded = scraper.decode_site_hooks(html)
        self.assertIn("<p>", decoded)
        self.assertIn("雨下了一夜", decoded)
        self.assertNotIn("qsbs.bb(", decoded)
        # 与钩子无关的 script 原样保留，交给解析器跳过
        self.assertIn("var _hmt", decoded)

    def test_decode_site_hooks_without_hook_is_noop(self):
        html = read_fixture("content_div.html")
        self.assertEqual(scraper.decode_site_hooks(html), html)

    def test_paragraph_fallback(self):
        info = scraper.parse_page(read_fixture("paragraph_fallback.html"),
                                  "https://example.com/1.html")
        content = info["content"]
        self.assertIn("断桥边", content)
        self.assertIn("马蹄声", content)
        self.assertEqual(content.count("城外的雪落了三天"), 1)
        self.assertGreaterEqual(info["chars"], 100)
        lines = [ln for ln in content.split("\n") if ln]
        self.assertGreaterEqual(len(lines), 3)

    def test_heading_skips_logo_and_breadcrumb(self):
        html = ("<html><head><title>第2节 - 剑起长歌</title></head><body>"
                "<h1 class='logo'><a href='/'><span>新笔趣阁</span></a></h1>"
                "<h2 class='layout-tit'><a href='/'>新笔趣阁</a>&gt;"
                "<a href='/books/1/'>剑起长歌</a> &gt; 第2节（第1页）</h2>"
                "<h3>第2节（第1页）</h3>"
                "<div class='word_read'><p>正文开始，少年拔剑，山风穿过松林，吹动他的衣角。</p></div>"
                "</body></html>")
        info = scraper.parse_page(html, "https://e.com/books/1/2.html")
        self.assertEqual(info["heading"], "第2节")

    def test_inbody_title_with_same_number_dropped(self):
        html = ("<html><body><h3>第2节（第1页）</h3><div class='word_read'>"
                "<p>第一段正文，少年拔剑，山风穿过松林，吹动他的衣角，远处传来钟声。</p>"
                "<p>第2章 法术瞬间圆满</p>"
                "<p>第二段正文，他抬头看见云海翻涌，握紧手里的木剑，一步一步走上石阶。</p>"
                "</div></body></html>")
        info = scraper.parse_page(html, "https://e.com/books/1/2.html")
        self.assertEqual(info["heading"], "第2节")
        self.assertNotIn("第2章", info["content"])
        self.assertIn("第一段正文", info["content"])
        self.assertNotIn("\n\n\n", info["content"])

    def test_br_inside_p_does_not_glue(self):
        html = ("<html><body><div class='box'>"
                "<p>第一段文字，山风吹过松林。</p>"
                "<p>第二段文字，<br>换行之后的内容。</p>"
                "</div></body></html>")
        info = scraper.parse_page(html, "https://example.com/1.html")
        lines = [ln for ln in info["content"].split("\n") if ln]
        self.assertTrue(any("换行之后" in ln for ln in lines))
        self.assertFalse(any("第二段文字，换行之后" in ln for ln in lines))


class ChapterTest(unittest.TestCase):
    def test_chapter_number_forms(self):
        self.assertEqual(scraper.chapter_number("第 12 章 归途"), 12)
        self.assertEqual(scraper.chapter_number("第十二节"), 12)
        self.assertEqual(scraper.chapter_number("序章"), -1)
        self.assertEqual(scraper.chapter_number("第两百零三章 山门"), 203)
        self.assertEqual(scraper.chapter_number("第2582节 雨夜"), 2582)

    def test_cn2num(self):
        self.assertEqual(scraper.cn2num("十"), 10)
        self.assertEqual(scraper.cn2num("一百二十三"), 123)
        self.assertEqual(scraper.cn2num("一千零一"), 1001)
        self.assertEqual(scraper.cn2num("一万零三"), 10003)

    def test_reverse_directory_sorted_ascending(self):
        info = scraper.parse_page(read_fixture("chapter_list_reverse.html"),
                                  "https://example.com/books/1/")
        chs = info["chapters"]
        self.assertEqual(len(chs), 12)
        self.assertEqual([scraper.chapter_number(c["title"]) for c in chs], list(range(1, 13)))
        self.assertEqual(chs[0]["title"], "第 1 章 风起")
        self.assertEqual(chs[-1]["title"], "第 12 章 归途")
        self.assertEqual(chs[0]["url"], "https://example.com/books/1/1.html")
        self.assertEqual(chs[-1]["url"], "https://example.com/books/1/12.html")

    def test_duplicate_chapters_deduped(self):
        info = scraper.parse_page(read_fixture("chapter_list_dupes.html"),
                                  "https://www.xbiquge.bz/books_27013/")
        chs = info["chapters"]
        self.assertEqual(len(chs), 5)
        self.assertEqual([scraper.chapter_number(c["title"]) for c in chs],
                         [2581, 2582, 2583, 2584, 2584])
        self.assertEqual(sum(1 for c in chs if c["title"] == "第 2582 节 雨夜"), 1)
        first = [c for c in chs if scraper.chapter_number(c["title"]) == 2582][0]
        self.assertTrue(first["url"].endswith("103535073.html"))

    def test_same_number_different_title_kept(self):
        info = scraper.parse_page(read_fixture("chapter_list_dupes.html"),
                                  "https://www.xbiquge.bz/books_27013/")
        chs = info["chapters"]
        same = [c["title"] for c in chs if scraper.chapter_number(c["title"]) == 2584]
        self.assertEqual(same, ["第 2584 节 上", "第 2584 节 下"])

    def test_preface_sorted_first(self):
        links = [
            {"href": "/b/3.html", "text": "第三章 三"},
            {"href": "/b/1.html", "text": "序章"},
            {"href": "/b/2.html", "text": "第一章 一"},
            {"href": "/b/4.html", "text": "第四章 四"},
        ]
        out = scraper.extract_chapters(links, "https://e.com/b/")
        self.assertEqual([c["title"] for c in out],
                         ["序章", "第一章 一", "第三章 三", "第四章 四"])

    def test_non_chapter_links_ignored(self):
        links = [
            {"href": "/", "text": "首页"},
            {"href": "/b/1.html", "text": "第一章 风起"},
            {"href": "javascript:;", "text": "第二章 雨夜"},
            {"href": "#", "text": "第三章 归途"},
        ]
        out = scraper.extract_chapters(links, "https://e.com/b/")
        self.assertEqual([c["title"] for c in out], ["第一章 风起"])


class CleanTextTest(unittest.TestCase):
    def test_ads_dedupe_and_link_marks(self):
        raw = ("第一章 风起\n"
               "他在山门前站了很久。\n"
               "上一章 下一章\n"
               "请记住本站域名 www.example.com\n"
               "他抬头看见\x00目录\x00云海翻涌。\n"
               "重复的句子。\n"
               "重复的句子。\n"
               "请勿开启浏览器阅读模式，否则将导致章节内容缺失及无法阅读下一章。\n"
               "\x00加入书架\x00\n")
        out = scraper.clean_text(raw)
        self.assertIn("他在山门前站了很久。", out)
        self.assertIn("云海翻涌", out)
        self.assertNotIn("目录", out)
        self.assertNotIn("上一章", out)
        self.assertNotIn("www.", out)
        self.assertNotIn("加入书架", out)
        self.assertNotIn("请勿开启浏览器阅读模式", out)
        self.assertEqual(out.count("重复的句子。"), 1)

    def test_keep_blank_false(self):
        out = scraper.clean_text("第一段。\n\n第二段。", keep_blank=False)
        self.assertEqual(out, "第一段。\n第二段。")

    def test_empty(self):
        self.assertEqual(scraper.clean_text(""), "")
        self.assertEqual(scraper.clean_text(None), "")


class SplitTxtTest(unittest.TestCase):
    def test_split_by_chapter(self):
        text = ("第一章 风起\n他站在山门前，握着木剑。\n\n"
                "第二章 雨夜\n雨下了一夜，街上没有人。\n\n"
                "第三章 归途\n他回到了城里，天已经亮了。\n")
        chs = scraper.split_txt(text)
        self.assertEqual(len(chs), 3)
        self.assertEqual(chs[0]["title"], "第一章 风起")
        self.assertIn("他站在山门前", chs[0]["text"])
        self.assertNotIn("第二章", chs[0]["text"])
        self.assertTrue(chs[1]["text"].startswith("雨下了一夜"))
        self.assertTrue(chs[2]["text"].startswith("他回到了城里"))

    def test_single_chapter_still_split(self):
        chs = scraper.split_txt("第一章 风起\n只有一章的正文。")
        self.assertEqual(len(chs), 1)
        self.assertEqual(chs[0]["title"], "第一章 风起")
        self.assertEqual(chs[0]["text"], "只有一章的正文。")

    def test_fallback_chunks(self):
        text = "没有章节标题的一大段文字。" * 30
        self.assertEqual(len(scraper.split_txt(text)), 1)
        chunks = scraper.split_txt(text, max_chars=100)
        self.assertEqual(len(chunks), 4)
        self.assertEqual(chunks[0]["title"], "第 1 段")

    def test_empty_and_short(self):
        self.assertEqual(scraper.split_txt(""), [])
        self.assertEqual(scraper.split_txt("   \n  "), [])
        chs = scraper.split_txt("短")
        self.assertEqual(len(chs), 1)
        self.assertEqual(chs[0]["text"], "短")


class EdgeCaseTest(unittest.TestCase):
    def test_empty_page(self):
        info = scraper.parse_page("", "https://example.com/1.html")
        self.assertEqual(info["content"], "")
        self.assertEqual(info["chars"], 0)
        self.assertEqual(info["chapters"], [])
        self.assertEqual(info["next_url"], "")
        self.assertFalse(info["redirected"])
        self.assertFalse(info["redirected_to_index"])

    def test_short_page(self):
        info = scraper.parse_page("<html><body><p>短</p></body></html>",
                                  "https://example.com/1.html")
        self.assertEqual(info["chars"], 1)

    def test_bytes_input(self):
        raw = '<html><body><p>你好</p></body></html>'.encode("utf-8")
        info = scraper.parse_page(raw, "https://example.com/1.html")
        self.assertIn("你好", info["content"])

    def test_fetch_rejects_bad_scheme_without_network(self):
        with self.assertRaises(scraper.FetchError):
            scraper.fetch("example.com/x")
        with self.assertRaises(scraper.FetchError):
            scraper.fetch("")

    def test_extract_chapters_empty(self):
        self.assertEqual(scraper.extract_chapters([], "https://e.com/"), [])
        self.assertEqual(scraper.extract_chapters(None, "https://e.com/"), [])


class RedirectTest(unittest.TestCase):
    def test_parse_page_flags_redirect_to_index(self):
        html = read_fixture("chapter_list_reverse.html")
        info = scraper.parse_page(html, "https://www.xbiquge.bz/books_27013/",
                                  requested_url="https://www.xbiquge.bz/books_27013/nope.html")
        self.assertTrue(info["redirected"])
        self.assertTrue(info["redirected_to_index"])
        self.assertEqual(len(info["chapters"]), 12)

    def test_parse_page_trailing_slash_is_not_redirect(self):
        html = read_fixture("chapter_list_reverse.html")
        info = scraper.parse_page(html, "https://example.com/books/1/",
                                  requested_url="https://example.com/books/1")
        self.assertFalse(info["redirected"])
        self.assertFalse(info["redirected_to_index"])

    def test_parse_page_redirect_but_not_index(self):
        html = read_fixture("content_div.html")
        info = scraper.parse_page(html, "https://example.com/books/1/2.html",
                                  requested_url="https://example.com/books/1/1.html")
        self.assertTrue(info["redirected"])
        self.assertFalse(info["redirected_to_index"])

    def test_preview_marks_missing_chapter(self):
        html = read_fixture("chapter_list_reverse.html")
        final = "https://www.xbiquge.bz/books_27013/"
        with mock.patch.object(scraper, "fetch", return_value=(html, final)):
            got = scraper.preview("https://www.xbiquge.bz/books_27013/nope.html")
        self.assertEqual(got["kind"], "index")
        self.assertTrue(got["redirected"])
        self.assertTrue(got["redirected_to_index"])
        self.assertIn("notice", got)
        self.assertIn("目录页", got["notice"])

    def test_preview_normal_chapter(self):
        html = read_fixture("content_div.html")
        url = "https://example.com/books/1/1.html"
        with mock.patch.object(scraper, "fetch", return_value=(html, url)):
            got = scraper.preview(url)
        self.assertEqual(got["kind"], "chapter")
        self.assertFalse(got["redirected"])
        self.assertNotIn("notice", got)
        self.assertIn("山门开了", got["content_preview"])

    def test_crawl_rejects_chapter_redirected_to_index(self):
        html = read_fixture("chapter_list_reverse.html")
        final = "https://example.com/books/1/"
        calls = [(html, final), (html, final), (html, final)]
        with mock.patch.object(scraper, "fetch", side_effect=calls):
            book = scraper.crawl("https://example.com/books/1/", limit=2, delay=0)
        self.assertEqual(len(book["chapters"]), 2)
        self.assertEqual(book["chapters"][0]["text"], "")
        self.assertTrue(book.get("errors"))


if __name__ == "__main__":
    unittest.main()
