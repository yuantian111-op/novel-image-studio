# -*- coding: utf-8 -*-
"""生图后端分发：ComfyUI 本地 / OpenAI 兼容 / SD WebUI。"""
from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request

from . import comfy


class BackendError(Exception):
    pass


OPENAI_SIZES = {"1:1": "1024x1024", "4:3": "1536x1024", "3:2": "1536x1024", "16:9": "1536x1024",
                "2.35:1": "1536x1024", "4:5": "1024x1536", "3:4": "1024x1536", "2:3": "1024x1536",
                "9:16": "1024x1536"}


def _post_json(url: str, payload: dict, key: str = "", timeout: float = 300):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        raise BackendError("接口返回 %s：%s" % (e.code, e.read().decode("utf-8", "replace")[:400]))
    except Exception as e:
        raise BackendError("连接失败：%s" % e)


def generate(cfg: dict, prompt: str, negative: str, width: int, height: int,
             seed: int, ratio: str = "3:4", batch: int = 1) -> tuple:
    backend = cfg.get("backend") or "comfyui"
    if backend == "comfyui":
        return comfy.generate(cfg, prompt, negative, width, height, seed, batch)

    if backend == "openai":
        base = (cfg.get("openai_base") or "https://api.openai.com/v1").rstrip("/")
        url = base + "/images/generations"
        payload = {
            "model": cfg.get("openai_model") or "gpt-image-1",
            "prompt": prompt,
            "n": 1,
            "size": OPENAI_SIZES.get(ratio, "1024x1024"),
        }
        data = _post_json(url, payload, (cfg.get("openai_key") or "").strip(), timeout=float(cfg.get("timeout") or 300))
        items = data.get("data") or []
        out = []
        for it in items:
            if it.get("b64_json"):
                out.append(base64.b64decode(it["b64_json"]))
            elif it.get("url"):
                with urllib.request.urlopen(it["url"], timeout=120) as r:
                    out.append(r.read())
        if not out:
            raise BackendError("接口没有返回图片：%s" % json.dumps(data, ensure_ascii=False)[:300])
        return out, {"provider": "openai"}

    if backend == "sdwebui":
        base = (cfg.get("sd_url") or "http://127.0.0.1:7860").rstrip("/")
        payload = {
            "prompt": prompt,
            "negative_prompt": negative,
            "width": int(width), "height": int(height),
            "steps": int(cfg.get("steps") or 28),
            "cfg_scale": float(cfg.get("cfg") or 6.5),
            "seed": int(seed),
            "batch_size": int(batch),
            "sampler_name": "DPM++ 2M",
        }
        data = _post_json(base + "/sdapi/v1/txt2img", payload, timeout=float(cfg.get("timeout") or 600))
        out = [base64.b64decode(x) for x in (data.get("images") or [])]
        if not out:
            raise BackendError("SD WebUI 没有返回图片")
        return out, {"provider": "sdwebui"}

    raise BackendError("未知后端：%s" % backend)
