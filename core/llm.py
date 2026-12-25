# -*- coding: utf-8 -*-
"""OpenAI 兼容的对话接口：用于「AI 读小说 → 写提示词」。"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

from . import styles

FENCE = chr(96) * 3


class LLMError(Exception):
    pass


def _endpoint(base: str) -> str:
    base = (base or "").strip().rstrip("/")
    if not base:
        raise LLMError("未填写接口地址")
    if base.endswith("/chat/completions"):
        return base
    if re.search(r"/v\d+$", base):
        return base + "/chat/completions"
    return base + "/v1/chat/completions"


def chat(cfg: dict, messages: list, temperature: float = 0.7, timeout: int = 90) -> str:
    key = (cfg.get("api_key") or "").strip()
    url = _endpoint(cfg.get("base_url", ""))
    body = {
        "model": cfg.get("model") or "gpt-4o-mini",
        "messages": messages,
        "temperature": temperature,
        "stream": False,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + (key or "none"),
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:600]
        raise LLMError("接口返回 %s：%s" % (e.code, detail))
    except Exception as e:
        raise LLMError("连接失败：%s" % e)
    try:
        data = json.loads(raw)
        return data["choices"][0]["message"]["content"] or ""
    except Exception:
        raise LLMError("返回格式无法解析：%s" % raw[:400])


def _strip_fence(text: str) -> str:
    t = (text or "").strip()
    if t.startswith(FENCE):
        t = t[len(FENCE):]
    if t.endswith(FENCE):
        t = t[: -len(FENCE)]
    t = t.strip()
    if t[:4].lower() == "json":
        t = t[4:].lstrip()
    return t


def _extract_json(text: str):
    t = _strip_fence(text)
    if not t:
        raise LLMError("模型返回为空")
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end <= start:
        raise LLMError("模型没有返回 JSON")
    return json.loads(t[start:end + 1])


SYSTEM = (
    "你是一位资深电影分镜师，同时精通 AI 绘画提示词工程。"
    "你的任务是把中文小说片段拆成独立的画面镜头，并为每个镜头写出一条可直接送进文生图模型的中文提示词。"
    "提示词必须具体、可拍：写清主体外观与服饰、动作瞬间、环境、光线、景别与镜头、画风。"
    "不要在提示词里出现人物姓名、书名、章节名，不要要求画面出现任何文字、字幕、水印。"
    "只输出 JSON，不要解释。"
)

USER_TMPL = """请处理下面这段小说。

要求：
1. 按叙事节拍切成 1-{max_scenes} 个镜头，每个镜头只表现一个瞬间；
2. 每个镜头写一条 110~220 字的中文提示词，句式是自然语言长句，逗号分隔短语；
3. 统一画风锚（必须原样出现在每条提示词末尾）：{anchor}
4. 不要泄露角色姓名，用「少女/青年男子/白衣剑客」这类可视觉化的称谓替代；
5. 负面词按画风给一组通用的即可；
6. ratio 从这些里选：1:1, 4:3, 3:2, 16:9, 4:5, 3:4, 2:3, 9:16。

输出 JSON（严格按此结构，不要多余字段）：
{{"scenes":[{{"title":"6字以内的镜头名","source":"对应原文摘录，40字以内","prompt":"提示词","negative":"负面词","ratio":"3:4","shot":"景别","characters":["出场角色描述"],"mood":"情绪"}}]}}

角色外观设定（如果有人物出现，请把外观写进提示词，保持跨镜头一致）：
{bible}

小说原文：
{text}
"""


def split_and_prompt(cfg: dict, text: str, style_id: str = "cinematic",
                     max_scenes: int = 8, bible: dict | None = None,
                     temperature: float = 0.7, timeout: int = 120) -> list:
    st = styles.style_by_id(style_id)
    bible_lines = []
    for k, v in (bible or {}).items():
        if isinstance(v, str) and v.strip():
            bible_lines.append("- %s：%s" % (k, v.strip()))
    bible_txt = "\n".join(bible_lines) if bible_lines else "（未提供，按原文推断）"
    user = USER_TMPL.format(
        max_scenes=max_scenes,
        anchor=st["anchor"],
        bible=bible_txt,
        text=text[:6000],
    )
    raw = chat(cfg, [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": user},
    ], temperature=temperature, timeout=timeout)
    data = _extract_json(raw)
    scenes = data.get("scenes") or []
    out = []
    for i, s in enumerate(scenes):
        if not isinstance(s, dict) or not (s.get("prompt") or "").strip():
            continue
        out.append({
            "index": i + 1,
            "id": "sc%d" % (i + 1),
            "title": (s.get("title") or "分镜 %d" % (i + 1)).strip()[:24],
            "text": (s.get("source") or "").strip(),
            "chars": len(s.get("source") or ""),
            "prompt": s["prompt"].strip(),
            "negative": (s.get("negative") or st["negative"]).strip(),
            "ratio": s.get("ratio") if s.get("ratio") in styles.RATIOS else st["ratio"],
            "shot": (s.get("shot") or "").strip(),
            "mood": (s.get("mood") or "").strip(),
            "style": st["id"],
            "style_name": st["name"],
            "engine": "llm",
        })
    if not out:
        raise LLMError("模型没有返回可用的镜头")
    return out


def test(cfg: dict) -> dict:
    txt = chat(cfg, [{"role": "user", "content": "只回复两个字：可用"}], temperature=0, timeout=30)
    return {"ok": True, "reply": (txt or "").strip()[:40]}
