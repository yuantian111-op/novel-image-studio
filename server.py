# -*- coding: utf-8 -*-
"""墨影 · 小说转画面 —— 本地服务。

启动：python server.py --port 8760
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import queue
import re
import sys
import threading
import time
import traceback
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from core import backends, books as bookstore, comfy, llm, novel, promptgen, scraper, store, styles
from core.settings import OUTPUT, ROOT, load as load_cfg, masked, save as save_cfg

VERSION = "1.0.0"
BOOT_TIME = time.strftime("%Y-%m-%d %H:%M:%S")
WEB = ROOT / "web"
JOBS = {}
JQ = queue.Queue()
FETCH_JOBS = {}
FQ = queue.Queue()
_health_cache = {"ts": 0.0, "data": None}
_hlock = threading.Lock()


def log(*a):
    print(time.strftime("[%H:%M:%S]"), *a, flush=True)


# ------------------------------------------------------------------ 生图任务

def job_public(job: dict) -> dict:
    return {
        "id": job["id"],
        "status": job["status"],
        "total": job["total"],
        "done": job["done"],
        "current": job.get("current", ""),
        "results": job["results"],
        "errors": job["errors"],
        "started": job["started"],
        "elapsed": round(time.time() - job["t0"], 1),
    }


def _save_image(data: bytes, prefix: str = "nvl") -> tuple:
    d = store.output_dir_for_today()
    name = "%s_%s_%s.png" % (prefix, time.strftime("%H%M%S"), uuid.uuid4().hex[:5])
    p = d / name
    p.write_bytes(data)
    rel = p.relative_to(OUTPUT).as_posix()
    return p, "/output/" + rel


def run_job(job: dict):
    cfg = load_cfg()
    image_cfg = cfg["image"]
    job["status"] = "running"
    job["t0"] = time.time()
    for i, item in enumerate(job["items"]):
        title = item.get("title") or ("图像 %d" % (i + 1))
        job["current"] = title
        try:
            w, h = styles.RATIOS.get(item.get("ratio") or "3:4", (896, 1152))
            seed = item.get("seed")
            if seed in (None, "", -1):
                seed = int(time.time() * 1000) % 900000000
            imgs, meta = backends.generate(
                image_cfg, item["prompt"], item.get("negative", ""),
                w, h, int(seed), item.get("ratio", "3:4"), int(item.get("batch") or 1),
            )
            for b in imgs:
                p, url = _save_image(b)
                entry = {
                    "id": uuid.uuid4().hex[:12],
                    "url": url,
                    "file": str(p),
                    "prompt": item["prompt"],
                    "negative": item.get("negative", ""),
                    "title": title,
                    "sceneId": item.get("sceneId", ""),
                    "ratio": item.get("ratio", "3:4"),
                    "width": w, "height": h,
                    "seed": int(seed),
                    "model": image_cfg.get("model", ""),
                    "backend": image_cfg.get("backend", "comfyui"),
                    "elapsed": meta.get("elapsed", 0),
                    "created": time.strftime("%Y-%m-%d %H:%M:%S"),
                }
                store.gallery_add(entry)
                job["results"].append(entry)
        except Exception as e:
            job["errors"].append({"title": title, "error": str(e)})
            log("生成失败", title, e)
        job["done"] = i + 1
    job["status"] = "done" if job["results"] else "error"
    if not job["results"] and not job["errors"]:
        job["errors"].append({"title": "", "error": "没有生成任何图片"})
    log("任务完成", job["id"], len(job["results"]), "张")


def worker():
    while True:
        job = JQ.get()
        if job is None:
            break
        try:
            run_job(job)
        except Exception:
            job["status"] = "error"
            job["errors"].append({"title": "", "error": traceback.format_exc()[-500:]})
        finally:
            JQ.task_done()


# ------------------------------------------------------------------ 抓取任务

def fetch_job_public(job: dict) -> dict:
    return {
        "id": job["id"],
        "status": job["status"],
        "url": job.get("url", ""),
        "title": job.get("title", ""),
        "total": job.get("total", 0),
        "done": job.get("done", 0),
        "current": job.get("current", ""),
        "bookId": job.get("bookId", ""),
        "mode": job.get("mode", "count"),
        "saved": job.get("saved", 0),
        "error": job.get("error", ""),
        "elapsed": round(time.time() - job.get("t0", time.time()), 1) if job.get("t0") else 0,
    }


def run_fetch(job: dict):
    cfg = load_cfg()
    fcfg = cfg.get("fetch") or {}
    scraper.configure(
        proxy_mode=fcfg.get("proxy_mode") or "system",
        proxy=(fcfg.get("proxy") or "").strip(),
        timeout=float(fcfg.get("timeout") or 25),
        retries=int(fcfg.get("retries") or 0),
        accept_language=fcfg.get("lang") or "",
    )
    job["status"] = "running"
    job["t0"] = time.time()

    state = {"id": job.get("bookId") or ""}
    skip = []
    if state["id"]:
        old = bookstore.get_book(state["id"], with_text=True)
        if old:
            skip = [c.get("url") for c in (old.get("chapters") or []) if c.get("url")]

    def progress(done, total, title):
        job["done"] = done
        job["total"] = total
        job["current"] = title

    def save_partial(partial):
        """每 10 章增量落盘：先建书，再往里并。"""
        if not partial.get("chapters"):
            return
        if not state["id"]:
            meta = bookstore.save_book(dict(partial))
            state["id"] = meta["id"]
            job["bookId"] = meta["id"]
        else:
            bookstore.merge_book(state["id"], partial)
        job["saved"] = (bookstore.get_book(state["id"], with_text=False) or {}).get("chapterCount", 0)

    try:
        book = scraper.crawl(
            job["url"],
            limit=int(job.get("limit") or 10),
            delay=float(job.get("delay") or 0.8),
            progress=progress,
            all_chapters=bool(job.get("all")),
            skip_urls=skip,
            save=save_partial,
            start_at=int(job.get("start") or 0),
            max_chapters=int(fcfg.get("max_chapters") or 5000),
            should_stop=lambda: bool(job.get("cancel")),
        )
        if not (book.get("chapters") or []):
            if book.get("stopped"):
                job["status"] = "cancelled"
                job["current"] = "已停止，本次没有抓到章节"
                return
            if skip:
                meta = bookstore.get_book(state["id"], with_text=False)
                job["bookId"] = state["id"]
                job["title"] = meta.get("title", "")
                job["status"] = "done"
                job["current"] = "没有新章节，已是最新"
                return
            raise RuntimeError("没抓到任何章节：换一个目录页地址，或先确认单章能打开")
        if state["id"]:
            meta = bookstore.merge_book(state["id"], book) or bookstore.save_book(book)
        else:
            meta = bookstore.save_book(book)
        job["bookId"] = meta["id"]
        job["title"] = meta["title"]
        job["saved"] = meta.get("chapters", job.get("saved", 0))
        job["status"] = "cancelled" if book.get("stopped") else "done"
        log("抓取停止" if book.get("stopped") else "抓取完成", meta["title"], meta["chapters"], "章")
    except Exception as e:
        job["status"] = "error"
        job["error"] = str(e)[:300]
        log("抓取失败", e)


def fetch_worker():
    while True:
        job = FQ.get()
        try:
            run_fetch(job)
        except Exception:
            job["status"] = "error"
            job["error"] = traceback.format_exc()[-300:]
        finally:
            FQ.task_done()


# ------------------------------------------------------------------ 业务

def do_analyze(payload: dict) -> dict:
    text = (payload.get("text") or "").strip()
    if len(text) < 20:
        raise ValueError("小说片段太短了，至少贴 20 个字")
    cfg = load_cfg()
    style_id = payload.get("style") or cfg["ui"]["style"]
    ratio = payload.get("ratio") or cfg["ui"]["ratio"]
    lang = payload.get("lang") or cfg["ui"]["lang"]
    granularity = payload.get("granularity") or cfg["ui"]["granularity"]
    max_scenes = int(payload.get("maxScenes") or cfg["ui"]["max_scenes"])
    bible = payload.get("bible") or {}
    if not isinstance(bible, dict):
        bible = {}
    bible = {str(k): str(v) for k, v in bible.items() if v}

    engine = payload.get("engine") or "auto"
    llm_cfg = cfg["llm"]
    use_llm = engine == "llm" or (engine == "auto" and llm_cfg.get("provider") != "rule" and (llm_cfg.get("api_key") or "").strip())
    warning = ""

    if use_llm:
        try:
            scenes = llm.split_and_prompt(llm_cfg, text, style_id, max_scenes, bible,
                                          temperature=float(llm_cfg.get("temperature") or 0.7),
                                          timeout=int(llm_cfg.get("timeout") or 120))
            return {"scenes": scenes, "engine": "llm", "warning": warning,
                    "stats": {"chars": len(text), "scenes": len(scenes)}}
        except Exception as e:
            warning = "大模型不可用，已切回本地规则引擎：%s" % str(e)[:200]
            log("LLM 失败", e)

    raw = novel.split_scenes(text, granularity, max_scenes)
    if not raw:
        raise ValueError("没能从文本里切出分镜")
    out = []
    for sc in raw:
        built = promptgen.build(sc["text"], style_id, bible, ratio, lang,
                                extra=payload.get("extraStyle") or "")
        out.append({
            "index": sc["index"],
            "id": sc["id"],
            "title": sc["title"],
            "text": sc["text"],
            "chars": sc["chars"],
            "prompt": built["prompt"],
            "negative": built["negative"],
            "ratio": built["ratio"],
            "shot": built["shot"],
            "mood": built["emotion"],
            "place": built["place"],
            "style": built["style"],
            "style_name": built["style_name"],
            "features": built["features"],
            "engine": "rule",
        })
    return {"scenes": out, "engine": "rule", "warning": warning,
            "stats": {"chars": len(text), "scenes": len(out)}}


def comfy_health(force: bool = False) -> dict:
    cfg = load_cfg()["image"]
    now = time.time()
    with _hlock:
        if not force and _health_cache["data"] and now - _health_cache["ts"] < 25:
            return _health_cache["data"]
        data = comfy.health(cfg.get("comfy_url") or "http://127.0.0.1:8188")
        data["checked"] = time.strftime("%H:%M:%S")
        _health_cache["data"] = data
        _health_cache["ts"] = now
        return data


def state() -> dict:
    cfg = load_cfg()
    return {
        "ok": True,
        "version": VERSION,
        "pid": os.getpid(),
        "boot": BOOT_TIME,
        "settings": masked(cfg),
        "styles": styles.STYLES,
        "ratios": list(styles.RATIOS.keys()),
        "gallery": store.gallery()[:80],
        "projects": store.list_projects(),
        "comfy": comfy_health(),
    }


# ------------------------------------------------------------------ HTTP

class Handler(BaseHTTPRequestHandler):
    server_version = "NovelStudio/" + VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    # -- helpers
    def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def read_json(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        raw = self.rfile.read(n)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def serve_file(self, path: Path):
        if not path.exists() or not path.is_file():
            self._send(404, b"not found", "text/plain; charset=utf-8")
            return
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        data = path.read_bytes()
        self._send(200, data, ctype)

    def safe_join(self, base: Path, rel: str) -> Path | None:
        rel = urllib.parse.unquote(rel).lstrip("/")
        p = (base / rel).resolve()
        try:
            p.relative_to(base.resolve())
        except Exception:
            return None
        return p

    # -- routes
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        path = u.path
        qs = urllib.parse.parse_qs(u.query)
        try:
            if path in ("/", "/index.html"):
                return self.serve_file(WEB / "index.html")
            if path.startswith("/web/"):
                p = self.safe_join(WEB, path[5:])
                return self.serve_file(p) if p else self._send(403, b"forbidden", "text/plain")
            if path.startswith("/output/"):
                p = self.safe_join(OUTPUT, path[8:])
                return self.serve_file(p) if p else self._send(403, b"forbidden", "text/plain")
            if path == "/api/state":
                return self.json(state())
            if path == "/api/search":
                q = (qs.get("q") or [""])[0].strip()
                if not q:
                    return self.json({"ok": False, "error": "请输入书名"}, 400)
                fcfg = load_cfg().get("fetch") or {}
                scraper.configure(proxy_mode=fcfg.get("proxy_mode") or "system",
                                  proxy=(fcfg.get("proxy") or "").strip(),
                                  timeout=float(fcfg.get("timeout") or 25))
                try:
                    from core import search as searchmod
                    items = searchmod.search(q, limit=10)
                    return self.json({"ok": True, "items": items, "providers": searchmod.providers()})
                except Exception as e:
                    return self.json({"ok": False, "error": "搜索模块不可用：%s" % str(e)[:120]})

            if path == "/api/health/comfy":
                return self.json({"ok": True, "comfy": comfy_health(force=bool(qs.get("force")))})
            if path == "/api/gallery":
                return self.json({"ok": True, "items": store.gallery()[:int(qs.get("limit", ["80"])[0])]})
            if path.startswith("/api/job/"):
                jid = path.split("/")[-1]
                job = JOBS.get(jid)
                if not job:
                    return self.json({"ok": False, "error": "任务不存在"}, 404)
                return self.json({"ok": True, "job": job_public(job)})
            if path.startswith("/api/fetch/job/"):
                jid = path.split("/")[-1]
                job = FETCH_JOBS.get(jid)
                if not job:
                    return self.json({"ok": False, "error": "任务不存在"}, 404)
                return self.json({"ok": True, "job": fetch_job_public(job)})
            if path == "/api/books":
                return self.json({"ok": True, "items": bookstore.list_books()})
            if path.startswith("/api/books/"):
                parts = [p for p in path.split("/") if p]
                if len(parts) >= 4 and parts[3] == "ch":
                    ch = bookstore.get_chapter(parts[2], int(parts[4]) if len(parts) > 4 else 1)
                    if not ch:
                        return self.json({"ok": False, "error": "章节不存在"}, 404)
                    return self.json({"ok": True, "chapter": ch})
                b = bookstore.get_book(parts[2], with_text=bool(qs.get("full")))
                if not b:
                    return self.json({"ok": False, "error": "书不存在"}, 404)
                return self.json({"ok": True, "book": b})
            if path == "/api/projects":
                return self.json({"ok": True, "items": store.list_projects()})
            if path.startswith("/api/projects/"):
                pid = path.split("/")[-1]
                d = store.get_project(pid)
                return self.json({"ok": bool(d), "project": d}) if d else self.json({"ok": False, "error": "没有这个项目"}, 404)
            return self.json({"ok": False, "error": "接口不存在"}, 404)
        except Exception as e:
            traceback.print_exc()
            return self.json({"ok": False, "error": str(e)}, 500)

    def do_DELETE(self):
        u = urllib.parse.urlparse(self.path)
        path = u.path
        if path.startswith("/api/gallery/"):
            ok = store.gallery_remove(path.split("/")[-1])
            return self.json({"ok": ok})
        if path.startswith("/api/projects/"):
            ok = store.delete_project(path.split("/")[-1])
            return self.json({"ok": ok})
        if path.startswith("/api/books/"):
            ok = bookstore.delete_book(path.split("/")[-1])
            return self.json({"ok": ok})
        return self.json({"ok": False, "error": "接口不存在"}, 404)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        path = u.path
        payload = self.read_json()
        try:
            if path == "/api/analyze":
                return self.json({"ok": True, **do_analyze(payload)})

            if path == "/api/characters":
                text = (payload.get("text") or "").strip()
                names = novel.detect_names(text)
                role = novel._pick(novel.ROLE_WORDS, text, 3)
                return self.json({"ok": True, "names": names, "roles": role})

            if path == "/api/generate":
                items = payload.get("items") or ([payload] if payload.get("prompt") else [])
                if not items:
                    return self.json({"ok": False, "error": "没有提示词"}, 400)
                jid = uuid.uuid4().hex[:10]
                job = {"id": jid, "status": "queued", "items": items, "results": [], "errors": [],
                       "total": len(items), "done": 0, "started": time.strftime("%H:%M:%S"), "t0": time.time()}
                JOBS[jid] = job
                JQ.put(job)
                return self.json({"ok": True, "jobId": jid})

            if path == "/api/fetch/preview":
                fcfg = load_cfg().get("fetch") or {}
                scraper.configure(proxy_mode=fcfg.get("proxy_mode") or "system",
                                  proxy=(fcfg.get("proxy") or "").strip(),
                                  timeout=float(fcfg.get("timeout") or 25),
                                  retries=int(fcfg.get("retries") or 0))
                info = scraper.preview(payload.get("url") or "")
                return self.json({"ok": True, **info})

            if path == "/api/fetch/start":
                url = (payload.get("url") or "").strip()
                if not url:
                    return self.json({"ok": False, "error": "请填写地址"}, 400)
                jid = uuid.uuid4().hex[:10]
                bid = payload.get("bookId")
                if not isinstance(bid, str):
                    bid = ""
                mode = "all" if payload.get("mode") == "all" else "count"
                job = {"id": jid, "status": "queued", "url": url,
                       "bookId": bid, "mode": mode,
                       "all": mode == "all",
                       "start": max(0, int(payload.get("start") or 0)),
                       "limit": int(payload.get("limit") or 10),
                       "delay": float(payload.get("delay") or 0.8),
                       "total": int(payload.get("limit") or 10), "done": 0,
                       "current": "", "title": ""}
                FETCH_JOBS[jid] = job
                FQ.put(job)
                return self.json({"ok": True, "jobId": jid})

            if path == "/api/books/import":
                name = payload.get("name") or "导入的小说"
                text = payload.get("text") or ""
                if len(text) < 50:
                    return self.json({"ok": False, "error": "文本太短"}, 400)
                meta = bookstore.import_txt(name, text)
                return self.json({"ok": True, "book": meta})

            if path == "/api/fetch/cancel":
                jid = payload.get("jobId") or ""
                job = FETCH_JOBS.get(jid)
                if not job:
                    return self.json({"ok": False, "error": "任务不存在"}, 404)
                job["cancel"] = True
                return self.json({"ok": True})

            if path == "/api/settings":
                save_cfg(payload or {})
                return self.json({"ok": True, "settings": masked()})

            if path == "/api/settings/reset":
                from core import settings as st
                cfg = st.reset()
                return self.json({"ok": True, "settings": masked(cfg)})

            if path == "/api/test/llm":
                cfg = load_cfg()["llm"]
                if payload.get("api_key"):
                    cfg["api_key"] = payload["api_key"]
                if payload.get("base_url"):
                    cfg["base_url"] = payload["base_url"]
                if payload.get("model"):
                    cfg["model"] = payload["model"]
                return self.json({"ok": True, **llm.test(cfg)})

            if path == "/api/genre":
                title = payload.get("title") or ""
                text = payload.get("text") or ""
                try:
                    from core import genre as gm
                    info = gm.detect(title, text)
                    info["styles"] = gm.styles_for(info.get("genre", "general"))
                    return self.json({"ok": True, **info})
                except Exception as e:
                    return self.json({"ok": True, "genre": "general", "name": "通用",
                                      "style": "cinematic", "confidence": 0.2,
                                      "styles": ["cinematic"], "note": str(e)[:80]})

            if path == "/api/test/net":
                target = (payload.get("url") or "").strip()
                if not target:
                    return self.json({"ok": False, "error": "请填写要测试的地址"}, 400)
                old = dict(scraper.CONFIG)
                scraper.configure(proxy_mode=payload.get("mode") or "system",
                                  proxy=(payload.get("proxy") or "").strip())
                t0 = time.time()
                try:
                    html, final = scraper.fetch(target, timeout=20)
                    m = re.search(r"<title[^>]*>([^<]{0,60})", html or "")
                    return self.json({
                        "ok": True, "ms": int((time.time() - t0) * 1000), "status": 200,
                        "title": (m.group(1).strip() if m else ""), "final": final,
                        "bytes": len(html or ""),
                    })
                except Exception as e:
                    return self.json({"ok": False, "error": str(e)[:200]})
                finally:
                    scraper.configure(**old)

            if path == "/api/test/comfy":
                return self.json({"ok": True, "comfy": comfy_health(force=True)})

            if path == "/api/export":
                scenes = payload.get("scenes") or []
                lines = ["# 分镜与提示词", ""]
                for s in scenes:
                    lines.append("## %s %s" % (s.get("index", ""), s.get("title", "")))
                    lines.append("")
                    lines.append("- 画风：%s  比例：%s  景别：%s" % (s.get("styleName") or s.get("style", ""), s.get("ratio", ""), s.get("shot", "")))
                    lines.append("- 原文：%s" % (s.get("text", "").replace("\n", " ")[:120]))
                    lines.append("")
                    lines.append("**提示词**")
                    lines.append("")
                    lines.append(s.get("prompt", ""))
                    lines.append("")
                    lines.append("**负面词**：%s" % s.get("negative", ""))
                    lines.append("")
                body = "\n".join(lines)
                return self._send(200, body.encode("utf-8"), "text/markdown; charset=utf-8",
                                  {"Content-Disposition": 'attachment; filename="storyboard.md"'})

            if path == "/api/project/save":
                p = store.save_project(payload.get("name") or "", payload)
                return self.json({"ok": True, "project": p})

            return self.json({"ok": False, "error": "接口不存在"}, 404)
        except ValueError as e:
            return self.json({"ok": False, "error": str(e)}, 400)
        except Exception as e:
            traceback.print_exc()
            return self.json({"ok": False, "error": str(e)}, 500)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8760)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()

    threading.Thread(target=worker, daemon=True).start()
    threading.Thread(target=fetch_worker, daemon=True).start()
    try:
        srv = ThreadingHTTPServer((args.host, args.port), Handler)
    except OSError as e:
        log("端口 %d 被占用，请换一个：python server.py --port 8761（%s）" % (args.port, e))
        raise SystemExit(1)
    srv.daemon_threads = True
    log("墨影 · 小说转画面 已启动  http://%s:%d" % (args.host, args.port))
    log("输出目录:", OUTPUT)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        log("已停止")


if __name__ == "__main__":
    main()
