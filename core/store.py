# -*- coding: utf-8 -*-
"""画廊、项目、导出文件的持久化。"""
from __future__ import annotations

import json
import time
import uuid
import threading
from pathlib import Path
from .settings import DATA, OUTPUT

_glock = threading.RLock()
GALLERY = DATA / "gallery.json"
PROJECTS = DATA / "projects"
PROJECTS.mkdir(parents=True, exist_ok=True)


def _read_json(p: Path, default):
    try:
        return json.loads(p.read_text("utf-8"))
    except Exception:
        return default


def _write_json(p: Path, obj):
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(p)


def gallery() -> list:
    with _glock:
        data = _read_json(GALLERY, [])
        return data if isinstance(data, list) else []


def gallery_add(item: dict) -> dict:
    with _glock:
        items = gallery()
        items.insert(0, item)
        del items[400:]
        _write_json(GALLERY, items)
        return item


def gallery_remove(img_id: str) -> bool:
    with _glock:
        items = gallery()
        keep = [x for x in items if x.get("id") != img_id]
        changed = len(keep) != len(items)
        if changed:
            _write_json(GALLERY, keep)
        return changed


def gallery_clear() -> None:
    with _glock:
        _write_json(GALLERY, [])


def save_project(name: str, payload: dict) -> dict:
    with _glock:
        pid = payload.get("id") or uuid.uuid4().hex[:10]
        payload = dict(payload)
        payload["id"] = pid
        payload["name"] = name or payload.get("name") or "未命名项目"
        payload["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
        if not payload.get("created"):
            payload["created"] = payload["updated"]
        _write_json(PROJECTS / (pid + ".json"), payload)
        return payload


def list_projects() -> list:
    out = []
    for p in sorted(PROJECTS.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        d = _read_json(p, {})
        if not isinstance(d, dict):
            continue
        out.append({
            "id": d.get("id", p.stem),
            "name": d.get("name", p.stem),
            "updated": d.get("updated", ""),
            "scenes": len(d.get("scenes", []) or []),
        })
    return out


def get_project(pid: str) -> dict | None:
    p = PROJECTS / (pid + ".json")
    if not p.exists():
        return None
    d = _read_json(p, None)
    return d if isinstance(d, dict) else None


def delete_project(pid: str) -> bool:
    p = PROJECTS / (pid + ".json")
    if p.exists():
        p.unlink()
        return True
    return False


def output_dir_for_today() -> Path:
    d = OUTPUT / time.strftime("%Y%m%d")
    d.mkdir(parents=True, exist_ok=True)
    return d
