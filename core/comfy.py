# -*- coding: utf-8 -*-
"""ComfyUI 客户端：提交 Krea 2 工作流、轮询、取图。"""
from __future__ import annotations

import json
import time
import uuid
import urllib.error
import urllib.parse
import urllib.request


class ComfyError(Exception):
    pass


MODEL_PROFILES = {
    "krea2_turbo-int4_convrot.safetensors": ("Krea 2 Turbo · int4（最快）", 8, 1.0),
    "krea2_turbo_int8_convrot.safetensors": ("Krea 2 Turbo · int8", 8, 1.0),
    "krea2_turbo_anime_fp8_e4m3.safetensors": ("Krea 2 Turbo Anime", 8, 1.0),
    "krea2_raw_fp8_scaled.safetensors": ("Krea 2 RAW · fp8（最细）", 28, 4.0),
}


def _get(url: str, timeout: float = 20.0):
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _post(url: str, payload: dict, timeout: float = 30.0):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def health(base: str) -> dict:
    base = (base or "").rstrip("/")
    try:
        raw = _get(base + "/system_stats", timeout=6)
        stats = json.loads(raw.decode("utf-8", "replace"))
    except Exception as e:
        return {"online": False, "error": str(e)[:200]}
    models, clips, vaes = [], [], []
    try:
        info = json.loads(_get(base + "/object_info/UNETLoader", timeout=15).decode("utf-8", "replace"))
        models = info["UNETLoader"]["input"]["required"]["unet_name"][0]
    except Exception:
        pass
    try:
        info = json.loads(_get(base + "/object_info/CLIPLoader", timeout=15).decode("utf-8", "replace"))
        clips = info["CLIPLoader"]["input"]["required"]["clip_name"][0]
    except Exception:
        pass
    try:
        info = json.loads(_get(base + "/object_info/VAELoader", timeout=15).decode("utf-8", "replace"))
        vaes = info["VAELoader"]["input"]["required"]["vae_name"][0]
    except Exception:
        pass
    sysinfo = stats.get("system") or {}
    return {
        "online": True,
        "version": sysinfo.get("comfyui_version") or "",
        "vram_total": sysinfo.get("vram_total"),
        "vram_free": sysinfo.get("vram_free"),
        "models": models,
        "clips": clips,
        "vaes": vaes,
        "profiles": {k: {"label": v[0], "steps": v[1], "cfg": v[2]} for k, v in MODEL_PROFILES.items()},
    }


def build_workflow(cfg: dict, prompt: str, negative: str, width: int, height: int,
                   seed: int, batch: int = 1) -> tuple:
    model = cfg.get("model") or "krea2_turbo-int4_convrot.safetensors"
    prof = MODEL_PROFILES.get(model)
    steps = int(cfg.get("steps") or (prof[1] if prof else 8))
    cfgv = float(cfg.get("cfg") or (prof[2] if prof else 1.0))
    if prof and prof[2] >= 3 and steps < 20:
        steps, cfgv = prof[1], prof[2]
    workflow = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": model, "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {
            "clip_name": cfg.get("clip") or "qwen3vl_4b_fp8_scaled.safetensors", "type": "krea2"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": cfg.get("vae") or "qwen_image_vae.safetensors"}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": negative or "低画质，模糊，水印，文字，畸形", "clip": ["2", 0]}},
        "6": {"class_type": "EmptySD3LatentImage", "inputs": {"width": int(width), "height": int(height), "batch_size": int(batch)}},
        "7": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["6", 0],
            "seed": int(seed), "steps": steps, "cfg": cfgv,
            "sampler_name": cfg.get("sampler") or "euler",
            "scheduler": cfg.get("scheduler") or "simple", "denoise": 1.0}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": "novel"}},
    }
    return workflow, {"steps": steps, "cfg": cfgv}


def submit_workflow(base: str, workflow: dict, timeout: float = 30.0) -> str:
    try:
        r = _post(base.rstrip("/") + "/prompt", {"prompt": workflow, "client_id": "novel-" + uuid.uuid4().hex[:8]}, timeout)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:800]
        raise ComfyError("ComfyUI 拒绝执行：%s" % detail)
    except Exception as e:
        raise ComfyError("无法连接 ComfyUI：%s" % e)
    node_errors = r.get("node_errors") or {}
    if node_errors and not r.get("prompt_id"):
        raise ComfyError("节点报错：%s" % json.dumps(node_errors, ensure_ascii=False)[:600])
    if not r.get("prompt_id"):
        raise ComfyError("提交失败：%s" % json.dumps(r, ensure_ascii=False)[:400])
    return r["prompt_id"]


def wait(base: str, prompt_id: str, timeout: float = 900.0, interval: float = 1.2) -> dict:
    base = base.rstrip("/")
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(interval)
        try:
            h = json.loads(_get(base + "/history/" + prompt_id, timeout=20).decode("utf-8", "replace"))
        except Exception:
            continue
        item = h.get(prompt_id)
        if not item:
            continue
        status = item.get("status") or {}
        if status.get("status_str") == "error":
            msgs = status.get("messages") or []
            detail = ""
            for m in msgs:
                if isinstance(m, list) and len(m) > 1 and isinstance(m[1], dict):
                    detail = m[1].get("exception_message") or detail
            raise ComfyError("生成出错：%s" % (detail or "未知错误")[:400])
        if status.get("completed"):
            return item
    raise ComfyError("生成超时（%.0f 秒）" % timeout)


def fetch_images(base: str, item: dict) -> list:
    base = base.rstrip("/")
    out = []
    for node_id, node_out in (item.get("outputs") or {}).items():
        for img in (node_out.get("images") or []):
            q = urllib.parse.urlencode({
                "filename": img.get("filename", ""),
                "subfolder": img.get("subfolder", ""),
                "type": img.get("type", "output"),
            })
            try:
                out.append(_get(base + "/view?" + q, timeout=60))
            except Exception as e:
                raise ComfyError("取图失败：%s" % e)
    if not out:
        raise ComfyError("工作流没有输出图片")
    return out


def generate(cfg: dict, prompt: str, negative: str, width: int, height: int,
             seed: int, batch: int = 1) -> tuple:
    base = (cfg.get("comfy_url") or "http://127.0.0.1:8188").rstrip("/")
    t0 = time.time()
    custom = (cfg.get("custom_workflow") or "").strip()
    if custom:
        text = custom
        for k, v in {
            "{{prompt}}": prompt, "{{negative}}": negative, "{{width}}": str(width),
            "{{height}}": str(height), "{{seed}}": str(seed), "{{steps}}": str(cfg.get("steps") or 8),
            "{{cfg}}": str(cfg.get("cfg") or 1.0),
        }.items():
            text = text.replace(k, json.dumps(v, ensure_ascii=False)[1:-1])
        workflow = json.loads(text)
        meta = {"steps": cfg.get("steps"), "cfg": cfg.get("cfg"), "custom": True}
    else:
        workflow, meta = build_workflow(cfg, prompt, negative, width, height, seed, batch)
    pid = submit_workflow(base, workflow)
    item = wait(base, pid, timeout=float(cfg.get("timeout") or 900))
    images = fetch_images(base, item)
    meta["elapsed"] = round(time.time() - t0, 1)
    return images, meta
