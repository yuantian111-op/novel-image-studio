# -*- coding: utf-8 -*-
"""书库：把抓取/导入的小说存在本地，供阅读器按章读取。"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from pathlib import Path

from .settings import DATA
from .scraper import split_txt

BOOKS = DATA / "books"
BOOKS.mkdir(parents=True, exist_ok=True)
INDEX = BOOKS / "index.json"
_lock = threading.RLock()
CJK = re.compile(r"[一-龥]")


def _read(p: Path, default):
    try:
        return json.loads(p.read_text("utf-8"))
    except Exception:
        return default


def _write(p: Path, obj):
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), "utf-8")
    tmp.replace(p)


def _index() -> list:
    data = _read(INDEX, [])
    return data if isinstance(data, list) else []


def _save_index(items: list):
    _write(INDEX, items)


def _meta_of(book: dict) -> dict:
    return {
        "id": book["id"],
        "title": book.get("title") or "未命名",
        "author": book.get("author") or "",
        "source": book.get("source") or "",
        "origin": book.get("origin") or "web",
        "chapters": len(book.get("chapters") or []),
        "chars": sum(int(c.get("chars") or 0) for c in (book.get("chapters") or [])),
        "created": book.get("created") or "",
        "updated": book.get("updated") or "",
    }


def save_book(book: dict) -> dict:
    with _lock:
        bid = book.get("id") or uuid.uuid4().hex[:10]
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        book["id"] = bid
        book.setdefault("created", now)
        book["updated"] = now
        for i, ch in enumerate(book.get("chapters") or []):
            ch["index"] = i + 1
            ch.setdefault("chars", len(CJK.findall(ch.get("text") or "")))
        _write(BOOKS / (bid + ".json"), book)
        _cache.pop(bid, None)
        items = [x for x in _index() if x.get("id") != bid]
        items.insert(0, _meta_of(book))
        _save_index(items)
        return _meta_of(book)


def merge_book(bid: str, book: dict) -> dict | None:
    """补抓：把新章节并进已有书，按 URL 去重，按章节号重排。"""
    if not isinstance(bid, str) or not bid:
        return None
    with _lock:
        old = get_book(bid, with_text=True)
        if not old:
            return save_book(book)
        have = {c.get("url") for c in old.get("chapters") or []}
        added = 0
        for c in book.get("chapters") or []:
            if c.get("url") and c["url"] in have:
                continue
            old["chapters"].append(c)
            if c.get("url"):
                have.add(c["url"])
            added += 1
        from .scraper import chapter_number
        nums = [chapter_number(c.get("title") or "") for c in old["chapters"]]
        if all(n > 0 for n in nums):
            pair = sorted(zip(nums, old["chapters"]), key=lambda x: x[0])
            old["chapters"] = [c for _, c in pair]
        old["title"] = book.get("title") or old.get("title")
        old["author"] = old.get("author") or book.get("author") or ""
        meta = save_book(old)
        meta["added"] = added
        return meta


def list_books() -> list:
    with _lock:
        return _index()


_cache = {}


def _load_cached(bid: str) -> dict | None:
    p = BOOKS / (bid + ".json")
    if not p.exists():
        _cache.pop(bid, None)
        return None
    mtime = p.stat().st_mtime
    hit = _cache.get(bid)
    if hit and hit[0] == mtime:
        return hit[1]
    book = _read(p, None)
    if not isinstance(book, dict):
        return None
    if len(_cache) > 4:
        _cache.pop(next(iter(_cache)), None)
    _cache[bid] = (mtime, book)
    return book


def get_book(bid: str, with_text: bool = False) -> dict | None:
    if not isinstance(bid, str) or not bid:
        return None
    book = _load_cached(bid)
    if not book:
        return None
    if not with_text:
        book = dict(book)
        chs = book.get("chapters") or []
        book["chapterCount"] = len(chs)
        book["chars"] = sum(int(c.get("chars") or 0) for c in chs)
        book["chapters"] = [
            {"index": c.get("index"), "title": c.get("title"), "chars": c.get("chars")}
            for c in chs
        ]
    return book


def get_chapter(bid: str, n: int) -> dict | None:
    book = get_book(bid, with_text=True)
    if not book:
        return None
    chs = book.get("chapters") or []
    if n < 1 or n > len(chs):
        return None
    ch = chs[n - 1]
    return {
        "index": ch.get("index", n),
        "title": ch.get("title", ""),
        "text": ch.get("text", ""),
        "chars": ch.get("chars", 0),
        "total": len(chs),
        "bookTitle": book.get("title", ""),
        "prev": n - 1 if n > 1 else 0,
        "next": n + 1 if n < len(chs) else 0,
    }


def delete_book(bid: str) -> bool:
    with _lock:
        p = BOOKS / (bid + ".json")
        if not p.exists():
            return False
        p.unlink()
        _cache.pop(bid, None)
        _save_index([x for x in _index() if x.get("id") != bid])
        return True


def import_txt(name: str, text: str) -> dict:
    chapters = split_txt(text)
    book = {
        "title": (name or "导入的小说").strip()[:60],
        "author": "",
        "source": "本地 TXT",
        "origin": "txt",
        "chapters": [
            {"index": i + 1, "title": c["title"], "text": c["text"],
             "chars": len(CJK.findall(c["text"]))}
            for i, c in enumerate(chapters)
        ],
    }
    return save_book(book)


def rename(bid: str, title: str) -> dict | None:
    book = get_book(bid, with_text=True)
    if not book:
        return None
    book["title"] = (title or book["title"]).strip()[:60]
    return save_book(book)
