# -*- coding: utf-8 -*-
"""Archive of Our Own（archiveofourown.org）：作品页 /works/<id>，章节页 /works/<id>/chapters/<cid>。

正文在 #chapters 的 .userstuff 里，章节标题是 #chapters 内的 h2.title；
评论、kudos、next chapter 导航都在 #chapters 之外。
"""
import html as htmllib
import re
from urllib.parse import urljoin, urlsplit

from ._util import extract_div, strip_tags

NAME = "ao3"
HOSTS = ("archiveofourown.org",)

A_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S | re.I)
ATTR_RE = re.compile(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
CH_RE = re.compile(r"/works/(\d+)/chapters/(\d+)", re.I)
WORK_RE = re.compile(r"^/works/(\d+)", re.I)
TOC_OPEN_RE = re.compile(
    r'<ol\b[^>]*class="(?=[^"]*\bchapter\b)(?=[^"]*\bindex\b)[^"]*"[^>]*>', re.I)
OPT_RE = re.compile(r"<option\b([^>]*)>(.*?)</option>", re.S | re.I)
NOISE_RE = re.compile(
    r"^[\s←→«»\-–—]*(previous chapter|next chapter|chapter index|table of contents|"
    r"comments?|kudos|bookmark|share|download|archive of our own)\b", re.I)


def match(url: str) -> bool:
    try:
        parts = urlsplit(url or "")
    except Exception:
        return False
    host = (parts.netloc or "").lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    if not (host == "archiveofourown.org" or host.endswith(".archiveofourown.org")):
        return False
    return bool(WORK_RE.match(parts.path or ""))


def _origin(url: str) -> str:
    parts = urlsplit(url or "")
    return "%s://%s" % (parts.scheme or "https", parts.netloc or "archiveofourown.org")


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


def _balanced(fragment: str, start: int, tag: str):
    """从 start 开始取 <tag> 的内部 HTML，返回 (inner, 结束后位置)。"""
    depth, i = 1, start
    open_re = re.compile(r"<%s\b" % re.escape(tag), re.I)
    close_re = re.compile(r"</%s\s*>" % re.escape(tag), re.I)
    while i < len(fragment) and depth > 0:
        opening = open_re.search(fragment, i)
        closing = close_re.search(fragment, i)
        if not closing:
            return fragment[start:], len(fragment)
        if opening and opening.start() < closing.start():
            depth += 1
            i = opening.end()
        else:
            depth -= 1
            if depth == 0:
                return fragment[start:closing.start()], closing.end()
            i = closing.end()
    return fragment[start:], len(fragment)


def _body(fragment: str) -> str:
    frag = re.sub(r"<(script|style|noscript|iframe|svg)\b[^>]*>.*?</\1>", "",
                  fragment or "", flags=re.S | re.I)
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


def _strip_notes(region: str) -> str:
    """作者注也常写成 blockquote.userstuff，先按 .notes 容器整块摘掉。"""
    for _ in range(30):
        m = re.search(r'<(div|section|aside)\b[^>]*class="[^"]*\bnotes\b[^"]*"[^>]*>',
                      region or "", re.I)
        if not m:
            break
        _, end = _balanced(region, m.end(), m.group(1).lower())
        region = region[:m.start()] + region[end:]
    return region


def _userstuff_blocks(region: str) -> list:
    blocks, pos = [], 0
    pattern = re.compile(
        r'<(div|blockquote|section)\b[^>]*class="[^"]*\buserstuff\b[^"]*"[^>]*>', re.I)
    while True:
        m = pattern.search(region or "", pos)
        if not m:
            break
        inner, end = _balanced(region, m.end(), m.group(1).lower())
        blocks.append(inner)
        pos = end
    return blocks


def _toc_region(html: str) -> str:
    m = TOC_OPEN_RE.search(html or "")
    if not m:
        return ""
    inner, _ = _balanced(html, m.end(), "ol")
    return inner


def _toc_items(fragment: str, base: str) -> list:
    out, seen = [], set()
    for m in A_RE.finditer(fragment or ""):
        attrs = _attrs(m.group(1))
        href = (attrs.get("href") or "").strip()
        if not href:
            continue
        full = urljoin(base, href).split("#", 1)[0]
        if not CH_RE.search(urlsplit(full).path):
            continue
        if full in seen:
            continue
        seen.add(full)
        title = _clean(m.group(2))
        out.append({"title": (title or "Chapter %d" % (len(out) + 1))[:160], "url": full})
    for m in OPT_RE.finditer(fragment or ""):
        attrs = _attrs(m.group(1))
        href = (attrs.get("value") or "").strip()
        if not href:
            continue
        full = urljoin(base, href).split("#", 1)[0]
        if not CH_RE.search(urlsplit(full).path) or full in seen:
            continue
        seen.add(full)
        title = _clean(m.group(2))
        out.append({"title": (title or "Chapter %d" % (len(out) + 1))[:160], "url": full})
    return out


def _fallback_items(html: str, base: str) -> list:
    """没有 ol.chapter.index 时，退化为扫页面里的 chapters 链接 / select.options。"""
    out, seen = [], set()
    for m in A_RE.finditer(html or ""):
        attrs = _attrs(m.group(1))
        href = (attrs.get("href") or "").strip()
        if not href:
            continue
        title = _clean(m.group(2))
        if not title or NOISE_RE.match(title) or len(title) > 160:
            continue
        full = urljoin(base, href).split("#", 1)[0]
        if not CH_RE.search(urlsplit(full).path) or full in seen:
            continue
        seen.add(full)
        out.append({"title": title, "url": full})
    for m in OPT_RE.finditer(html or ""):
        attrs = _attrs(m.group(1))
        href = (attrs.get("value") or "").strip()
        if not href:
            continue
        full = urljoin(base, href).split("#", 1)[0]
        if not CH_RE.search(urlsplit(full).path) or full in seen:
            continue
        seen.add(full)
        title = _clean(m.group(2)) or "Chapter %d" % (len(out) + 1)
        out.append({"title": title[:160], "url": full})
    return out


def _book_name(html: str) -> str:
    pattern = re.compile(
        r'<h2\b[^>]*class="(?=[^"]*\btitle\b)(?=[^"]*\bheading\b)[^"]*"[^>]*>(.*?)</h2>',
        re.S | re.I)
    m = pattern.search(html or "")
    name = _clean(m.group(1)) if m else ""
    if not name:
        name = _meta(html, "og:title")
    name = re.sub(r"\s*[|_]\s*Archive of Our Own.*$", "", name or "", flags=re.I).strip()
    return name[:120]


def _author(html: str) -> str:
    m = re.search(r'<a\b[^>]*rel="author"[^>]*>(.*?)</a>', html or "", re.S | re.I)
    if m:
        return _clean(m.group(1))[:80]
    m = re.search(r'<h3\b[^>]*class="[^"]*\bbyline\b[^"]*"[^>]*>(.*?)</h3>',
                  html or "", re.S | re.I)
    if m:
        name = re.sub(r"^\s*by\s+", "", _clean(m.group(1)), flags=re.I)
        return name[:80]
    return ""


def _heading(region: str) -> str:
    head_re = re.compile(r"<h([1-4])\b([^>]*)>(.*?)</h\1>", re.S | re.I)
    for m in head_re.finditer(region or ""):
        attrs = _attrs(m.group(2))
        cls = (attrs.get("class") or "").lower()
        text = _clean(m.group(3))
        if not (2 <= len(text) <= 200):
            continue
        if "title" in cls and "heading" not in cls:
            return text
    for m in head_re.finditer(region or ""):
        text = _clean(m.group(3))
        if re.search(r"\bchapter\b|第\s*\d+\s*[章节節话話]", text, re.I):
            return text
    return ""


def _content(html: str) -> str:
    region = extract_div(html, "chapters")
    if not region:
        return ""
    region = _strip_notes(region)
    texts = []
    for block in _userstuff_blocks(region):
        text = _body(block)
        if text and text not in texts:
            texts.append(text)
    return "\n\n".join(texts)


def _next(html: str, base: str, current: str) -> str:
    candidates = []
    m = re.search(r'<link\b[^>]+rel="next"[^>]+href="([^"]+)"', html or "", re.I)
    if m:
        candidates.append(m.group(1))
    for m in A_RE.finditer(html or ""):
        attrs = _attrs(m.group(1))
        if "next" not in (attrs.get("rel") or "").lower():
            continue
        candidates.append((attrs.get("href") or "").strip())
    for href in candidates:
        if not href:
            continue
        full = urljoin(base, href).split("#", 1)[0]
        if CH_RE.search(urlsplit(full).path) and full != current:
            return full
    return ""


def parse(html: str, url: str, info: dict) -> dict:
    out = {}
    info = info or {}
    path = urlsplit(url or "").path
    is_chapter = bool(CH_RE.search(path))

    name = _book_name(html)
    if name:
        out["book_name"] = name
    author = _author(html)
    if author:
        out["author"] = author

    region = _toc_region(html)
    items = _toc_items(region, url) if region else _fallback_items(html, url)
    if len(items) >= 2:
        out["chapters"] = items

    if is_chapter:
        chapters_region = extract_div(html, "chapters")
        heading = _heading(chapters_region)
        if heading:
            out["heading"] = heading
        body = _content(html)
        if body:
            out["content"] = body
        m = WORK_RE.match(path)
        if m:
            out["index_url"] = _origin(url) + "/works/" + m.group(1)
        nxt = _next(html, url, url)
        if nxt:
            out["next_url"] = nxt
    return out
