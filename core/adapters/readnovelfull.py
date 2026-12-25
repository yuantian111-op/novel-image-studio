# -*- coding: utf-8 -*-
"""ReadNovelFull（readnovelfull.com / novelfull.com）：目录 /<slug>.html，
章节 /<slug>/chapter-<n>.html。正文 #chr-content，目录 .list-chapter。
"""
import html as htmllib
import re
from urllib.parse import urljoin, urlsplit

from ._util import extract_div, strip_tags

NAME = "readnovelfull"
HOSTS = ("readnovelfull.com", "novelfull.com")

A_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S | re.I)
ATTR_RE = re.compile(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
CHAPTER_RE = re.compile(r"^/([^/]+)/chapter-([^/]+?)\.html$", re.I)
BOOK_RE = re.compile(r"^/([^/]+)\.html$", re.I)
STATIC_SLUGS = {
    "novel-list", "genre", "genres", "completed", "ongoing", "hot", "latest",
    "about", "contact", "privacy-policy", "terms", "terms-of-service", "dmca",
    "faq", "search", "login", "register", "bookmark", "ranking", "home",
}
NAV_TITLE_RE = re.compile(
    r"^(?:read (?:first|latest|more) chapter|start reading|next chapter|previous chapter|"
    r"prev chapter|chapter list|table of contents)$", re.I)
NOISE_RE = re.compile(
    r"^[\s←→«»\-–—]*(advertisement|sponsored|previous chapter|next chapter|"
    r"chapter list|table of contents|report chapter|report an error|"
    r"readnovelfull|novelfull|home|login|sign up|register|share|comments?|read more)\b", re.I)


def match(url: str) -> bool:
    try:
        parts = urlsplit(url or "")
    except Exception:
        return False
    host = (parts.netloc or "").lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    if not any(host == h or host.endswith("." + h) for h in HOSTS):
        return False
    path = parts.path or ""
    slug, _ = _slug(path)
    if not slug or slug.lower() in STATIC_SLUGS:
        return False
    return bool(CHAPTER_RE.match(path) or BOOK_RE.match(path))


def _origin(url: str) -> str:
    parts = urlsplit(url or "")
    return "%s://%s" % (parts.scheme or "https", parts.netloc or "readnovelfull.com")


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


def _slug(path: str):
    m = CHAPTER_RE.match(path or "")
    if m:
        return m.group(1), True
    m = BOOK_RE.match(path or "")
    if m:
        return m.group(1), False
    return "", False


def _chapter_title(attrs: dict, inner: str, number: int) -> str:
    text = _clean(inner)
    title = _clean(attrs.get("title") or "")
    if len(title) > len(text):
        text = title
    return (text or "Chapter %d" % number)[:160]


def _chapters(html: str, base: str, slug: str) -> list:
    out, seen = [], set()
    for m in A_RE.finditer(html or ""):
        attrs = _attrs(m.group(1))
        href = (attrs.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        full = urljoin(base, href).split("#", 1)[0]
        hit = CHAPTER_RE.match(urlsplit(full).path)
        if not hit or hit.group(1).lower() != slug.lower():
            continue
        link_text = _clean(m.group(2))
        if NAV_TITLE_RE.match(link_text):
            continue
        title = _chapter_title(attrs, m.group(2), len(out) + 1)
        if NAV_TITLE_RE.match(title):
            continue
        if full in seen:
            continue
        seen.add(full)
        out.append({"title": title, "url": full})
    return out


def _book_name(html: str) -> str:
    name = ""
    for pat in (
        r'<h[1-4][^>]*class="[^"]*\btitle\b[^"]*"[^>]*>(.*?)</h[1-4]>',
        r'<h1[^>]*>(.*?)</h1>',
    ):
        for m in re.finditer(pat, html or "", re.S | re.I):
            candidate = _clean(m.group(1))
            if candidate and candidate.lower() not in ("readnovelfull", "novelfull", "home"):
                name = candidate
                break
        if name:
            break
    if not name:
        name = _meta(html, "og:novel:book_name") or _meta(html, "og:title")
    name = re.sub(r"\s*[-|_]\s*(?:ReadNovelFull|NovelFull|Read.*)$", "", name or "",
                  flags=re.I).strip()
    if not name or name.lower() in ("readnovelfull", "novelfull", "home"):
        return ""
    return name[:100]


def _heading(html: str, info: dict) -> str:
    book = _norm((info or {}).get("book_name") or "")
    patterns = (
        r'<h[1-6][^>]*class="[^"]*chr-title[^"]*"[^>]*>(.*?)</h[1-6]>',
        r'<h[1-6][^>]*class="[^"]*chapter-title[^"]*"[^>]*>(.*?)</h[1-6]>',
        r'<a[^>]*class="[^"]*chr-title[^"]*"[^>]*>(.*?)</a>',
        r'<h2[^>]*class="[^"]*chapter[^"]*"[^>]*>(.*?)</h2>',
        r"<h1[^>]*>(.*?)</h1>",
    )
    for pat in patterns:
        for m in re.finditer(pat, html or "", re.S | re.I):
            head = _clean(m.group(1))
            if not (2 <= len(head) <= 160):
                continue
            if head.lower() in ("readnovelfull", "novelfull", "home"):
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
    for marker in ("chr-content", "chapter-content", "chapter_content"):
        fragment = extract_div(html, marker)
        if not fragment:
            continue
        text = _trim_heading(_body(fragment), heading)
        if text:
            return text
    return ""


def _next(html: str, base: str, current: str, slug: str) -> str:
    candidates = []
    m = re.search(r'<link\b[^>]+rel="next"[^>]+href="([^"]+)"', html or "", re.I)
    if m:
        candidates.append(m.group(1))
    for m in A_RE.finditer(html or ""):
        attrs = _attrs(m.group(1))
        text = _clean(m.group(2)).strip(" ←→«»").lower()
        marker = (attrs.get("id") or "").lower()
        cls = (attrs.get("class") or "").lower()
        if ("next" in marker or re.search(r"\bnext\b", cls)
                or text in ("next chapter", "next") or text.startswith("next chapter")):
            candidates.append((attrs.get("href") or "").strip())
    for href in candidates:
        if not href:
            continue
        full = urljoin(base, href).split("#", 1)[0]
        hit = CHAPTER_RE.match(urlsplit(full).path)
        if hit and hit.group(1).lower() == slug.lower() and full != current:
            return full
    return ""


def parse(html: str, url: str, info: dict) -> dict:
    out = {}
    info = info or {}
    path = urlsplit(url or "").path
    slug, is_chapter = _slug(path)

    if not is_chapter:
        chapters = _chapters(html, url, slug)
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
    if slug:
        out["index_url"] = _origin(url) + "/" + slug + ".html"
        nxt = _next(html, url, url, slug)
        if nxt:
            out["next_url"] = nxt
    return out
