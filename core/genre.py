# -*- coding: utf-8 -*-
"""题材识别：纯本地词表 + 权重，把小说片段映射到一个已存在的画风 id。

不做模型调用，也不改 promptgen：detect() 只回答「这是什么题材、该用什么画风」。
权重约定：
  1.6 = 强特征词（几乎只在本题材出现）
  1.0 = 常规特征词
  0.6 = 弱特征词（易与其它题材混用，只做加分）
书名命中的权重是正文的 3 倍；同一个词在正文里最多计 6 次，避免复读刷分。
"""
from __future__ import annotations

import re

from . import styles

KANA_RE = re.compile(r"[ぁ-んァ-ヶーｦ-ﾟ]")


# ---------------------------------------------------------------- 词表工具


def _kw(words: str, strong: str = "", weak: str = "") -> dict:
    """把空格分隔的词串编译成 {词: 权重}，供题材词表使用。"""
    strong_set = set(strong.split())
    weak_set = set(weak.split())
    table = {}
    for word in words.split():
        if word in strong_set:
            table[word] = 1.6
        elif word in weak_set:
            table[word] = 0.6
        else:
            table[word] = 1.0
    return table


def _era_kw(words: str, strong: str = "", weak: str = "") -> dict:
    """时代线索词表：强线索 2.0（单个即可定性），常规 1.0，弱线索 0.5。"""
    strong_set = set(strong.split())
    weak_set = set(weak.split())
    table = {}
    for word in words.split():
        if word in strong_set:
            table[word] = 2.0
        elif word in weak_set:
            table[word] = 0.5
        else:
            table[word] = 1.0
    return table


# ---------------------------------------------------------------- 题材表

GENRES = [
    {
        "genre": "xianxia",
        "name": "仙侠",
        "styles": ["guofeng", "ink", "cinematic"],
        "keywords": _kw(
            "御剑 灵气 金丹 元婴 宗门 渡劫 法宝 神识 飞升 修仙 炼丹 灵石 化神 "
            "天劫 剑修 灵根 仙途 洞府 符箓 仙尊",
            strong="御剑 金丹 元婴 宗门 渡劫 飞升 修仙 化神 天劫 剑修 灵根 符箓 仙尊",
            weak="灵石 洞府",
        ),
    },
    {
        "genre": "xuanhuan",
        "name": "玄幻",
        "styles": ["cinematic", "dark", "oil"],
        "keywords": _kw(
            "斗气 武魂 异火 魂环 血脉 斗帝 魔核 魔兽 大帝 天神 魂师 战魂 圣域 "
            "神界 魔域 炼器 龙族 神王 位面 天赋神通",
            strong="斗气 武魂 异火 魂环 斗帝 魂师 战魂 天赋神通",
            weak="血脉 大帝 天神 位面",
        ),
    },
    {
        "genre": "wuxia",
        "name": "武侠",
        "styles": ["guofeng", "ink", "cinematic"],
        "keywords": _kw(
            "江湖 侠客 内力 轻功 招式 门派 武林 掌门 刀法 剑法 暗器 镖局 侠义 "
            "点穴 真气 师门 恩怨 秘籍 比武 快意恩仇",
            strong="江湖 侠客 内力 轻功 点穴 真气 镖局 快意恩仇",
            weak="恩怨 秘籍 比武",
        ),
    },
    {
        "genre": "urban",
        "name": "都市",
        "styles": ["photo", "cinematic", "watercolor"],
        "keywords": _kw(
            "总裁 董事长 写字楼 加班 房贷 创业 融资 职场 面试 白领 微信 地铁 "
            "外卖 直播 短视频 上市 并购 都市 公司 合同",
            strong="总裁 董事长 写字楼 房贷 创业 融资 白领 短视频",
            weak="公司 合同 都市",
        ),
    },
    {
        "genre": "romance",
        "name": "言情",
        "styles": ["photo", "cinematic", "watercolor"],
        "keywords": _kw(
            "青梅竹马 暗恋 心动 告白 恋爱 情侣 婚礼 婚纱 玫瑰 情书 分手 前任 "
            "白月光 双向奔赴 甜宠 虐恋 宠溺 脸红 心跳 求婚",
            strong="青梅竹马 暗恋 告白 白月光 双向奔赴 甜宠 虐恋 宠溺",
            weak="心动 心跳 脸红",
        ),
    },
    {
        "genre": "mystery",
        "name": "悬疑",
        "styles": ["dark", "cinematic", "ink"],
        "keywords": _kw(
            "凶手 尸体 命案 线索 证据 侦探 推理 密室 嫌疑 作案 尸检 刑警 报案 "
            "失踪 真相 诡计 不在场证明 死因 凶器 破案",
            strong="凶手 尸体 命案 侦探 密室 不在场证明 尸检 作案",
            weak="线索 证据 真相",
        ),
    },
    {
        "genre": "horror",
        "name": "恐怖",
        "styles": ["dark", "cinematic", "ink"],
        "keywords": _kw(
            "厉鬼 阴森 灵异 怨气 邪祟 诅咒 招魂 棺材 荒宅 驱魔 血手印 惨叫 "
            "尖叫 头皮发麻 阴气 鬼打墙 纸人 冥婚 凶宅 附身 鬼影 恐怖",
            strong="厉鬼 阴森 灵异 邪祟 招魂 鬼打墙 纸人 冥婚 附身",
            weak="恐怖 尖叫 惨叫 阴气",
        ),
    },
    {
        "genre": "scifi",
        "name": "科幻",
        "styles": ["cyberpunk", "cinematic", "dark"],
        "keywords": _kw(
            "飞船 星舰 宇宙 星球 外星 机器人 人工智能 基因 克隆 纳米 曲率 虫洞 "
            "光年 太空 空间站 量子 全息 义体 赛博 跃迁",
            strong="飞船 星舰 虫洞 曲率 光年 义体 跃迁 人工智能",
            weak="基因 量子 赛博",
        ),
    },
    {
        "genre": "history",
        "name": "历史",
        "styles": ["oil", "guofeng", "cinematic"],
        "keywords": _kw(
            "朝堂 皇帝 丞相 圣旨 太监 边关 粮草 刺史 节度使 科举 史书 变法 "
            "藩王 年号 县令 衙役 六部 勤王 起兵 诸侯",
            strong="朝堂 圣旨 太监 节度使 刺史 科举 藩王 六部 勤王",
            weak="皇帝 丞相 史书 年号 诸侯",
        ),
    },
    {
        "genre": "game",
        "name": "游戏",
        "styles": ["anime", "cyberpunk", "cinematic"],
        "keywords": _kw(
            "副本 公会 玩家 技能栏 血条 掉落 装备 属性面板 存档 复活点 转职 "
            "氪金 服务器 开黑 组队 刷怪 电竞 排行榜 新手村 世界频道",
            strong="副本 公会 血条 属性面板 复活点 转职 氪金 刷怪 世界频道",
            weak="装备 组队 玩家",
        ),
    },
    {
        "genre": "school",
        "name": "校园",
        "styles": ["anime", "watercolor", "photo"],
        "keywords": _kw(
            "教室 班主任 同桌 校服 课桌 晚自习 期末考试 高考 操场 篮球场 社团 "
            "班长 学生会 宿舍 食堂 校运会 毕业典礼 教导主任 军训 课间",
            strong="班主任 同桌 校服 晚自习 期末考试 教导主任 校运会 毕业典礼",
            weak="教室 宿舍 食堂 社团",
        ),
    },
    {
        "genre": "fanfic",
        "name": "同人/轻小说",
        "styles": ["anime", "cyberpunk", "cinematic"],
        "keywords": _kw(
            "异世界 转生 勇者 魔王 后宫 傲娇 好感度 转校生 使魔 魔法学院 冒险者 "
            "龙傲天 玛丽苏 同人 二创 原作 番外 设定集 轻小说 女主角",
            strong="异世界 转生 勇者 魔王 傲娇 好感度 龙傲天 玛丽苏 同人 二创 轻小说",
            weak="原作 番外 女主角 后宫",
        ),
    },
    {
        "genre": "general",
        "name": "通用",
        "styles": ["cinematic", "guofeng", "anime"],
        "keywords": {},
    },
]

# 现代 / 古代 / 未来线索词。
ERA_WORDS = {
    "ancient": _era_kw(
        "客栈 马车 长街 青石板 衙门 朝堂 烛火 铜钱 书院 酒楼 灯笼 市集 绸缎 "
        "更鼓 县衙 江湖 布衣 油灯 玉佩 长袍 刀剑 木窗",
        strong="客栈 马车 长街 青石板 衙门 朝堂 烛火 铜钱 书院 酒楼 灯笼 市集 绸缎 更鼓 县衙",
        weak="布衣 玉佩 长袍",
    ),
    "modern": _era_kw(
        "手机 微信 电梯 地铁 汽车 电脑 咖啡 写字楼 便利店 外卖 直播 短视频 空调 "
        "高铁 公交 小区 公寓 超市 网络 论坛 网吧 键盘 屏幕 监控 出租屋 电话 医院 "
        "学校 教室 办公室 酒店 停车场 教学楼",
        strong="手机 微信 电梯 地铁 汽车 电脑 咖啡 写字楼 便利店 外卖 直播 短视频 空调 高铁 公交 小区 公寓 超市 网吧",
        weak="网络 论坛 键盘 屏幕 监控 出租屋 电话 医院 学校 教室 办公室 酒店 停车场 教学楼",
    ),
    "future": _era_kw(
        "飞船 星舰 空间站 全息 义体 人工智能 机器人 量子 虫洞 基因编辑 纳米 星际 "
        "太空 光年 反重力 虚拟仓 智械 机甲 殖民地 曲率 芯片 激光 跃迁",
        strong="飞船 星舰 空间站 全息 义体 人工智能 机器人 量子 虫洞 基因编辑 纳米 星际 太空 光年 反重力 虚拟仓 智械 机甲 殖民地 曲率 跃迁",
        weak="芯片 激光",
    ),
}

TITLE_WEIGHT = 3.0      # 书名命中按正文的 3 倍计
MAX_TEXT_HITS = 6       # 同一个词在正文里最多计 6 次
MAX_TITLE_HITS = 2      # 书名里重复出现不再叠加
MIN_SCORE = 2.0         # 低于此分不认题材，回落到 general
SMOOTH = 2.0            # confidence 平滑项
ERA_MIN = 2.0           # 时代线索低于此分不确定时代
CONF_MIN, CONF_MAX = 0.2, 0.95

_STYLE_TABLE = {g["genre"]: list(g["styles"]) for g in GENRES}
_GENERAL_STYLES = list(_STYLE_TABLE["general"])
_NAME_TABLE = {g["name"]: g["genre"] for g in GENRES}
_VALID_IDS = {s["id"] for s in styles.STYLES}

__all__ = ["detect", "styles_for", "genre_list"]


# ---------------------------------------------------------------- 内部工具


def _norm(value) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    return value.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n").strip()


def _score_genre(keywords: dict, title: str, text: str) -> tuple:
    """返回 (得分, [(词, 贡献)])。书名权重 ×3。"""
    score = 0.0
    hits = []
    for word, weight in keywords.items():
        n_text = min(text.count(word), MAX_TEXT_HITS)
        n_title = min(title.count(word), MAX_TITLE_HITS)
        if not n_text and not n_title:
            continue
        contribution = weight * (n_text + TITLE_WEIGHT * n_title)
        score += contribution
        hits.append((word, contribution))
    return score, hits


def _era_score(era: str, title: str, text: str) -> float:
    score = 0.0
    for word, weight in ERA_WORDS[era].items():
        n_text = min(text.count(word), MAX_TEXT_HITS)
        n_title = min(title.count(word), MAX_TITLE_HITS)
        if not n_text and not n_title:
            continue
        score += weight * (n_text + TITLE_WEIGHT * n_title)
    return score


def _detect_era(title: str, text: str) -> str:
    scores = {era: _era_score(era, title, text) for era in ERA_WORDS}
    best = max(scores.values())
    if best < ERA_MIN:
        return ""
    winners = [era for era, s in scores.items() if abs(s - best) < 0.001]
    if len(winners) != 1:
        return ""
    return winners[0]


def _valid_styles(ids: list) -> list:
    out = [sid for sid in ids if sid in _VALID_IDS]
    if out:
        return out
    if "cinematic" in _VALID_IDS:
        return ["cinematic"]
    return sorted(_VALID_IDS)[:1]


# ---------------------------------------------------------------- 对外接口


def _kana_ratio(s: str) -> float:
    s = re.sub(r"\s", "", s or "")
    if not s:
        return 0.0
    return len(KANA_RE.findall(s)) / float(len(s))


def detect(title: str = "", text: str = "") -> dict:
    """识别题材并给出推荐画风。

    返回 {genre, name, style, confidence, signals, era}。
    没有任何信号时返回 general，confidence=0.2，signals=[]，era=""。
    """
    title = _norm(title)
    text = _norm(text)

    # 书名太长时只取前 200 字，避免误把正文塞进 title。
    if len(title) > 200:
        title = title[:200]

    scores, hit_table = {}, {}
    for item in GENRES:
        if item["genre"] == "general":
            continue
        score, hits = _score_genre(item["keywords"], title, text)
        scores[item["genre"]] = score
        hit_table[item["genre"]] = hits

    top_genre, top_score = "general", 0.0
    for item in GENRES:
        gid = item["genre"]
        if gid == "general":
            continue
        if scores[gid] > top_score:
            top_genre, top_score = gid, scores[gid]

    era = _detect_era(title, text)

    # 日文：假名占比高说明是日轻/なろう系，中文词表命中不了，直接给轻小说 + 动画。
    kana_ratio = _kana_ratio(title + text)
    if top_score < MIN_SCORE or kana_ratio > 0.08:
        if kana_ratio > 0.08:
            return {
                "genre": "fanfic",
                "name": "轻小说（日文）",
                "style": "anime",
                "confidence": round(max(0.45, min(0.8, kana_ratio * 2.2)), 4),
                "signals": ["日文假名"],
                "era": era,
            }

    if top_score < MIN_SCORE:
        return {
            "genre": "general",
            "name": "通用",
            "style": styles_for("general")[0],
            "confidence": CONF_MIN,
            "signals": [],
            "era": era,
        }

    total = sum(scores.values())
    confidence = top_score / (total + SMOOTH) if total > 0 else CONF_MIN
    confidence = max(CONF_MIN, min(CONF_MAX, confidence))

    signals = [
        word for word, _ in sorted(
            hit_table[top_genre], key=lambda pair: (-pair[1], pair[0])
        )[:10]
    ]

    item = next(g for g in GENRES if g["genre"] == top_genre)
    return {
        "genre": top_genre,
        "name": item["name"],
        "style": styles_for(top_genre)[0],
        "confidence": round(confidence, 4),
        "signals": signals,
        "era": era,
    }


def styles_for(genre: str) -> list[str]:
    """返回该题材推荐的画风 id，按推荐度排序；未知题材回落到 general。

    同时接受 id（xianxia）和中文名（仙侠），大小写与首尾空格都不敏感。
    """
    raw = _norm(genre)
    gid = raw.lower()
    if gid not in _STYLE_TABLE and raw in _NAME_TABLE:
        gid = _NAME_TABLE[raw]
    return _valid_styles(_STYLE_TABLE.get(gid, _GENERAL_STYLES))


def genre_list() -> list[dict]:
    """列出全部题材及其首选画风。"""
    return [
        {"genre": g["genre"], "name": g["name"], "style": styles_for(g["genre"])[0]}
        for g in GENRES
    ]
