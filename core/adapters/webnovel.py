# -*- coding: utf-8 -*-
"""Webnovel（webnovel.com）：目录页 /book/<id>，章节页 /book/<id>/<cid>。

正文容器常见 class：chapter_content / cha-words / j_chapter；
目录里的章节链接 class 含 chapter-item。
"""
import html as htmllib
import re
from urllib.parse import urljoin, urlsplit

from ._util import extract_div, strip_tags

NAME = "webnovel"
HOSTS = ("webnovel.com",)

A_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S | re.I)
ATTR_RE = re.compile(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
CH_PATH_RE = re.compile(r"^/book/[^/]+/\d+/?$", re.I)
NOISE_RE = re.compile(
    r"^[\s←→«»\-–—]*(advertisement|sponsored|previous chapter|next chapter|"
    r"chapter list|table of contents|add to library|bookmark|report chapter|"
    r"webnovel|home|login|sign up|register|share|comments?|read more)\b", re.I)


def match(url: str) -> bool:
    try:
        parts = urlsplit(url or "")
    except Exception:
        return False
    host = (parts.netloc or "").lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    if not (host == "webnovel.com" or host.endswith(".webnovel.com")):
        return False
    return bool(re.match(r"^/book/[^/]+(?:/\d+)?/?$", parts.path or "", re.I))


def _origin(url: str) -> str:
    parts = urlsplit(url or "")
    return "%s://%s" % (parts.scheme or "https", parts.netloc or "www.webnovel.com")


def _attrs(raw: str) -> dict:
    out = {}
    for m in ATTR_RE.finditer(raw or ""):
        out[m.group(1).lower()] = m.group(2) if m.group(2) is not None else m.group(3)
    return out


def _clean(fragment: str) -> str:
    text = strip_tags(fragment or "")
    return re.sub(r"\s+", " ", htmllib.unescape(text)).strip()


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def _meta(html: str, prop: str) -> str:
    m = re.search(r'<meta[^>]+(?:property|name)="%s"[^>]+content="([^"]*)"'
                  % re.escape(prop), html or "", re.I)
    if not m:
        m = re.search(r'<meta[^>]+content="([^"]*)"[^>]+(?:property|name)="%s"'
                      % re.escape(prop), html or "", re.I)
    return _clean(m.group(1)) if m else ""


def _body(fragment: str) -> str:
    """把正文片段变成纯文本；英文站的短对白必须保留，所以只按行过滤导航。"""
    frag = re.sub(r"<(script|style|noscript|iframe|svg|ins)\b[^>]*>.*?</\1>", "",
                  fragment or "", flags=re.S | re.I)
    frag = re.sub(r'<div\b[^>]*(?:class|id)="[^"]*(?:adsbygoogle|adsbox|advert|sponsor|recommend)'
                  r'[^"]*"[^>]*>.*?</div>', "", frag, flags=re.S | re.I)
    frag = re.sub(r"<br\s*/?>", "\n", frag, flags=re.I)
    frag = re.sub(r"</(?:p|div|h[1-6]|li|blockquote|section)>", "\n", frag, flags=re.I)
    text = htmllib.unescape(re.sub(r"<[^>]+>", "", frag))
    text = text.replace("\xa0", " ").replace("\u200b", "")
    out = []
    for line in text.split("\n"):
        line = re.sub(r"[ \t]+", " ", line).strip()
        if not line:
            continue
        # 导航标签通常很短且不带句末标点；正文里以 Home/Share 开头的长句不能误删。
        if (len(line) <= 60 and NOISE_RE.match(line)
                and not re.search(r"[.!?。！？…]", line)):
            continue
        if re.match(r"^(?:https?://|www\.)", line, re.I):
            continue
        if re.fullmatch(r"[\W_]+", line):
            continue
        if out and line == out[-1]:
            continue
        out.append(line)
    return "\n".join(out)


def _in_chapter_item(html: str, pos: int) -> bool:
    """有些站点把 chapter-item 挂在 <li> 上而不是 <a> 上。"""
    start = html.rfind("<li", 0, pos)
    if start < 0:
        return False
    closed = html.rfind("</li>", 0, pos)
    if start <= closed:
        return False
    end = html.find(">", start)
    return end > 0 and "chapter-item" in html[start:end + 1].lower()


def _chapter_title(attrs: dict, inner: str, number: int) -> str:
    text = _clean(inner)
    title = _clean(attrs.get("title") or "")
    if len(title) > len(text):
        text = title
    return (text or "Chapter %d" % number)[:160]


def _chapters(html: str, base: str) -> list:
    out, seen = [], set()
    for m in A_RE.finditer(html or ""):
        attrs = _attrs(m.group(1))
        href = (attrs.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        full = urljoin(base, href)
        if not CH_PATH_RE.match(urlsplit(full).path):
            continue
        cls = (attrs.get("class") or "").lower()
        if "chapter-item" not in cls and not _in_chapter_item(html, m.start()):
            continue
        key = full.split("#", 1)[0]
        if key in seen:
            continue
        seen.add(key)
        out.append({"title": _chapter_title(attrs, m.group(2), len(out) + 1), "url": key})
    return out


def _book_name(html: str) -> str:
    name = ""
    for pat in (
        r'<h1[^>]*class="[^"]*(?:book-title|book_name|bookname)[^"]*"[^>]*>(.*?)</h1>',
        r'<h2[^>]*class="[^"]*book-title[^"]*"[^>]*>(.*?)</h2>',
        r"<h1[^>]*>(.*?)</h1>",
    ):
        for m in re.finditer(pat, html or "", re.S | re.I):
            name = _clean(m.group(1))
            if name:
                break
        if name:
            break
    if not name:
        name = _meta(html, "og:novel:book_name") or _meta(html, "og:title")
    name = re.sub(r"\s*[-|_]\s*(?:Webnovel|Read.*)$", "", name or "", flags=re.I).strip()
    if not name or name.lower() in ("webnovel", "web novel", "home"):
        # 通用 h1 可能先抓到站点 logo，这时再退回 og 元信息。
        name = _meta(html, "og:novel:book_name") or _meta(html, "og:title")
        name = re.sub(r"\s*[-|_]\s*(?:Webnovel|Read.*)$", "", name or "",
                      flags=re.I).strip()
    if not name or name.lower() in ("webnovel", "web novel", "home"):
        return ""
    return name[:100]


def _heading(html: str, info: dict) -> str:
    book = _norm((info or {}).get("book_name") or "")
    patterns = (
        r'<h1[^>]*class="[^"]*(?:cha-tit|chapter-title|chapter_name|chapter-name)[^"]*"[^>]*>(.*?)</h1>',
        r'<div[^>]+class="[^"]*cha-tit[^"]*"[^>]*>(.*?)</div>',
        r'<h2[^>]*class="[^"]*chapter[^"]*"[^>]*>(.*?)</h2>',
        r"<h1[^>]*>(.*?)</h1>",
    )
    for pat in patterns:
        for m in re.finditer(pat, html or "", re.S | re.I):
            head = _clean(m.group(1))
            if not (2 <= len(head) <= 160):
                continue
            if head.lower() in ("webnovel", "web novel", "home"):
                continue
            if book and _norm(head) == book:
                continue
            return head
    return ""


def _trim_heading(text: str, heading: str) -> str:
    if not text or not heading:
        return text
    lines = text.split("\n")
    if lines and _norm(lines[0]) == _norm(heading):
        lines.pop(0)
    return "\n".join(lines).strip()


def _content(html: str, heading: str) -> str:
    best = ""
    for marker in ("chapter_content", "j_chapter", "cha-words", "cha-content", "chapter-content"):
        fragment = extract_div(html, marker)
        if not fragment:
            continue
        text = _trim_heading(_body(fragment), heading)
        if len(text) >= 120:
            return text
        if len(text) > len(best):
            best = text
    return best


def _next(html: str, base: str, current: str) -> str:
    candidates = []
    m = re.search(r'<link\b[^>]+rel="next"[^>]+href="([^"]+)"', html or "", re.I)
    if m:
        candidates.append(m.group(1))
    for m in A_RE.finditer(html or ""):
        text = _clean(m.group(2)).strip(" ←→«»").lower()
        if text in ("next chapter", "next", "下一章", "下一节") or text.startswith("next chapter"):
            candidates.append((_attrs(m.group(1)).get("href") or "").strip())
    for href in candidates:
        if not href:
            continue
        full = urljoin(base, href).split("#", 1)[0]
        if CH_PATH_RE.match(urlsplit(full).path) and full != current:
            return full
    return ""


def parse(html: str, url: str, info: dict) -> dict:
    out = {}
    info = info or {}
    path = urlsplit(url or "").path
    is_chapter = bool(re.search(r"/book/[^/]+/\d+/?$", path, re.I))

    if not is_chapter:
        chapters = _chapters(html, url)
        if chapters:
            out["chapters"] = chapters
        name = _book_name(html)
        if name:
            out["book_name"] = name
        return out

    heading = _heading(html, info)
    if heading:
        out["heading"] = heading
    body = _content(html, heading)
    if body:
        out["content"] = body
    m = re.match(r"^(/book/[^/]+)(?:/\d+)?/?$", path, re.I)
    if m:
        out["index_url"] = _origin(url) + m.group(1)
    nxt = _next(html, url, url)
    if nxt:
        out["next_url"] = nxt
    return out
