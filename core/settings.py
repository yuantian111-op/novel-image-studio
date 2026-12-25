# -*- coding: utf-8 -*-
"""配置读写（data/settings.json）。"""
from __future__ import annotations

import json
import copy
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUTPUT = ROOT / "output"
CACHE = DATA / "cache"
for _p in (DATA, OUTPUT, CACHE):
    _p.mkdir(parents=True, exist_ok=True)

SETTINGS_FILE = DATA / "settings.json"
_lock = threading.RLock()

DEFAULTS = {
    "llm": {
        "provider": "rule",
        "base_url": "https://api.deepseek.com/v1",
        "api_key": "",
        "model": "deepseek-chat",
        "temperature": 0.7,
        "timeout": 90,
    },
    "image": {
        "backend": "comfyui",
        "comfy_url": "http://127.0.0.1:8188",
        "model": "krea2_turbo-int4_convrot.safetensors",
        "clip": "qwen3vl_4b_fp8_scaled.safetensors",
        "vae": "qwen_image_vae.safetensors",
        "steps": 8,
        "cfg": 1.0,
        "sampler": "euler",
        "scheduler": "simple",
        "custom_workflow": "",
        "openai_base": "https://api.openai.com/v1",
        "openai_key": "",
        "openai_model": "gpt-image-1",
        "sd_url": "http://127.0.0.1:7860",
        "timeout": 600,
    },
    "fetch": {
        "proxy_mode": "system",
        "proxy": "",
        "timeout": 25,
        "retries": 2,
        "delay": 0.8,
        "max_chapters": 5000,
        "lang": "",
    },
    "ui": {
        "style": "cinematic",
        "ratio": "3:4",
        "granularity": "medium",
        "max_scenes": 8,
        "lang": "cn",
        "auto_run": False,
    },
}

SECRET_KEYS = {"api_key", "openai_key"}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load() -> dict:
    with _lock:
        raw = {}
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text("utf-8"))
            except Exception:
                raw = {}
        return _merge(DEFAULTS, raw if isinstance(raw, dict) else {})


def save(patch: dict) -> dict:
    with _lock:
        cur = load()
        merged = _merge(cur, patch or {})
        SETTINGS_FILE.write_text(json.dumps(merged, ensure_ascii=False, indent=2), "utf-8")
        return merged


def masked(cfg: dict | None = None) -> dict:
    """返回给前端的配置：密钥只回传是否已填与尾号。"""
    cfg = copy.deepcopy(cfg or load())
    for section in ("llm", "image"):
        for k in list(cfg.get(section, {})):
            if k in SECRET_KEYS:
                v = cfg[section].get(k) or ""
                cfg[section][k] = ""
                cfg[section][k + "_set"] = bool(v)
                cfg[section][k + "_tail"] = ("…" + v[-4:]) if len(v) >= 8 else ""
    return cfg


def reset() -> dict:
    with _lock:
        if SETTINGS_FILE.exists():
            SETTINGS_FILE.unlink()
        return load()
