# -*- coding: utf-8 -*-
"""小说文本处理：清洗、分镜切分、要素抽取。"""
from __future__ import annotations

import re
from collections import Counter

# ---------------------------------------------------------------- 文本清洗

def normalize(text: str) -> str:
    if not text:
        return ""
    text = text.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u3000", " ").replace("\t", " ")
    text = re.sub(r"[ ]{2,}", " ", text)
    return text.strip()


def paragraphs(text: str) -> list:
    text = normalize(text)
    if not text:
        return []
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    if len(blocks) <= 1 or max((len(b) for b in blocks), default=0) > 900:
        blocks = [b.strip() for b in text.split("\n") if b.strip()]
    return blocks


# ---------------------------------------------------------------- 分镜切分

GRANULARITY = {"fine": 110, "medium": 220, "coarse": 430}

SHIFT_RE = re.compile(
    r"^(?:第[一二三四五六七八九十百]+[天日章回夜]|翌日|次日|三日后|数日后|半月后|"
    r"半个时辰后|一炷香后|与此同时|另一边|另一头|不知过了多久|片刻后|良久|"
    r"天亮|天色|入夜|夜[深半色]|窗外|院子[里中]|远处|忽然|突然)"
)


def _merge_to(chunks: list, limit: int) -> list:
    """段数超标时，反复合并「总字数最小的相邻两段」。"""
    chunks = [list(c) for c in chunks]
    while len(chunks) > limit > 0:
        best, best_sum = 0, None
        for i in range(len(chunks) - 1):
            s = sum(len(x) for x in chunks[i]) + sum(len(x) for x in chunks[i + 1])
            if best_sum is None or s < best_sum:
                best, best_sum = i, s
        chunks[best] = chunks[best] + chunks[best + 1]
        del chunks[best + 1]
    return chunks


def split_scenes(text: str, granularity: str = "medium", max_scenes: int = 8) -> list:
    """把小说文本切成若干个「一镜」单元。max_scenes 既是上限也是目标。"""
    paras = paragraphs(text)
    if not paras:
        return []
    total = sum(len(p) for p in paras)
    base = float(GRANULARITY.get(granularity, 220))
    if max_scenes and max_scenes > 0:
        per = total / float(max_scenes)
        target = per * 1.02 if per >= base else max(80.0, per)
    else:
        target = base
    target = max(60.0, target)

    chunks, buf, cur = [], [], 0
    for p in paras:
        buf.append(p)
        cur += len(p)
        if cur >= target or (cur >= target * 0.6 and SHIFT_RE.match(p)):
            chunks.append(buf)
            buf, cur = [], 0
    if buf:
        chunks.append(buf)
    chunks = _merge_to(chunks, int(max_scenes or 0))

    scenes, idx = [], 0
    for ch in chunks:
        body = "\n".join(ch).strip()
        if not body:
            continue
        if len(body) < 12 and scenes:
            scenes[-1]["text"] += "\n" + body
            scenes[-1]["chars"] = len(scenes[-1]["text"])
            continue
        idx += 1
        scenes.append({
            "index": idx,
            "id": "sc%d" % idx,
            "title": make_title(body),
            "text": body,
            "chars": len(body),
        })
    return scenes


def make_title(body: str) -> str:
    plain = RE_QUOTE.sub("", body)
    for part in re.split(r"[。！？\n]", plain):
        for clause in re.split(r"[，、；：]", part):
            c = re.sub(r"[“”\"「」『』]", "", clause).strip()
            c = re.sub(r"(的时候|时候|那时)$", "", c)
            if len(c) >= 5:
                return c[:14]
    first = re.sub(r"[“”\"「」『』，。！？、；：\s]", "", plain)[:14]
    if not first:
        first = re.sub(r"[“”\"「」『』，。！？、；：\s]", "", body)[:14]
    return first or "分镜"


# ---------------------------------------------------------------- 词表

STOP_NAMES = set("""
他们 她们 我们 你们 自己 心中 心里 声音 时候 现在 然后 于是 只是 但是 因为 所以 如果 好像 似乎
知道 看见 忽然 突然 终于 依然 依旧 半晌 目光 眼神 身子 脸上 手中 背后 前面 后面 起来 出来 过来
下来 进去 出去 一下 一声 一句 一切 一些 一样 一边 那人 这人 众人 两人 三人 所有人 对方 彼此
什么 怎么 这么 那么 已经 还是 就是 不是 没有 一个 两个 这个 那个 这些 那些 他的 她的 我的
抬头 低头 回头 转头 开口 说话 听到 看到 觉得 感觉 发现 仿佛 顿时 瞬间 立刻 马上
父亲 母亲 爷爷 奶奶 哥哥 姐姐 弟弟 妹妹 师父 师兄 师姐 老板 客人 老人
""".split())

ROLE_WORDS = ["少年", "少女", "女子", "男子", "老者", "青年", "姑娘", "公子", "孩童", "妇人",
              "将军", "公主", "殿下", "陛下", "皇后", "贵妃", "侍卫", "侍女", "书生", "修士", "仙子",
              "刀客", "剑客", "和尚", "道士", "掌柜", "车夫", "丫鬟", "小厮", "旅人", "陌生人"]

PLACE_RE = re.compile(
    r"(宫殿|大殿|偏殿|寝殿|书房|庭院|院子|院中|客栈|酒楼|茶馆|长街|小巷|街口|街心|街尾|"
    r"山巅|山顶|悬崖|崖边|森林|竹林|林中|湖畔|湖边|河边|渡口|城门|城墙|屋顶|地牢|地宫|"
    r"雪山|荒漠|沙漠|海面|船头|马车|窗前|廊下|殿前|花园|码头|集市|校场|营帐|山洞|墓碑|"
    r"祭坛|长廊|石阶|桥头|城楼|佛堂|祠堂|卧房|厨房|阳台|天台|教室|办公室|便利店|地铁|车站|"
    r"客厅|楼道|废墟|荒原|雪原|峡谷|密室|地窖|巷口|门口|雨里|雪地)"
)
BAD_PREFIX = set("在站于的了着走来去到把将被和与向从对让使都也又就还只才已坐靠倚穿进出来过")

TIME_WORDS = ["后半夜", "半夜", "黎明", "破晓", "清晨", "早晨", "正午", "晌午", "午后",
              "黄昏", "日落", "傍晚", "入夜", "夜晚", "深夜", "子夜", "月夜", "雪夜", "雨夜", "夜色"]

WEATHER_WORDS = ["细雨", "大雨", "暴雨", "雨", "落雪", "大雪", "雪", "浓雾", "薄雾", "雾",
                 "风沙", "狂风", "雷", "闪电", "烟雨"]

PROP_WORDS = ["长剑", "剑柄", "剑", "刀", "纸伞", "伞", "灯笼", "灯", "酒壶", "酒杯", "木匣",
              "玉佩", "长枪", "弓", "古琴", "琴", "面具", "披风", "折扇", "令牌", "烛火", "烛",
              "信", "簪", "手机", "相机", "咖啡", "钥匙", "照片", "书卷"]

CLOTH_WORDS = ["白衣", "青衫", "红裙", "玄衣", "黑袍", "玄色长袍", "长袍", "铠甲", "斗篷", "校服",
               "旗袍", "西装", "和服", "汉服", "素衣", "锦袍", "纱衣", "蓑衣", "礼服", "衬衫",
               "长裙", "窄袖"]

ACTION_WORDS = ["拔剑", "挥剑", "出鞘", "回眸", "转身", "奔跑", "跪下", "拥抱", "抬手", "推门",
                "落座", "举杯", "策马", "纵身", "抚琴", "执笔", "提灯", "撑伞", "落泪", "伸手",
                "后退", "抬头", "低头", "凝视", "行走", "穿过", "跃起", "递出", "握紧"]

POSITIONAL = {"站在", "立于", "坐在", "靠在", "倚在"}

EMOTION_MAP = [
    ("愤怒", ["怒", "咬牙", "咆哮", "嘶吼", "攥紧", "杀意", "冷厉", "呵斥"]),
    ("悲伤", ["泪", "哭", "悲", "哽咽", "哀", "痛", "颤抖", "凄"]),
    ("恐惧", ["怕", "惊恐", "骇然", "后退", "冷汗", "发白"]),
    ("温柔", ["温柔", "轻声", "柔声", "抚", "微笑", "笑容", "笑意"]),
    ("决绝", ["决然", "沉声", "握紧", "横剑", "斩", "一步"]),
    ("孤寂", ["孤", "独", "寂静", "空旷", "荒", "沉默"]),
    ("惊讶", ["惊", "愣", "呆住", "睁大", "瞪"]),
    ("克制", ["没有回答", "收紧", "忍住", "压", "抿", "不动声色", "绷"]),
]

ANCIENT_WORDS = ["剑", "刀", "长袍", "袍", "灯笼", "青石板", "客栈", "玉佩", "殿下", "陛下",
                 "修士", "马车", "公子", "姑娘", "衙门", "江湖", "侠", "仙", "门派", "符", "丹",
                 "长街", "酒肆", "书生", "将军", "宫", "殿", "婢", "奴", "客栈", "巷"]

RE_QUOTE = re.compile(r"[“「『\"]([^”」』\"]{2,160})[”」』\"]")
RE_SPEAKER = re.compile(
    r"([一-龥]{2,3}?)(?:说|道|问|答|喊|叫|笑道|笑|叹|喝道|低声道|沉声道|开口|接话|回应|点头|摇头|"
    r"看着|望向|转头|转身|站起|坐下|伸手|皱眉|冷笑|低语|呢喃)"
)


def _negated(text: str, word: str) -> bool:
    """否定判定。

    强否定（没有 / 不曾 / 未）允许中间夹一个动词：「没有撑伞」；
    弱否定（不 / 别）只认紧贴的那一个：「不撑伞」，
    所以「她不慌不忙地拔剑」不会被误判。
    """
    for m in re.finditer(re.escape(word), text):
        pre = text[max(0, m.start() - 8): m.start()]
        if re.search(r"(不得不|忍不住|不由得|不禁)$", pre):
            continue
        if re.search(r"(没有|未曾|不曾|并未|未|没)[^，。！？；：]{0,3}$", pre):
            return True
        if re.search(r"[不别勿莫]$", pre):
            return True
    return False


def _pick(words, text, limit=3):
    hits = []
    for w in words:
        n = text.count(w)
        if n:
            hits.append((n, len(w), w))
    hits.sort(reverse=True)
    out = []
    for _, _, w in hits:
        if any(w in o for o in out):
            continue
        out.append(w)
        if len(out) >= limit:
            break
    return out


def detect_place(text: str) -> str:
    found = []
    for m in PLACE_RE.finditer(text):
        j, pre = m.start() - 1, ""
        while j >= 0 and len(pre) < 2 and ("一" <= text[j] <= "龥") and text[j] not in BAD_PREFIX:
            pre = text[j] + pre
            j -= 1
        found.append(pre + m.group(1))
    if not found:
        return ""
    cnt = Counter(found)
    best = sorted(cnt.items(), key=lambda kv: (kv[1], len(kv[0])), reverse=True)[0][0]
    return best


def detect_names(text: str, bible: dict | None = None) -> list:
    cand = Counter()
    for m in RE_SPEAKER.finditer(text):
        name = m.group(1)
        if name in STOP_NAMES or len(name) < 2 or name[0] in "的了着过和与在是有不没这那他她我你它":
            continue
        cand[name] += 1
    for m in re.finditer(r"([一-龥]{2,3}?)(?:的剑|的刀|的脸|的眼|的手|的心)", text):
        name = m.group(1)
        if name not in STOP_NAMES and len(name) >= 2:
            cand[name] += 1
    for k in (bible or {}):
        if k and len(k) >= 2 and k in text:
            cand[k] += max(2, text.count(k))
    out = []
    for name, n in cand.most_common(6):
        if n >= 2 or len(name) == 3:
            out.append({"name": name, "count": n})
    return out


def analyze(text: str, bible: dict | None = None) -> dict:
    bible = bible or {}
    place = detect_place(text)
    timew = next((w for w in TIME_WORDS if w in text), "")
    weather = next((w for w in WEATHER_WORDS if w in text), "")

    props = []
    for p in _pick(PROP_WORDS, text, 6):
        if any(p in q for q in props):
            continue
        if _negated(text, p):
            continue
        props.append(p)
    props = props[:3]

    cloth = []
    for c in _pick(CLOTH_WORDS, text, 3):
        if any(c in q for q in cloth):
            continue
        idx = text.find(c)
        tail = text[idx + len(c): idx + len(c) + 3]
        if ("男" in tail or "老" in tail) and ("她" in text or "女" in text):
            continue
        cloth.append(c)
        break

    actions = []
    for a in _pick(ACTION_WORDS, text, 4):
        if _negated(text, a):
            continue
        actions.append(a)
    actions = actions[:2]

    emotion, emo_hits = "平静", 0
    for name, words in EMOTION_MAP:
        n = sum(text.count(w) for w in words)
        if n > emo_hits:
            emotion, emo_hits = name, n

    quotes = [q.strip() for q in RE_QUOTE.findall(text) if q.strip()]
    names = detect_names(text, bible)
    for n in names:
        look = bible.get(n["name"]) if isinstance(bible.get(n["name"]), str) else ""
        n["look"] = look or ""
    if not names:
        he, she = text.count("他"), text.count("她")
        if she or he:
            names = [{"name": "她" if she >= he else "他", "count": max(he, she), "look": "", "generic": True}]

    return {
        "place": place,
        "time": timew,
        "weather": weather,
        "props": props,
        "clothing": cloth,
        "actions": actions,
        "emotion": emotion,
        "quotes": quotes,
        "dialogue_count": len(quotes),
        "names": names,
        "role_words": _pick(ROLE_WORDS, text, 2),
        "ancient": sum(1 for w in ANCIENT_WORDS if w in text) >= 2,
        "mental": bool(re.search(r"(心|想|觉得|似乎|仿佛|记忆|回忆)", text)),
        "scenery": bool(re.search(r"(远处|四周|身后|眼前|天际|风光|景色|山|海|天空|街)", text)),
        "chars": len(text),
    }
