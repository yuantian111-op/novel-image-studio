# -*- coding: utf-8 -*-
"""书名搜索：一次查询，多来源尝试，返回能直接抓取的作品页。

分层设计：
1. カクヨム 搜索页结构最稳，排第一；
2. 搜狗 / 百度 的桌面结果页大量使用跳转壳（/link?url=、baidu.php?url=），
   先按需求抓桌面页；当桌面页给不出「书页」地址时，退化到移动页，
   移动页会把真实地址塞在 url= 参数或 data-log 的 mu 字段里，能直接还原；
3. 每个来源独立 try/except，任何异常只写模块级 LAST_ERROR，不影响其它来源；
4. 结果按 host + path 去重，搜索引擎自家域名一律丢弃。

对外只有两个函数：search() / providers()。
"""
from __future__ import annotations

import html as htmllib
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit, urlunsplit

from .scraper import CONFIG, UA, decode_html

# 上一次 search() 的错误摘要（空串表示没有错误）。绝不向外抛异常，只写这里。
LAST_ERROR = ""

DEFAULT_TIMEOUT = 12.0
MAX_LIMIT = 50
DESC_MAX = 200
TITLE_MAX = 120

# 搜索引擎 / 跳转壳域名：命中即丢，绝不当成书页返回。
BLOCK_HOSTS = (
    "bing.com", "sogou.com", "baidu.com", "qq.com", "w3.org",
    "google.com", "googleusercontent.com", "so.com", "sm.cn",
    "yandex.com", "yandex.ru", "duckduckgo.com", "yahoo.com",
    "baiducontent.com", "bdstatic.com", "sogoucdn.com", "zhihu.com",
)

# 「像书页」的路径：需求里点名的那几类。
BOOK_PATH = re.compile(
    r"(?:/book/|/books_|/novel/|/n\d{4}[a-z0-9]|/works/|/read/|/txt/|/xiaoshuo/)",
    re.I,
)
# 域名本身就是小说站。
BOOK_HOST = re.compile(
    r"(biquge|bqg|81zw|haishig|qdmm|xxsy|17k|zongheng)", re.I
)
# 小说站上的问答/登录/搜索页不是书页，哪怕域名对也不能收。
NOT_BOOK_PATH = re.compile(
    r"/(?:ask|question|wenda|zhidao|login|register|signup|user|member|help|about|search)\b",
    re.I,
)

# 标题尾巴：「最新章节」「全文阅读」这类，去掉后才像书名。
TITLE_TAIL = re.compile(
    r"(?:[\(（\[【]?\s*(?:最新章节列表|最新章节|全文阅读|免费阅读|无弹窗|无弹窗阅读|"
    r"在线阅读|在线全文阅读|完整版|全集|全文免费阅读|全文|txt下载|TXT下载|免费全文阅读|"
    r"最新章节更新|小说在线阅读|免费小说|小说网|小说)\s*[\)）\]】]?)$"
)
# 站点习惯把「书名_最新章节_全文阅读_起点中文网」拼在一起，按下划线/竖线切开。
TITLE_SPLIT = re.compile(r"\s*(?:_|\||｜| - | – | — )\s*")

KANA = re.compile(r"[\u3040-\u30ff]")
CJK = re.compile(r"[\u4e00-\u9fff]")
ASCII_WORD = re.compile(r"[A-Za-z]{3,}")

OPENERS: dict = {}


# ------------------------------------------------------------------ 基础工具

def _headers(referer: str = "") -> dict:
    h = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": CONFIG.get("accept_language") or "zh-CN,zh;q=0.9,en;q=0.8,ja;q=0.7",
        "Accept-Encoding": "identity",
        "Connection": "close",
        "Upgrade-Insecure-Requests": "1",
    }
    if referer:
        h["Referer"] = referer
    return h


def _opener():
    """按 CONFIG['proxy'] 复用 opener：配了代理就走代理，没配就强制直连。"""
    proxy = (CONFIG.get("proxy") or "").strip()
    op = OPENERS.get(proxy)
    if op is None:
        handler = urllib.request.ProxyHandler(
            {"http": proxy, "https": proxy} if proxy else {})
        op = urllib.request.build_opener(handler)
        OPENERS[proxy] = op
    return op


MAX_BYTES = 8 * 1024 * 1024   # 搜索结果页正常 0.1~2MB，超过就是异常页面


def _get(url: str, timeout: float, referer: str = "") -> tuple:
    """取页面，返回 (html_text, final_url)。失败直接抛，由 provider 兜。

    socket 超时只管单次读，遇到慢速滴流的站点会整体超时；这里按块读并自己
    盯着 deadline，保证一次请求最多花 timeout 秒。
    """
    timeout = float(timeout or DEFAULT_TIMEOUT)
    end = time.monotonic() + timeout
    req = urllib.request.Request(url, headers=_headers(referer))
    with _opener().open(req, timeout=timeout) as resp:
        chunks, size = [], 0
        while True:
            if time.monotonic() > end:
                raise TimeoutError("读取超过 %.1f 秒" % timeout)
            buf = resp.read(65536)
            if not buf:
                break
            chunks.append(buf)
            size += len(buf)
            if size >= MAX_BYTES:
                break
        return decode_html(b"".join(chunks)), resp.geturl()


def _text(fragment: str) -> str:
    """HTML 片段 → 纯文本（去脚本、去标签、解实体、压空白）。"""
    s = re.sub(r"<(script|style)\b.*?</\1>", " ", fragment or "", flags=re.S | re.I)
    s = re.sub(r"<!--.*?-->", " ", s, flags=re.S)
    s = re.sub(r"<[^>]+>", " ", s)
    s = htmllib.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def _attr(tag: str, name: str) -> str:
    m = re.search(r"\b%s\s*=\s*(\"([^\"]*)\"|'([^']*)')" % re.escape(name), tag, re.I)
    if not m:
        return ""
    return htmllib.unescape(m.group(2) if m.group(2) is not None else m.group(3) or "")


def _clean_title(raw: str) -> str:
    """把「诡秘之主最新章节_全文阅读_起点中文网」洗成「诡秘之主」。"""
    t = _text(raw)
    if not t:
        return ""
    t = t.strip("《》〈〉\"'“”")
    parts = [p.strip() for p in TITLE_SPLIT.split(t) if p.strip()]
    if parts and len(parts[0]) >= 2:
        t = parts[0]
    # 「全职高手 最新章节, 全文阅读, txt全集下载,唐金辉作」：长串里的逗号是站点拼的
    if len(t) > 20:
        cut = re.split(r"[,，]", t)[0].strip()
        if len(cut) >= 2:
            t = cut
    for _ in range(4):
        new = TITLE_TAIL.sub("", t).strip(" -_|｜·:：,，")
        if new == t:
            break
        t = new
    # 末尾括号多半是站点补的作者：「诡秘之主 (爱潜水的乌贼)」；
    # 带版本/卷册字样的括号保留，避免误伤「（修订版）」这类真标题。
    m = re.search(r"^(.{2,})\s*[\(（]([^\(\)（）]{2,12})[\)）]$", t)
    if m and not re.search(r"[版卷篇部集册章季第0-9]", m.group(2)):
        t = m.group(1).strip()
    t = re.sub(r"^[\[【(（][^\]】)）]{1,10}[\]】)）]\s*", "", t)  # 去掉前置角标
    t = t.strip(" 《》〈〉\"'“”).。")            # 尾巴剥完后可能再露出书名号
    return re.sub(r"\s+", " ", t)[:TITLE_MAX].strip()


def _host_blocked(url: str) -> bool:
    host = (urlsplit(url).netloc or "").lower()
    if not host:
        return True
    for bad in BLOCK_HOSTS:
        if host == bad or host.endswith("." + bad):
            return True
    return False


def _looks_like_book_url(url: str) -> bool:
    """需求里的「像书页」判定：路径命中，或者域名本身就是小说站。"""
    try:
        p = urlsplit(url)
    except ValueError:
        return False
    if p.scheme not in ("http", "https") or not p.netloc:
        return False
    if _host_blocked(url):
        return False
    path = p.path or ""
    if NOT_BOOK_PATH.search(path):
        return False
    if BOOK_PATH.search(path):
        return True
    return bool(BOOK_HOST.search(p.netloc))


def _norm_url(url: str, base: str = "") -> str:
    u = (url or "").strip()
    if not u or u.startswith(("javascript:", "mailto:", "#")):
        return ""
    if base:
        u = urljoin(base, u)
    try:
        p = urlsplit(u)
    except ValueError:
        return ""
    if p.scheme not in ("http", "https") or not p.netloc:
        return ""
    netloc = p.netloc.lower()
    path = p.path or "/"
    return urlunsplit((p.scheme, netloc, path, "", ""))


def _key(url: str) -> str:
    """去重键：同 host + 同 path 视为一条（忽略 query / fragment / 尾斜杠）。"""
    p = urlsplit(url)
    host = re.sub(r"^www\.", "", (p.netloc or "").lower())
    path = re.sub(r"/+", "/", p.path or "/").rstrip("/") or "/"
    return host + path


def _lang_of(text: str, default: str = "zh") -> str:
    s = text or ""
    if KANA.search(s):
        return "ja"
    if CJK.search(s):
        return "zh"
    if ASCII_WORD.search(s):
        return "en"
    return default


def _item(title, author, url, source, desc="", lang="") -> dict:
    title = _clean_title(title) or ""
    url = _norm_url(url)
    body = re.sub(r"\s+", " ", _text(desc))[:DESC_MAX].strip()
    return {
        "title": title,
        "author": re.sub(r"\s+", " ", _text(author))[:40].strip(),
        "url": url,
        "source": source,
        "lang": lang or _lang_of(title + " " + body),
        "desc": body,
    }


# ------------------------------------------------------------------ カクヨム

KAKU_LINK = re.compile(r'<a\b[^>]*href="(/works/(\d+))"[^>]*>(.*?)</a>', re.S | re.I)
KAKU_USER = re.compile(r'href="/users/[^"]*"[^>]*>(.*?)</a>', re.S | re.I)
KAKU_HOST = "https://kakuyomu.jp"


def _parse_kakuyomu(html_text: str, limit: int = 0) -> list:
    """搜索页里同一 works id 成对出现：第一条锚文本是标题，第二条是简介。"""
    html_text = html_text or ""
    records, order = {}, []
    for m in KAKU_LINK.finditer(html_text):
        wid = m.group(2)
        body = _text(m.group(3))
        rec = records.get(wid)
        if rec is None:
            rec = {"title": "", "desc": "", "author": ""}
            records[wid] = rec
            order.append(wid)
        if not rec["title"] and body:
            rec["title"] = body
            tail = html_text[m.end(): m.end() + 320]
            u = KAKU_USER.search(tail)
            if u:
                rec["author"] = _text(u.group(1))
        elif body and not rec["desc"] and body != rec["title"]:
            rec["desc"] = body

    out = []
    for wid in order:
        rec = records[wid]
        title = rec["title"] or rec["desc"]
        if not title:
            continue
        out.append(_item(title, rec["author"], "%s/works/%s" % (KAKU_HOST, wid),
                         "kakuyomu", rec["desc"], "ja"))
        if limit and len(out) >= limit:
            break
    return out


KAKU_EMPTY = re.compile(r"(見つかりませんでした|該当する作品はありません|該当する作品が見つかりません)")


def _query_tokens(query: str) -> list:
    q = re.sub(r"\s+", " ", query or "").strip()
    return [t for t in re.split(r"[\s,，。、·|/]+", q) if len(t) >= 2]


def _is_relevant(item: dict, tokens: list) -> bool:
    if not tokens:
        return True
    hay = ("%s %s %s" % (item.get("title") or "", item.get("desc") or "",
                         item.get("author") or "")).casefold()
    for t in tokens:
        tt = t.casefold()
        if tt and tt in hay:
            return True
    return False


def _p_kakuyomu(query: str, timeout: float, limit: int) -> list:
    """カクヨム 搜不到时不会给空页，而是塞一堆推荐作品，所以要按查询词过滤。"""
    url = KAKU_HOST + "/search?q=" + quote(query)
    html_text, _ = _get(url, timeout)
    if KAKU_EMPTY.search(html_text[:4000]):
        return []
    items = _parse_kakuyomu(html_text, 0)
    tokens = _query_tokens(query)
    if not tokens:
        return items[:limit]
    keep = [it for it in items if _is_relevant(it, tokens)]
    return keep[:limit]


# ------------------------------------------------------------------ 搜狗

ANCHOR = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S | re.I)


def _href_of(attrs: str) -> str:
    return _attr(attrs, "href")


def _target_from_wrapper(href: str, base: str) -> str:
    """把 /link?url=xxx、./...&url=https%3A%2F%2F... 这类壳还原成真实地址。"""
    if not href:
        return ""
    if href.startswith("//"):
        href = "https:" + href
    p = urlsplit(urljoin(base, href) if not href.startswith(("./", "../")) else href)
    if p.query:
        for key in ("url", "u", "target", "to"):
            vals = parse_qs(p.query).get(key) or []
            for v in vals:
                cand = unquote(v)
                if cand.startswith(("http://", "https://")):
                    return cand
    if href.startswith(("http://", "https://")):
        return href
    return ""


def _parse_sogou(html_text: str, base: str = "https://www.sogou.com/",
                 limit: int = 0) -> list:
    """搜狗结果页：锚文本当标题，href 里的 url= 参数当真实地址。"""
    out, seen = [], set()
    for m in ANCHOR.finditer(html_text or ""):
        attrs, inner = m.group(1), m.group(2)
        title = _text(inner)
        if not title or len(title) < 2:
            continue
        target = _target_from_wrapper(_href_of(attrs), base)
        if not target or not _looks_like_book_url(target):
            continue
        k = _key(target)
        if k in seen:
            continue
        seen.add(k)
        out.append(_item(title, "", target, "sogou"))
        if limit and len(out) >= limit:
            break
    return out


def _parse_sogou_links(html_text: str, limit: int = 0) -> list:
    """移动版搜狗：标题在锚文本里，真实地址在 url= 参数里（可能再套一层）。"""
    out, seen = [], set()
    for m in ANCHOR.finditer(html_text or ""):
        attrs = m.group(1)
        raw_href = _href_of(attrs)
        if "url=" not in raw_href:
            continue
        target = _target_from_wrapper(raw_href, "https://m.sogou.com/")
        while target and "url=" in target and not _looks_like_book_url(target):
            nxt = _target_from_wrapper(target, "https://m.sogou.com/")
            if not nxt or nxt == target:
                break
            target = nxt
        if not target or not _looks_like_book_url(target):
            continue
        title = _text(m.group(2))
        if not title:
            q = parse_qs(urlsplit(raw_href).query)
            title = unquote((q.get("title") or [""])[0])
        if not title:
            continue
        k = _key(target)
        if k in seen:
            continue
        seen.add(k)
        out.append(_item(title, "", target, "sogou"))
        if limit and len(out) >= limit:
            break
    return out


def _p_sogou(query: str, timeout: float, limit: int) -> list:
    """桌面页优先；被反爬挡下（当前默认如此）就转移动页拿 url= 里的真实地址。"""
    deadline = time.monotonic() + float(timeout)
    url = "https://www.sogou.com/web?query=" + quote(query + " 小说")
    items, err = [], None
    try:
        html_text, final = _get(url, min(float(timeout), 6.0), referer="https://www.sogou.com/")
        if "antispider" not in final and "/captcha" not in final:
            items = _parse_sogou(html_text, "https://www.sogou.com/", limit)
    except Exception as e:
        err = e
    if items:
        return items
    left = deadline - time.monotonic()
    if left < 2.0:
        return items
    mobile = "https://m.sogou.com/web/searchList.jsp?keyword=" + quote(query + " 小说")
    try:
        html_text, _ = _get(mobile, left)
        items = _parse_sogou_links(html_text, limit)
    except Exception as e:
        raise err or e
    return items


# ------------------------------------------------------------------ 百度

BAIDU_H3 = re.compile(r"<h3\b[^>]*>(.*?)</h3>", re.S | re.I)
BAIDU_LOG = re.compile(r"data-log='([^']{0,4000}?)'", re.S)
BAIDU_MU = re.compile(r'"mu"\s*:\s*"((?:https?:)?//[^"]+)"')


def _parse_baidu(html_text: str, base: str = "https://www.baidu.com",
                 limit: int = 0) -> list:
    """桌面百度：标题在 h3 里，地址多是 baidu.php 壳（会被过滤掉）。"""
    out, seen = [], set()
    for m in BAIDU_H3.finditer(html_text or ""):
        block = m.group(1)
        a = re.search(r"<a\b([^>]*)>(.*?)</a>", block, re.S)
        if not a:
            continue
        title = _text(a.group(2))
        target = _target_from_wrapper(_href_of(a.group(1)), base)
        if not title or not target or not _looks_like_book_url(target):
            continue
        k = _key(target)
        if k in seen:
            continue
        seen.add(k)
        out.append(_item(title, "", target, "baidu"))
        if limit and len(out) >= limit:
            break
    return out


def _parse_baidu_mobile(html_text: str, limit: int = 0) -> list:
    """移动百度：真实地址在 data-log 的 mu 字段，标题在该卡片自己的 h3 里。

    只取 c-result 卡片窗口内的第一组 (mu, h3)，卡片之间不交叉。
    """
    html_text = html_text or ""
    starts = [m.start() for m in re.finditer(r'<div\s+class="c-result result"', html_text)]
    out, seen = [], set()
    for n, pos in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else min(len(html_text), pos + 6000)
        block = html_text[pos:end]
        mu = BAIDU_MU.search(block)
        if not mu:
            continue
        target = _norm_url(mu.group(1).replace("\\/", "/"))
        if not target or not _looks_like_book_url(target):
            continue
        h3 = BAIDU_H3.search(block)
        title = _text(h3.group(1)) if h3 else ""
        if not title:
            continue
        author = ""
        am = re.search(r"作者[：:]\s*([^<\s|]{1,20})", _text(block))
        if am:
            author = am.group(1)
        k = _key(target)
        if k in seen:
            continue
        seen.add(k)
        out.append(_item(title, author, target, "baidu"))
        if limit and len(out) >= limit:
            break
    return out


def _p_baidu(query: str, timeout: float, limit: int) -> list:
    """桌面页的外链是 baidu.php 壳；拿不到书页时转移动页读 data-log 里的 mu。"""
    deadline = time.monotonic() + float(timeout)
    url = "https://www.baidu.com/s?wd=" + quote(query + " 小说")
    items, err = [], None
    try:
        # 桌面页 1.3MB 且外链全是 baidu.php 壳，只给它 4 秒探一下，不占地
        html_text, _ = _get(url, min(float(timeout), 2.5), referer="https://www.baidu.com/")
        items = _parse_baidu(html_text, "https://www.baidu.com", limit)
    except Exception as e:
        err = e
    if items:
        return items
    left = deadline - time.monotonic()
    if left < 2.0:
        return items
    mobile = "https://m.baidu.com/s?word=" + quote(query + " 小说")
    try:
        html_text, _ = _get(mobile, left)
        items = _parse_baidu_mobile(html_text, limit)
    except Exception as e:
        raise err or e
    return items


# ------------------------------------------------------------------ 新笔趣阁

# 旧版搜索页每条结果是独立的 result-item / bookbox 容器；导航栏、推荐位不是。
XBIQUGE_BLOCK = re.compile(
    r'<div[^>]+class="[^"]*(?:result-item|bookbox|book-item|search-item)[^"]*"[^>]*>',
    re.I,
)
SKIP_PATH = re.compile(r"/(?:login|register|user|mybook|jilu|sitemap|fenlei)\b", re.I)


def _parse_xbiquge(html_text: str, base: str = "https://www.xbiquge.bz/",
                   limit: int = 0) -> list:
    """站方已改成 JS 搜索，服务端只回登录页 / 空壳；拿不到结果块就静默返回 []。

    只认结果容器里的第一条书籍链接，避免把导航栏的分类链接当成搜索结果。
    """
    html_text = html_text or ""
    starts = [m.start() for m in XBIQUGE_BLOCK.finditer(html_text)]
    out, seen = [], set()
    for n, pos in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else min(len(html_text), pos + 4000)
        block = html_text[pos:end]
        for m in ANCHOR.finditer(block):
            target = _norm_url(_href_of(m.group(1)), base)
            title = _text(m.group(2))
            if not target or not title or len(title) < 2:
                continue
            if SKIP_PATH.search(urlsplit(target).path or ""):
                continue
            if not _looks_like_book_url(target):
                continue
            k = _key(target)
            if k in seen:
                break
            seen.add(k)
            out.append(_item(title, "", target, "xbiquge"))
            break
        if limit and len(out) >= limit:
            break
    return out


def _p_xbiquge(query: str, timeout: float, limit: int) -> list:
    url = "https://www.xbiquge.bz/search.html?s=" + quote(query)
    html_text, final = _get(url, min(float(timeout), 3.0))
    if re.search(r"/(?:login|register)\.html", final or "", re.I):
        return []
    return _parse_xbiquge(html_text, "https://www.xbiquge.bz/", limit)


# ------------------------------------------------------------------ 调度

_PROVIDERS = [
    ("kakuyomu", _p_kakuyomu),
    ("sogou", _p_sogou),
    ("baidu", _p_baidu),
    ("xbiquge", _p_xbiquge),
]


def providers() -> list:
    """当前启用的来源名，按尝试顺序。"""
    return [name for name, _ in _PROVIDERS]


def _run_provider(fn, query: str, timeout: float, limit: int) -> tuple:
    """跑单个来源，把异常收成 (items, error)，绝不让它冒到 search() 之外。"""
    try:
        return list(fn(query, timeout, limit) or []), None
    except Exception as e:
        return [], e


def _run_wave(wave: list, query: str, timeout: float, limit: int, deadline: float) -> dict:
    """并发跑一小批来源，返回 {name: (items, error)}；单个失败不影响同批其它来源。"""
    out = {}
    pool = ThreadPoolExecutor(max_workers=max(1, len(wave)))
    try:
        futs = [(name, pool.submit(_run_provider, fn, query, timeout, limit))
                for name, fn in wave]
        for name, fut in futs:
            wait = max(0.5, deadline - time.monotonic())
            try:
                out[name] = fut.result(timeout=wait)
            except FutureTimeout:
                out[name] = ([], "超时未返回")
            except Exception as e:              # 理论上 _run_provider 已经吞干净了
                out[name] = ([], e)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return out


def search(query: str, limit: int = 10, timeout: float = 12.0) -> list:
    """按来源优先级搜索，合并去重；任何失败都只写 LAST_ERROR，绝不抛异常。

    来源按 providers() 顺序两两并发（全并发会打满带宽），结果仍按优先级合并，
    拿到 limit 条就停；每个来源自己最多花 timeout 秒，失败只进 LAST_ERROR。
    """
    global LAST_ERROR
    errors = []
    try:
        q = re.sub(r"\s+", " ", str(query or "")).strip()
    except Exception:
        q = ""
    if not q:
        LAST_ERROR = "查询为空"
        return []
    try:
        limit = int(limit)
    except Exception:
        limit = 10
    limit = max(1, min(limit, MAX_LIMIT))
    try:
        budget = max(6.0, float(timeout or DEFAULT_TIMEOUT))
    except Exception:
        budget = DEFAULT_TIMEOUT

    out, seen = [], set()
    names = list(_PROVIDERS)
    # 两两一组并发：小页面（kakuyomu / 搜狗）先跑，大页面（百度 / 笔趣阁）后跑。
    # 四个全并发会让 3MB 级别的结果页把带宽吃光，慢源集体撞超时；全串行又要 17 秒。
    deadline = time.monotonic() + budget * 2.0
    for i in range(0, len(names), 2):
        wave = names[i:i + 2]
        if len(out) >= limit:
            break
        left = deadline - time.monotonic()
        if left <= 1.0:
            for name, _ in wave:
                errors.append("%s: 超出总时长预算，跳过" % name)
            continue
        fetched = _run_wave(wave, q, min(budget, left), limit, deadline)
        for name, _ in wave:
            items, err = fetched.get(name, ([], None))
            if err is not None:
                errors.append("%s: %s" % (name, err))
            for raw in items:
                if not isinstance(raw, dict):
                    continue
                url = _norm_url(raw.get("url") or "")
                if not url or _host_blocked(url):
                    continue
                k = _key(url)
                if k in seen:
                    continue
                seen.add(k)
                out.append({
                    "title": raw.get("title") or q,
                    "author": raw.get("author") or "",
                    "url": url,
                    "source": raw.get("source") or name,
                    "lang": raw.get("lang") or _lang_of(raw.get("title") or ""),
                    "desc": raw.get("desc") or "",
                })
                if len(out) >= limit:
                    break
            if len(out) >= limit:
                break

    LAST_ERROR = "; ".join(errors)[:600]
    return out
