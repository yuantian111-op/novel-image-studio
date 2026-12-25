# -*- coding: utf-8 -*-
"""カクヨム（kakuyomu.jp）：作品页目录 + 单话正文。"""
import re

from ._util import extract_div, strip_tags

NAME = "kakuyomu"
HOSTS = ("kakuyomu.jp",)

EP_RE = re.compile(r'href="(/works/(\d+)/episodes/(\d+))"[^>]*>(.*?)</a>', re.S | re.I)
SKIP_TEXT = ("から読む", "読む", "目次", "作品情報", "レビュー", "感想")


def match(url: str) -> bool:
    return "kakuyomu.jp/works/" in (url or "")


def _title_prefix(html: str) -> str:
    m = re.search(r"<title[^>]*>(.{0,200}?)</title>", html or "", re.S)
    if not m:
        return ""
    t = re.sub(r"\s+", " ", m.group(1)).strip()
    t = t.split(" - ")[0]
    t = re.sub(r"[（(][^）)]{1,24}[）)]\s*$", "", t)
    return t.strip()


def parse(html: str, url: str, info: dict) -> dict:
    out = {}
    episodes, seen = [], set()
    for m in EP_RE.finditer(html or ""):
        href = m.group(1)
        full = "https://kakuyomu.jp" + href
        if full in seen:
            continue
        title = re.sub(r"\s+", " ", strip_tags(m.group(4) or "")).strip()
        title = re.sub(r"\d{4}年\d{1,2}月\d{1,2}日\s*公開", "", title).strip()
        if any(w in title for w in SKIP_TEXT):
            continue
        seen.add(full)
        episodes.append({"title": (title or "第%d話" % (len(episodes) + 1))[:60], "url": full})

    if episodes:
        out["chapters"] = episodes
        name = _title_prefix(html)
        if name:
            out["book_name"] = name

    if "/episodes/" in (url or ""):
        head = _title_prefix(html)
        if head:
            out["heading"] = head
        body = extract_div(html, "widget-episodeBody")
        if body:
            out["content"] = strip_tags(body).strip()
    return out
