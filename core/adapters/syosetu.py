# -*- coding: utf-8 -*-
"""小説家になろう（ncode.syosetu.com）：作品页 /nXXXXxx/，章节页 /nXXXXxx/1/。"""
import re

NAME = "syosetu"
HOSTS = ("ncode.syosetu.com", "novel18.syosetu.com")

EP_RE = re.compile(r'href="(/(n[0-9]{4}[a-z0-9]+)/(\d+)/?)"', re.I)
TAG_RE = re.compile(r"<[^>]+>")
BODY_RE = re.compile(r'<div[^>]+id="novel_honbun"[^>]*>(.*?)</div>', re.S | re.I)


def match(url: str) -> bool:
    return bool(re.search(r"(ncode|novel18)\.syosetu\.com/(n[0-9]{4}[a-z0-9]+)", url or "", re.I))


def parse(html: str, url: str, info: dict) -> dict:
    out = {}
    chapters, seen = [], set()
    for m in EP_RE.finditer(html or ""):
        href, code, num = m.group(1), m.group(2), m.group(3)
        full = "https://ncode.syosetu.com" + href
        if full in seen:
            continue
        seen.add(full)
        chapters.append({"title": "第%s話" % num, "url": full, "_num": int(num)})
    if len(chapters) >= 2:
        chapters.sort(key=lambda c: c.get("_num", 0))
        for c in chapters:
            c.pop("_num", None)
        out["chapters"] = chapters

    if "/episodes/" in "":
        pass
    if re.search(r"/n[0-9]{4}[a-z0-9]+/\d+/?$", url or "", re.I):
        pre = re.search(r'<p[^>]+class="novel_subtitle"[^>]*>(.*?)</p>', html or "", re.S | re.I)
        if pre:
            out["heading"] = TAG_RE.sub("", pre.group(1)).strip()[:80]
        if not (info.get("content") or "").strip():
            body = BODY_RE.search(html or "")
            if body:
                frag = re.sub(r"<br\s*/?>|</p>", "\n", body.group(1), flags=re.I)
                out["content"] = TAG_RE.sub("", frag)
    return out
