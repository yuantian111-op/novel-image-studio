# -*- coding: utf-8 -*-
"""core/search.py 的解析与容错测试：全部跑 fixtures，不联网。

跑法：python -m unittest tests.test_search -v
"""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import search as S

FIX_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
KEYS = {"title", "author", "url", "source", "lang", "desc"}


def fixture(name):
    with open(os.path.join(FIX_DIR, name), encoding="utf-8") as fh:
        return fh.read()


def entry(url, title="测试书", source="fake", desc="", lang="zh"):
    return {"title": title, "author": "", "url": url, "source": source,
            "lang": lang, "desc": desc}


def boom(query, timeout, limit):
    raise RuntimeError("模拟网络故障")


class ProviderListTests(unittest.TestCase):
    def test_provider_order(self):
        self.assertEqual(S.providers(), ["kakuyomu", "sogou", "baidu", "xbiquge"])

    def test_providers_returned_as_strings(self):
        for name in S.providers():
            self.assertIsInstance(name, str)
            self.assertTrue(name)


class KakuyomuFixtureTests(unittest.TestCase):
    def setUp(self):
        self.items = S._parse_kakuyomu(fixture("search_kakuyomu.html"))

    def test_item_count(self):
        self.assertEqual(len(self.items), 3)

    def test_first_item_fields(self):
        first = self.items[0]
        self.assertEqual(first["title"], "天国に一番近い料理")
        self.assertEqual(first["author"], "青王我")
        self.assertEqual(first["url"], "https://kakuyomu.jp/works/2912051607263036209")
        self.assertEqual(first["source"], "kakuyomu")
        self.assertEqual(first["lang"], "ja")
        self.assertTrue(first["desc"])

    def test_all_urls_are_works_pages(self):
        for it in self.items:
            self.assertTrue(it["url"].startswith("https://kakuyomu.jp/works/"), it["url"])
            self.assertEqual(set(it), KEYS)

    def test_second_link_becomes_desc_not_title(self):
        # 搜索页里同一个 works id 成对出现，第一条是标题，第二条是简介
        first = self.items[0]
        self.assertNotIn(first["desc"], first["title"])
        self.assertIn("LINEオープンチャット", first["desc"])

    def test_limit_applies_to_parser(self):
        self.assertEqual(len(S._parse_kakuyomu(fixture("search_kakuyomu.html"), 2)), 2)


class UrlRuleTests(unittest.TestCase):
    def test_book_like_paths(self):
        cases = [
            ("https://www.qidian.com/book/1010868264/", True),
            ("https://kakuyomu.jp/works/2912051607263036209", True),
            ("https://novel18.syosetu.com/n1234ab/", True),
            ("https://www.17k.com/read/123.html", True),
            ("https://www.biquge.com/", True),
            ("https://www.81zw.com/x/1.html", True),
            ("https://www.xxsy.net/ask/qrhwznjmitu", False),
            ("https://www.qidian.com/login.html", False),
            ("https://example.com/about", False),
            ("ftp://example.com/book/1", False),
            ("javascript:void(0)", False),
        ]
        for url, want in cases:
            self.assertEqual(S._looks_like_book_url(url), want, url)

    def test_search_engine_hosts_are_blocked(self):
        for url in (
            "https://www.bing.com/search?q=x",
            "https://www.sogou.com/link?url=abc",
            "https://www.baidu.com/baidu.php?url=abc",
            "https://m.baidu.com/s?word=x",
            "https://book.qq.com/book/1",
            "https://www.w3.org/TR/html/",
        ):
            self.assertTrue(S._host_blocked(url), url)
            self.assertFalse(S._looks_like_book_url(url), url)

    def test_dedupe_key_ignores_query_and_trailing_slash(self):
        a = S._key("https://a.com/book/1/?utm=1#top")
        b = S._key("http://a.com/book/1")
        self.assertEqual(a, b)

    def test_clean_title_strips_marketing_tails(self):
        cases = [
            ("诡秘之主最新章节_诡秘之主全文阅读_起点中文网", "诡秘之主"),
            ("《诡秘之主》", "诡秘之主"),
            ("诡秘之主 - 在线全文阅读", "诡秘之主"),
            ("全职高手 最新章节, 全职高手 全文阅读, 全职高手 txt全集下载,唐金辉作", "全职高手"),
            ("全职高手 全文", "全职高手"),
            ("我，七杀", "我，七杀"),
        ]
        for raw, want in cases:
            self.assertEqual(S._clean_title(raw), want, raw)


class SogouFixtureTests(unittest.TestCase):
    def test_mobile_results_use_url_param(self):
        items = S._parse_sogou_links(fixture("search_sogou.html"))
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item["title"], "诡秘之主")
        self.assertEqual(item["url"], "https://www.qidian.com/book/1010868264/")
        self.assertEqual(item["source"], "sogou")
        self.assertEqual(item["lang"], "zh")

    def test_desktop_antispider_page_yields_nothing(self):
        html = fixture("search_sogou_blocked.html")
        self.assertEqual(S._parse_sogou(html, "https://www.sogou.com/"), [])

    def test_sogou_never_returns_search_engine_urls(self):
        for it in S._parse_sogou_links(fixture("search_sogou.html")):
            self.assertNotIn("sogou.com", it["url"])


class BaiduFixtureTests(unittest.TestCase):
    def test_desktop_wrapper_links_are_filtered_out(self):
        # 桌面页每个 <h3> 的链接都是 baidu.php?url=...，过滤后应当一条不剩
        self.assertEqual(S._parse_baidu(fixture("search_baidu.html")), [])

    def test_mobile_mu_field_recovers_real_url(self):
        items = S._parse_baidu_mobile(fixture("search_baidu_mobile.html"))
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item["title"], "诡秘之主")
        self.assertEqual(item["url"], "https://m.qidian.com/book/1010868264.html")
        self.assertEqual(item["source"], "baidu")

    def test_baidu_results_never_point_at_baidu(self):
        items = S._parse_baidu_mobile(fixture("search_baidu_mobile.html"))
        for it in items:
            self.assertNotIn("baidu.com", it["url"])


class XbiqugeFixtureTests(unittest.TestCase):
    def test_login_redirect_page_is_silently_empty(self):
        self.assertEqual(S._parse_xbiquge(fixture("search_xbiquge.html")), [])

    def test_navigation_links_are_not_results(self):
        # 登录页里有一堆 /book/ 推荐位，但没有结果容器，不能被当成搜索结果
        self.assertEqual(len(S._parse_xbiquge(fixture("search_xbiquge.html"))), 0)


class SearchFailoverTests(unittest.TestCase):
    def test_provider_exception_returns_empty_list(self):
        with mock.patch.object(S, "_PROVIDERS",
                               [("kakuyomu", boom), ("sogou", boom),
                                ("baidu", boom), ("xbiquge", boom)]):
            out = S.search("诡秘之主", limit=5)
        self.assertEqual(out, [])
        self.assertIn("kakuyomu", S.LAST_ERROR)
        self.assertIn("模拟网络故障", S.LAST_ERROR)

    def test_one_broken_provider_does_not_block_others(self):
        ok = lambda q, t, l: [entry("https://www.qidian.com/book/1/", "诡秘之主")]
        with mock.patch.object(S, "_PROVIDERS",
                               [("kakuyomu", boom), ("sogou", ok)]):
            out = S.search("诡秘之主", limit=5)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["url"], "https://www.qidian.com/book/1/")
        self.assertIn("kakuyomu", S.LAST_ERROR)

    def test_search_engine_results_are_dropped(self):
        items = [
            entry("https://www.bing.com/search?q=x", "bing"),
            entry("https://www.sogou.com/link?url=x", "sogou"),
            entry("https://www.baidu.com/s?wd=x", "baidu"),
            entry("https://book.qq.com/book/9", "qq"),
            entry("https://www.w3.org/TR/", "w3"),
            entry("https://www.qidian.com/book/2/", "诡秘之主"),
        ]
        with mock.patch.object(S, "_PROVIDERS", [("fake", lambda q, t, l: items)]):
            out = S.search("诡秘之主", limit=10)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["url"], "https://www.qidian.com/book/2/")
        for it in out:
            for bad in ("bing.com", "sogou.com", "baidu.com", "qq.com", "w3.org"):
                self.assertNotIn(bad, it["url"])

    def test_duplicate_urls_are_merged_across_providers(self):
        a = lambda q, t, l: [entry("https://www.qidian.com/book/1/?from=a", "书")]
        b = lambda q, t, l: [entry("http://www.qidian.com/book/1", "书")]
        with mock.patch.object(S, "_PROVIDERS", [("a", a), ("b", b)]):
            out = S.search("书", limit=10)
        self.assertEqual(len(out), 1)

    def test_limit_is_respected(self):
        items = [entry("https://www.qidian.com/book/%d/" % i, "书%d" % i) for i in range(8)]
        with mock.patch.object(S, "_PROVIDERS", [("fake", lambda q, t, l: items)]):
            out = S.search("书", limit=3)
        self.assertEqual(len(out), 3)

    def test_result_shape_and_defaults(self):
        with mock.patch.object(S, "_PROVIDERS",
                               [("fake", lambda q, t, l: [{"url": "https://x.com/book/1"}])]):
            out = S.search("某书", limit=5)
        self.assertEqual(len(out), 1)
        self.assertEqual(set(out[0]), KEYS)
        self.assertEqual(out[0]["title"], "某书")
        self.assertEqual(out[0]["source"], "fake")
        self.assertIn(out[0]["lang"], ("zh", "ja", "en"))

    def test_empty_query_returns_empty(self):
        self.assertEqual(S.search("", limit=5), [])
        self.assertEqual(S.search("   ", limit=5), [])
        self.assertEqual(S.LAST_ERROR, "查询为空")

    def test_bad_arguments_do_not_raise(self):
        with mock.patch.object(S, "_PROVIDERS", []):
            self.assertEqual(S.search(None), [])
            self.assertEqual(S.search("书", limit="abc"), [])
            self.assertEqual(S.search("书", limit=0, timeout="oops"), [])


class FixtureHygieneTests(unittest.TestCase):
    def test_fixtures_are_small(self):
        names = [n for n in os.listdir(FIX_DIR) if n.startswith("search_") and n.endswith(".html")]
        self.assertGreaterEqual(len(names), 4)
        for name in names:
            size = os.path.getsize(os.path.join(FIX_DIR, name))
            self.assertLessEqual(size, 30000, "%s 超过 30KB（%d）" % (name, size))


if __name__ == "__main__":
    unittest.main()
