# -*- coding: utf-8 -*-
"""把小说片段编译成可用的生图提示词（本地规则引擎）。"""
from __future__ import annotations

from . import novel, styles

VERB_MAP = {"站在": "立于", "坐在": "坐在", "靠在": "倚在", "行走": "行走在", "穿过": "穿过"}
QUALITY = "超高清细节，质感扎实，构图考究"
QUALITY_EN = "cinematic lighting, volumetric light, shallow depth of field, 35mm film grain, ultra detailed, masterpiece"


def _subject(text: str, feat: dict, bible: dict) -> tuple:
    names = feat.get("names") or []
    name = names[0]["name"] if names else ""
    look = ""
    for k, v in (bible or {}).items():
        if k and isinstance(v, str) and v.strip() and k in text:
            name, look = k, v.strip()
            break
    if not look and name and bible.get(name):
        look = str(bible.get(name)).strip()
    role = "女子" if name in ("她", "") else ("男子" if name == "他" else "")
    if not role:
        rw = feat.get("role_words") or []
        if rw:
            role = rw[0]
        elif "她" in text:
            role = "女子"
        elif "他" in text:
            role = "男子"
        elif look:
            fem = ("长发", "裙", "娥", "眉眼", "纤细", "少女", "姑娘", "簪", "纱", "清冷", "柔")
            masc = ("剑眉", "胡", "魁梧", "高大", "少年", "男子", "须", "硬朗", "青年")
            role = "女子" if sum(w in look for w in fem) > sum(w in look for w in masc) else "年轻人"
        else:
            role = "人物"
    if look:
        desc = ("一位年轻的%s，%s" % (role, look)) if role != "人物" else ("一位人物，%s" % look)
    else:
        cloth = (feat.get("clothing") or [""])[0]
        desc = ("身着%s的%s" % (cloth, role)) if cloth else ("年轻的%s" % role if role != "人物" else "人物")
    return name, desc


def _action(feat: dict) -> tuple:
    """返回 (动作短语, 是否已带地点)。"""
    acts = feat.get("actions") or []
    place = feat.get("place") or ""
    if not acts:
        if place:
            return ("静立于%s" % place, True)
        return ("", False)
    a = acts[0]
    if a in VERB_MAP and place:
        return ("%s%s" % (VERB_MAP[a], place), True)
    return ("%s的瞬间" % a, False)


def _env(feat: dict, place_used: bool) -> str:
    bits = []
    place = feat.get("place")
    if place and not place_used:
        bits.append("背景是%s" % place)
    w = feat.get("weather")
    if w and w in styles.WEATHER_ADD:
        bits.append(styles.WEATHER_ADD[w])
    props = (feat.get("props") or [])[:3]
    if props:
        bits.append("画面里有" + "、".join(props))
    return "，".join(bits)


def _light(feat: dict) -> str:
    t = feat.get("time")
    if t and t in styles.TIME_LIGHT:
        base = styles.TIME_LIGHT[t]
    else:
        w = feat.get("weather")
        if w in ("雨", "细雨", "大雨", "暴雨", "雨夜"):
            base = "阴雨天的柔散光，光源晕开，湿面反光"
        elif w in ("雪", "落雪", "大雪"):
            base = "雪地反射的柔光，冷调，高光不过曝"
        elif w in ("雾", "浓雾", "薄雾"):
            base = "雾中散射光，光柱可见，空气透视强烈"
        else:
            base = "自然柔和的环境光，明暗过渡细腻"
    return base


def _shot(feat: dict) -> tuple:
    if feat.get("dialogue_count", 0) >= 2:
        return styles.SHOT_DIALOGUE, styles.LENS["SHOT_DIALOGUE"], "dialogue"
    if feat.get("actions"):
        return styles.SHOT_ACTION, styles.LENS["SHOT_ACTION"], "action"
    if feat.get("mental") and not feat.get("scenery"):
        return styles.SHOT_MENTAL, styles.LENS["SHOT_MENTAL"], "mental"
    if feat.get("scenery"):
        return styles.SHOT_SCENERY, styles.LENS["SHOT_SCENERY"], "scenery"
    return styles.SHOT_DEFAULT, styles.LENS["SHOT_DEFAULT"], "default"


def build(text: str, style_id: str = "cinematic", bible: dict | None = None,
          ratio: str | None = None, lang: str = "cn", extra: str = "") -> dict:
    bible = bible or {}
    st = styles.style_by_id(style_id)
    feat = novel.analyze(text, bible)
    name, subject = _subject(text, feat, bible)
    action, place_used = _action(feat)
    env = _env(feat, place_used)
    light = _light(feat)
    shot, lens, shot_key = _shot(feat)
    emo = feat.get("emotion", "平静")
    face = styles.EMOTION_FACE.get(emo, styles.EMOTION_FACE["平静"])
    grade = styles.EMOTION_GRADE.get(emo, "")

    segs = [subject]
    if action:
        segs.append(action)
    segs.append(face)
    if env:
        segs.append(env)
    segs.append(light)
    if feat.get("ancient") and st["id"] in ("cinematic", "guofeng", "ink", "oil", "photo", "dark"):
        segs.append("中国古代背景，古装造型，木质建筑与石板路")
    segs.append(shot)
    segs.append(lens)
    if grade:
        segs.append(grade)
    if extra.strip():
        segs.append(extra.strip())
    segs.append(st["anchor"])
    segs.append(QUALITY)
    if lang == "mix":
        segs.append(QUALITY_EN)

    return {
        "prompt": "，".join([s for s in segs if s]),
        "negative": st["negative"],
        "ratio": ratio or st.get("ratio") or "3:4",
        "shot": shot,
        "shot_key": shot_key,
        "subject": name or subject,
        "place": feat.get("place", ""),
        "emotion": emo,
        "time": feat.get("time", ""),
        "style": st["id"],
        "style_name": st["name"],
        "features": {
            "names": [n["name"] for n in feat.get("names", [])],
            "props": feat.get("props", []),
            "clothing": feat.get("clothing", []),
            "dialogue": feat.get("quotes", [])[:3],
            "dialogue_count": feat.get("dialogue_count", 0),
        },
    }


def contact_sheet_prompt(entries: list) -> str:
    return "，".join(entries)
