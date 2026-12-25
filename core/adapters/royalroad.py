# -*- coding: utf-8 -*-
"""Royal Road：/fiction/<id>/<slug> 目录页 + /chapter/<cid>/<slug> 正文页。"""
import re

NAME = "royalroad"
HOSTS = ("royalroad.com",)

CH_RE = re.compile(r'href="(/fiction/\d+/[^"/]+/chapter/\d+/[^"]*)"[^>]*>(.*?)</a>', re.S | re.I)
TAG_RE = re.compile(r"<[^>]+>")
BODY_RE = re.compile(r'<div[^>]+class="[^"]*chapter-content[^"]*"[^>]*>(.*?)</div>', re.S | re.I)


def match(url: str) -> bool:
    return "royalroad.com/fiction/" in (url or "")


def _text(html: str, pattern: str, group: int = 1) -> str:
    m = re.search(pattern, html or "", re.S | re.I)
    if not m:
        return ""
    return TAG_RE.sub("", m.group(group) or "").strip()


def parse(html: str, url: str, info: dict) -> dict:
    out = {}
    chapters, seen = [], set()
    for m in CH_RE.finditer(html or ""):
        href = m.group(1)
        full = "https://www.royalroad.com" + href
        if full in seen:
            continue
        seen.add(full)
        title = re.sub(r"\s+", " ", TAG_RE.sub("", m.group(2) or "")).strip()
        chapters.append({"title": title[:80] or "Chapter %d" % (len(chapters) + 1), "url": full})
    if chapters:
        out["chapters"] = chapters

    if "/chapter/" in (url or ""):
        head = _text(html, r"<h1[^>]*>(.*?)</h1>")
        if head:
            out["heading"] = head[:80]
        if not (info.get("content") or "").strip():
            body = BODY_RE.search(html or "")
            if body:
                frag = re.sub(r"<br\s*/?>|</p>", "\n", body.group(1), flags=re.I)
                out["content"] = TAG_RE.sub("", frag)
    else:
        name = _text(html, r'<h1[^>]*class="[^"]*font-white[^"]*"[^>]*>(.*?)</h1>') or _text(html, r"<h1[^>]*>(.*?)</h1>")
        if name:
            out["book_name"] = name[:80]
    return out
