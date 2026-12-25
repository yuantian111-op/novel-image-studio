# -*- coding: utf-8 -*-
"""小说抓取：取页面 → 抽正文 → 找目录 → 批量下载。

设计原则：不绑定单一站点。
1. 通用容器识别（id/class 里含 content / read / article / text 的元素，取正文最长的那个）；
2. 站点钩子（如 xbiquge 系的 base64 段落）；
3. 密度兜底（没有命中容器时，按 <p> 段落密度取正文）。
"""
from __future__ import annotations

import base64
import html as htmllib
import re
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

VOID = {"br", "img", "hr", "meta", "link", "input", "source", "area", "base",
        "col", "embed", "param", "track", "wbr"}

# 脚本 / 样式里的文本不是正文，绝不能混进候选缓冲区。
SKIP_TAGS = {"script", "style", "noscript", "iframe", "svg", "template"}

BLOCK_TAGS = {"p", "div", "br", "hr", "h1", "h2", "h3", "h4", "li", "tr", "td",
              "dd", "dt", "section", "article", "blockquote", "pre", "table"}

STRONG_PAT = re.compile(
    r"(word_read|chaptercontent|chapter_content|booktext|book_text|read-content|readcontent|"
    r"entry-content|article-content|showtxt|yd_text|txt_content|htmlContent|content|"
    r"chapter-content|chapter-body|chapterText|episodeBody|episode-body|widget-episodeBody|"
    r"post-content|storytext|prose|novel-body)", re.I)

CONTENT_PAT = re.compile(
    r"(content|chapter|read|article|booktext|book_text|txt|novel|entry|post|main-text|"
    r"showtxt|yd_text|htmlContent|booktxt|episode|story|prose|body-text)", re.I)

CHAP_PAT = re.compile(
    r"(第\s*[0-9一二三四五六七八九十百千零两]+\s*[章节節话話回卷集])"
    r"|(序章|楔子|尾声|尾聲|后记|後記|番外|プロローグ|エピローグ)"
    r"|(^\s*(?:chapter|episode|part|ch\.|ep\.)\s*(?:\d+|[ivxlcdm]+)\b)"
    r"|(^\s*(?:prologue|epilogue|interlude|afterword)\b)",
    re.I)

CJK_RE = re.compile(r"[\u4e00-\u9fff]")

# 链接文字在候选缓冲区里用成对的 NUL 圈起来，clean_text 只摘掉标记内的文字，
# 不再把「整行含链接」的正文一起丢掉。
LINK_MARK = "\x00"
LINK_RUN = re.compile(r"\x00[^\x00]*(?:\x00|$)")
SENT_PUNCT = re.compile(r"[。！？!?…]")
URL_PAT = re.compile(r"(https?://|www\.|[\w-]+\.(?:com|net|org|cc|info|cn|la|me)\b)", re.I)

# 硬站点标记：几乎只出现在盗版站导航/广告里，正文里极少出现。
SITE_HARD = re.compile(
    r"(笔趣阁|请记住本站|最新网址|txt下载|app下载|无弹窗|一秒记住|手机阅读|"
    r"更新最快|章节内容慢|本站网址|首发域名|请勿开启浏览器阅读模式|浏览器阅读模式|"
    r"无法阅读下一章)", re.I)

AD_HARD = re.compile(
    r"(笔趣阁|请记住|本站|最新章节|txt下载|手机阅读|加入书签|投推荐票|章节错误|求收藏|"
    r"一秒记住|百度搜索|天才一秒|无弹窗|全文阅读|免费阅读|本站网址|返回目录|"
    r"上一章|下一章|上一页|下一页|章节内容慢|更新最快|首发|域名|app下载|公众号|"
    r"加入书架|我的书架|全部小说|阅读记录|手机用户请)")

AD_SOFT = re.compile(
    r"(目录|书签|举报|广告|记住网址|分类|排行|搜索|投票|推荐|收藏|首页|首 页|登录|"
    r"书架|猜你喜欢|相关推荐|推荐阅读|热门推荐|上一章|下一章)")

PREFACE_PAT = re.compile(r"^(序章|序言|引言|楔子|引子|前言|序幕)")

DECLARED_ENC = re.compile(rb"(?:charset|encoding)\s*=\s*[\"']?([\w-]{3,12})", re.I)


class FetchError(Exception):
    pass


CONFIG = {
    "proxy_mode": "system",   # system 跟随系统代理（开 VPN 用这个）/ direct 直连 / custom 自定义
    "proxy": "",              # proxy_mode=custom 时生效，例：http://127.0.0.1:7890
    "timeout": 25.0,
    "retries": 2,             # 网络类错误重试次数
    "accept_language": "",
}


def configure(**kw) -> dict:
    """由 server 在每次任务开始前注入（代理 / 超时 / 重试）。"""
    for k, v in (kw or {}).items():
        if k in CONFIG and v is not None:
            CONFIG[k] = v
    return dict(CONFIG)


def count_chars(s: str) -> int:
    """语言无关的字数：去掉空白后的字符数（中文≈字数，英文≈字母数）。"""
    return len(re.sub(r"\s", "", s or ""))


def text_weight(s: str) -> int:
    """正文权重：非空白字符数，中日文按 2 倍计，避免英文站被判成空。"""
    s = s or ""
    return count_chars(s) + len(CJK_RE.findall(s))


# ------------------------------------------------------------------ 网络

def _build_opener():
    mode = (CONFIG.get("proxy_mode") or "system").lower()
    proxy = (CONFIG.get("proxy") or "").strip()
    if mode == "direct":
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))
    if mode == "custom" and proxy:
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    return urllib.request.build_opener()


def _headers(referer: str = "") -> dict:
    h = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": CONFIG.get("accept_language") or "zh-CN,zh;q=0.9,en;q=0.8,ja;q=0.7",
        "Accept-Encoding": "identity",
        "Connection": "close",
        "Upgrade-Insecure-Requests": "1",
    }
    if referer:
        h["Referer"] = referer
    return h


def fetch(url: str, timeout: float = 0, referer: str = "") -> tuple:
    """返回 (html, final_url)。带代理与重试；403/404 不重试。"""
    url = (url or "").strip()
    if not re.match(r"^https?://", url):
        raise FetchError("地址要带 http:// 或 https://")
    timeout = float(timeout or CONFIG.get("timeout") or 25)
    attempts = max(0, int(CONFIG.get("retries") or 0)) + 1
    last_err = None
    for i in range(attempts):
        req = urllib.request.Request(url, headers=_headers(referer))
        try:
            with _build_opener().open(req, timeout=timeout) as resp:
                return decode_html(resp.read()), resp.geturl()
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404, 410):
                raise FetchError("HTTP %s：%s（%s）" % (e.code, e.reason, _hint_for(e.code)))
            last_err = e
        except Exception as e:
            last_err = e
        if i < attempts - 1:
            time.sleep(min(6.0, 0.8 * (2 ** i)))
    if isinstance(last_err, urllib.error.HTTPError):
        raise FetchError("HTTP %s：%s（重试 %d 次后仍失败）" % (last_err.code, last_err.reason, attempts))
    raise FetchError("连接失败：%s" % (last_err,))


def _hint_for(code: int) -> str:
    if code == 403:
        return "站点有反爬/Cloudflare，配好代理或换镜像站"
    if code == 404:
        return "地址不存在"
    return "站点拒绝本次请求"


def decode_html(raw: bytes) -> str:
    if not raw:
        return ""
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", "replace")
    for bom, enc in ((b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
        if raw.startswith(bom):
            try:
                return raw.decode(enc, "replace").lstrip("\ufeff")
            except Exception:
                break

    m = DECLARED_ENC.search(raw[:4000])
    declared = m.group(1).decode("ascii", "ignore").lower() if m else ""
    order = [declared] if declared else []
    order += ["utf-8", "gb18030", "big5"]

    seen = set()
    texts = []
    for enc in order:
        enc = (enc or "").strip().lower()
        if not enc or enc in seen:
            continue
        seen.add(enc)
        try:
            txt = raw.decode(enc, "replace")
        except Exception:
            continue
        bad = txt.count("\ufffd")
        cjk = len(CJK_RE.findall(txt))
        texts.append((enc, txt, bad, cjk))

    # 1) UTF-8 能干净解出来且像中文就直接用：站点把 charset 写错成 gbk 时不再整页乱码。
    for enc, txt, bad, cjk in texts:
        if enc.replace("_", "-") in ("utf-8", "utf8") and bad == 0 and cjk > 20:
            return txt
    # 2) 其次尊重声明顺序，取第一个干净且中文够多的。
    for enc, txt, bad, cjk in texts:
        if bad == 0 and cjk > 20:
            return txt
    # 3) 都脏就取分数最高的。
    if texts:
        return max(texts, key=lambda x: x[3] - x[2] * 30)[1]
    return raw.decode("utf-8", "replace")


# ------------------------------------------------------------------ 站点钩子

SCRIPT_TAG = re.compile(r"<script\b[^>]*>.*?</script>", re.I | re.S)
WRI = re.compile(r"qsbs\.bb\(\s*['\"]([A-Za-z0-9+/=_-]+)['\"]\s*\)")


def _b64_html(b: str) -> str:
    try:
        b = b.replace("-", "+").replace("_", "/")
        pad = b + "=" * (-len(b) % 4)
        return htmllib.unescape(base64.b64decode(pad).decode("utf-8", "replace"))
    except Exception:
        return ""


def _decode_script(m) -> str:
    body = m.group(0)
    if "qsbs.bb(" not in body:
        return body
    # 整段 <script> 一起替换：否则 HTMLParser 会把 script 内容当原始文本吞掉。
    return "".join(_b64_html(x) for x in WRI.findall(body))


def decode_site_hooks(html_text: str) -> str:
    """xbiquge 系把正文按段落 base64 后 document.writeln 出来，这里还原成 HTML。"""
    if not html_text or "qsbs.bb(" not in html_text:
        return html_text or ""
    return SCRIPT_TAG.sub(_decode_script, html_text)


# ------------------------------------------------------------------ 解析

class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.title = ""
        self._in_title = False
        self._cands = []
        self._done = []
        self.paras = []
        self._p_text = None
        self._p_depth = 0
        self.links = []
        self._link = None
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in SKIP_TAGS:
            self._skip += 1
        if tag == "title":
            self._in_title = True
        if tag == "a":
            self._link = {"href": (a.get("href") or "").strip(), "text": ""}
            for c in self._cands:
                c["buf"].append(LINK_MARK)
        if tag == "p" and self._p_text is None:
            self._p_text = []
            self._p_depth = self.depth

        if tag not in VOID:
            self.depth += 1

        if tag in BLOCK_TAGS:
            for c in self._cands:
                c["buf"].append("\n")
            if self._p_text is not None:
                self._p_text.append("\n")

        cls = ((a.get("id") or "") + " " + (a.get("class") or "")).strip()
        if cls and len(cls) < 200 and CONTENT_PAT.search(cls):
            buf = [LINK_MARK] if self._link is not None else []
            self._cands.append({"depth": self.depth, "buf": buf, "link": 0, "cls": cls, "tag": tag})

    def handle_startendtag(self, tag, attrs):
        if tag in ("br", "hr"):
            for c in self._cands:
                c["buf"].append("\n")
            if self._p_text is not None:
                self._p_text.append("\n")

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self._skip > 0:
            self._skip -= 1
        if tag == "title":
            self._in_title = False
        if tag == "a" and self._link:
            for c in self._cands:
                c["buf"].append(LINK_MARK)
            self.links.append(self._link)
            self._link = None
        if tag in BLOCK_TAGS:
            for c in self._cands:
                c["buf"].append("\n")
            if self._p_text is not None:
                self._p_text.append("\n")
        if tag == "p" and self._p_text is not None and self.depth <= self._p_depth + 1:
            t = "".join(self._p_text).strip()
            if t:
                self.paras.append(t)
            self._p_text = None
        if tag not in VOID:
            self.depth -= 1
        while self._cands and self._cands[-1]["depth"] > self.depth:
            self._done.append(self._cands.pop())

    def handle_data(self, data):
        if self._skip:
            return
        if self._in_title:
            self.title += data
        if self._link is not None:
            self._link["text"] += data
        for c in self._cands:
            c["buf"].append(data)
            if self._link is not None:
                c["link"] += len(data)
        if self._p_text is not None:
            self._p_text.append(data)

    def candidates(self):
        out = []
        for c in list(self._cands) + list(self._done):
            out.append({"text": "".join(c["buf"]), "link": c.get("link", 0), "cls": c.get("cls", "")})
        return out


def _strip_links(line: str) -> str:
    if LINK_MARK not in line:
        return line
    line = LINK_RUN.sub("", line)
    line = line.replace(LINK_MARK, "")
    return re.sub(r"\s{2,}", " ", line).strip()


def _looks_like_nav(line: str) -> bool:
    """导航/推荐行判定：只看行本身，不绑定域名。"""
    s = (line or "").strip()
    if not s:
        return False
    if URL_PAT.search(s):
        return True
    if not CJK_RE.search(s) and len(s) <= 40:
        return True
    if len(s) > 80:
        return False
    if SENT_PUNCT.search(s):
        return len(s) <= 40 and bool(SITE_HARD.search(s))
    return bool(AD_HARD.search(s) or AD_SOFT.search(s))


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def clean_text(text: str, keep_blank: bool = True) -> str:
    text = htmllib.unescape(text or "")
    text = text.replace("\u3000", " ").replace("\xa0", " ").replace("\u200b", "").replace("\ufeff", "")
    text = re.sub(r"[ \t]+", " ", text)
    lines = [ln.strip() for ln in text.split("\n")]
    out, prev = [], None
    for ln in lines:
        ln = _strip_links(ln)
        if not ln:
            if keep_blank and out and out[-1] != "":
                out.append("")
            continue
        if _looks_like_nav(ln):
            continue
        if len(ln) <= 4 and not CJK_RE.search(ln) and not re.search(r"[A-Za-z]{3,}", ln):
            continue
        if ln == prev:
            continue
        out.append(ln)
        prev = ln
    while out and out[0] == "":
        out.pop(0)
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out)


def strip_tags(fragment: str) -> str:
    fragment = re.sub(r"<br\s*/?>", "\n", fragment, flags=re.I)
    fragment = re.sub(r"</p>", "\n", fragment, flags=re.I)
    fragment = re.sub(r"<[^>]+>", "", fragment)
    return htmllib.unescape(fragment)


def parse_page(html_text: str, url: str, requested_url: str = "") -> dict:
    if isinstance(html_text, (bytes, bytearray)):
        html_text = decode_html(bytes(html_text))
    html_text = decode_site_hooks(html_text or "")
    p = PageParser()
    try:
        p.feed(html_text)
        p.close()
    except Exception:
        pass

    title = re.sub(r"\s+", " ", (p.title or "")).strip()
    book_name = _meta(html_text, "og:novel:book_name") or _title_guess(title)
    author = _meta(html_text, "og:novel:author") or _author_guess(html_text)

    items = []
    for cand in p.candidates():
        t = clean_text(cand["text"])
        total = max(1, len(cand["text"]))
        weight = text_weight(t)
        ratio = min(1.0, cand["link"] / float(total))
        items.append({"text": t, "weight": weight, "cls": cand["cls"],
                      "score": weight * (1.0 - 0.9 * ratio)})

    best = ""
    strong = [it for it in items if STRONG_PAT.search(it["cls"]) and it["weight"] >= 80]
    if strong:
        top = max(it["weight"] for it in strong)
        cheap = [it for it in strong if it["weight"] >= top * 0.8]
        best = min(cheap, key=lambda it: it["weight"])["text"]
    elif items:
        best = max(items, key=lambda it: it["score"])["text"]
    if text_weight(best) < 120:
        fallback = clean_text("\n".join(p.paras))
        if text_weight(fallback) > text_weight(best):
            best = fallback

    chapters = extract_chapters(p.links, url)
    heading = _find_heading(html_text) or _title_guess(title)
    best = _trim_leading(best, heading)
    best = _drop_title_lines(best, heading)
    best = re.sub(r"\n{3,}", "\n\n", best).strip()

    _next = _nav(p.links, url, ("下一章", "下章"))
    _page = _nav(p.links, url, ("下一页",))
    if not _page and _next:
        stem = re.sub(r"\.html?$", "", url)
        if re.fullmatch(re.escape(stem) + r"_\d+\.html?", _next):
            _page, _next = _next, ""

    redirected = bool(requested_url) and _url_path(requested_url) != _url_path(url)
    info = {
        "url": url,
        "page_title": title,
        "book_name": book_name,
        "author": author,
        "heading": heading,
        "content": best,
        "chars": count_chars(best),
        "chapters": chapters,
        "next_url": _next,
        "page_url": _page,
        "prev_url": _nav(p.links, url, ("上一章", "上一页", "上章")),
        "index_url": _nav(p.links, url, ("章节目录", "目录", "返回目录", "回目录",
                                          "Table of Contents", "Index", "目次")),
        # 302/跳转检测：请求路径与最终路径不同即视为跳转；最终页是目录页时单独标出。
        "redirected": redirected,
        "redirected_to_index": redirected and len(chapters) >= 3,
    }
    return _apply_adapter(html_text, url, info)


def _apply_adapter(html_text: str, url: str, info: dict) -> dict:
    """站点适配器可以覆盖通用解析的结果；适配器坏了就退回通用结果。"""
    try:
        from . import adapters as _adapters
    except Exception:
        return info
    try:
        ad = _adapters.for_url(url)
    except Exception:
        return info
    if not ad:
        return info
    try:
        over = ad.parse(html_text, url, info) or {}
    except Exception as e:
        info["adapter_error"] = str(e)[:200]
        return info
    changed = False
    for k in ("book_name", "author", "heading", "content", "next_url", "page_url", "index_url"):
        v = over.get(k)
        if v:
            info[k] = v
            changed = True
    if over.get("chapters"):
        info["chapters"] = over["chapters"]
        changed = True
    if changed:
        info["chars"] = count_chars(info.get("content") or "")
        info["adapter"] = getattr(ad, "NAME", "")
    return info


def _url_path(u: str) -> str:
    try:
        p = unquote(urlsplit(u or "").path or "/")
    except Exception:
        return u or ""
    p = re.sub(r"/{2,}", "/", p)
    if len(p) > 1:
        p = p.rstrip("/")
    return p or "/"


def _trim_leading(text: str, heading: str = "") -> str:
    """去掉正文开头的标题/导航残留；不再按「短行」一刀切，避免误删正文短句。"""
    lines = text.split("\n")
    head = _norm(heading)
    while lines:
        ln = lines[0].strip()
        plain = _norm(ln)
        if not ln:
            lines.pop(0)
            continue
        if head and (plain == head or (plain.startswith(head) and len(plain) <= len(head) + 8)):
            lines.pop(0)
            continue
        if len(ln) <= 40 and CHAP_PAT.match(ln):
            lines.pop(0)
            continue
        if _looks_like_nav(ln):
            lines.pop(0)
            continue
        if not CJK_RE.search(ln) and len(ln) <= 20:
            lines.pop(0)
            continue
        break
    return "\n".join(lines)


def _drop_title_lines(text: str, heading: str = "") -> str:
    """章节标题在正文里重复出现时整行删掉（含中间夹广告后重复、目录用「节」正文用「章」）。"""
    head = _norm(heading)
    if not head or not text:
        return text
    head_num = chapter_number(heading)
    lines = text.split("\n")
    kept = []
    for ln in lines:
        if _norm(ln) == head:
            continue
        n = chapter_number(ln)
        if head_num > 0 and n == head_num and len(ln) <= 30 and not SENT_PUNCT.search(ln):
            continue
        kept.append(ln)
    if len(kept) == len(lines):
        return text
    if len(CJK_RE.findall("\n".join(kept))) >= 40:
        return "\n".join(kept)
    return text


def _meta(html_text: str, prop: str) -> str:
    m = re.search(r"<meta[^>]+(?:property|name)=[\"']%s[\"'][^>]+content=[\"']([^\"']*)" % re.escape(prop),
                  html_text, re.I)
    if not m:
        m = re.search(r"<meta[^>]+content=[\"']([^\"']*)[\"'][^>]+(?:property|name)=[\"']%s[\"']" % re.escape(prop),
                      html_text, re.I)
    return (m.group(1) or "").strip() if m else ""


def _title_guess(t: str) -> str:
    t = re.sub(r"最新章节.*$|全文阅读.*$|免费阅读.*$|_.*$|\s*[-|].*$", "", t or "").strip()
    return t[:40]


def _author_guess(html_text: str) -> str:
    m = re.search(r"作\s*者[：:]\s*([^\s<，,]{2,16})", html_text)
    return m.group(1).strip() if m else ""


def _find_heading(html_text: str) -> str:
    """在 h1/h2/h3 里挑章节标题：跳过站名 logo、面包屑和推荐栏。"""
    cands = []
    for m in re.finditer(r"<h[123][^>]*>(.*?)</h[123]>", html_text, re.I | re.S):
        raw = re.sub(r"<[^>]+>", "", m.group(1))
        t = re.sub(r"\s+", " ", htmllib.unescape(raw)).strip()
        t = re.sub(r"[（(]\s*第\s*\d+\s*页\s*[)）]", "", t).strip()
        if not t or len(t) > 60:
            continue
        if ">" in t or "»" in t or "笔趣阁" in t or "首页" in t or "目录" in t:
            continue
        if "最新章节" in t or AD_SOFT.search(t) or AD_HARD.search(t):
            continue
        cjk = len(CJK_RE.findall(t))
        if cjk < 2:
            continue
        marked = bool(CHAP_PAT.search(t))
        cands.append((0 if marked else 1, cjk, len(t), t))
    if not cands:
        return ""
    marked = [c for c in cands if c[0] == 0]
    pool = marked or cands
    pool.sort(key=lambda c: (c[1], c[2]))
    return pool[0][3][:40]


CN_NUM = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6,
          "七": 7, "八": 8, "九": 9, "十": 10, "百": 100, "千": 1000,
          "万": 10000, "亿": 100000000}


def cn2num(s: str) -> int:
    total, section, num = 0, 0, 0
    for ch in s or "":
        if ch in ("十", "百", "千"):
            section += (num or 1) * CN_NUM[ch]
            num = 0
        elif ch in ("万", "亿"):
            section = (section + num) * CN_NUM[ch]
            total += section
            section, num = 0, 0
        else:
            num = CN_NUM.get(ch, 0)
    return total + section + num


def chapter_number(title: str) -> int:
    t = title or ""
    m = re.search(r"第\s*([0-9]+)\s*[章节節话話回卷集]", t)
    if m:
        return int(m.group(1))
    m = re.search(r"第\s*([一二三四五六七八九十百千零两万亿]+)\s*[章节節话話回卷集]", t)
    if m:
        return cn2num(m.group(1))
    m = re.search(r"(?:chapter|episode|part|ch\.|ep\.)\s*([0-9]+)", t, re.I)
    if m:
        return int(m.group(1))
    return -1


def _chapter_sort_key(c: dict):
    n = chapter_number(c.get("title") or "")
    if n > 0:
        return (1, n)
    if PREFACE_PAT.match(_norm(c.get("title") or "")):
        return (0, 0)
    return (2, 0)


def _dedupe_chapters(chapters: list) -> list:
    """章节号可用时按（章节号, 标题）去重：同号不同名（上/下、不同卷）保留。"""
    seen, out = set(), []
    for c in chapters:
        n = chapter_number(c.get("title") or "")
        if n > 0:
            key = (n, _norm(c.get("title") or ""))
            if key in seen:
                continue
            seen.add(key)
        out.append(c)
    return out


def extract_chapters(links: list, base_url: str) -> list:
    out, seen = [], set()
    for a in links or []:
        if not isinstance(a, dict):
            continue
        href = (a.get("href") or "").strip()
        text = re.sub(r"\s+", " ", a.get("text") or "").strip().replace(LINK_MARK, "")
        if not href or href.lower().startswith(("javascript:", "#", "mailto:")):
            continue
        if not CHAP_PAT.search(text) or len(text) > 40:
            continue
        full = _abs(base_url, href)
        key = full.split("#", 1)[0]
        if not full or key in seen:
            continue
        seen.add(key)
        out.append({"title": text, "url": key})
    nums = [chapter_number(c["title"]) for c in out]
    known = [n for n in nums if n > 0]
    if known and len(known) >= max(3, len(out) * 0.7):
        out.sort(key=_chapter_sort_key)
    return _dedupe_chapters(out)


def _nav(links: list, base_url: str, words: tuple) -> str:
    cands = []
    for a in links or []:
        if not isinstance(a, dict):
            continue
        href = (a.get("href") or "").strip()
        if not href or href.lower().startswith(("javascript:", "#", "mailto:")):
            continue
        t = re.sub(r"\s+", "", a.get("text") or "")
        if not t or len(t) > 20:
            continue
        for wi, w in enumerate(words):
            if t == w:
                cands.append((0, wi, len(t), href))
                break
            if w in t and len(t) <= len(w) + 6:
                cands.append((1, wi, len(t), href))
                break
    if not cands:
        return ""
    cands.sort(key=lambda x: (x[0], x[1], x[2]))
    url = _abs(base_url, cands[0][3])
    if not url or _url_path(url) == _url_path(base_url):
        return ""
    return url


def _abs(base: str, href: str) -> str:
    href = (href or "").strip()
    if not href:
        return ""
    if re.match(r"^https?://", href, re.I):
        return href
    try:
        return urljoin(base, href)
    except Exception:
        return ""


# ------------------------------------------------------------------ 抓取

def preview(url: str, timeout: float = 20.0) -> dict:
    html_text, final = fetch(url, timeout)
    info = parse_page(html_text, final, requested_url=url)
    kind = "index" if len(info["chapters"]) >= 3 else "chapter"
    out = {
        "kind": kind,
        "title": info["book_name"] or info["heading"] or info["page_title"],
        "author": info["author"],
        "chapters": info["chapters"][:400],
        "chapter_count": len(info["chapters"]),
        "content_preview": info["content"][:300],
        "chars": info["chars"],
        "url": final,
        "requested_url": url,
        "redirected": info["redirected"],
        "redirected_to_index": info["redirected_to_index"],
    }
    if info["redirected_to_index"]:
        out["notice"] = "请求的地址不存在或已失效，站点跳转到了目录页；请改用目录页地址"
    return out


def crawl(url: str, limit: int = 10, delay: float = 0.8,
          progress=None, timeout: float = 0,
          all_chapters: bool = False, skip_urls=None,
          save=None, max_chapters: int = 5000, start_at: int = 0,
          should_stop=None) -> dict:
    """抓一本书。

    limit        前 N 章（all_chapters=False 时生效）
    all_chapters 抓目录里的全部章节（超过 40 章会尝试翻目录页）
    skip_urls    已存在章节的 URL，用于断点续抓
    save(book)   每 10 章回调一次，用于增量落盘
    """
    html_text, final = fetch(url, timeout)
    info = parse_page(html_text, final, requested_url=url)
    chapters = info["chapters"]

    if len(chapters) < 3:
        # 单章入口：找目录页，找不到就顺着「下一章」走
        index_url = info["index_url"]
        if index_url:
            try:
                ih, ifinal = fetch(index_url, timeout, referer=final)
                iinfo = parse_page(ih, ifinal, requested_url=index_url)
                if len(iinfo["chapters"]) >= 3:
                    idx = next((i for i, c in enumerate(iinfo["chapters"]) if c["url"] == final), 0)
                    chapters = iinfo["chapters"][idx:]
                    info["book_name"] = info["book_name"] or iinfo["book_name"]
            except FetchError:
                pass
        if len(chapters) < 3:
            chapters = [{"title": info["heading"] or "第 1 章", "url": final}]
            nxt = info["next_url"]
            guard = 0
            while nxt and len(chapters) < limit and guard < limit * 2:
                guard += 1
                chapters.append({"title": "续章 %d" % (len(chapters) + 1), "url": nxt})
                try:
                    nh, nfinal = fetch(nxt, timeout, referer=final)
                except FetchError:
                    break
                ninfo = parse_page(nh, nfinal, requested_url=nxt)
                chapters[-1]["title"] = ninfo["heading"] or chapters[-1]["title"]
                nxt = ninfo["next_url"]
                final = nfinal

    if all_chapters:
        if len(chapters) < 40:
            chapters = _expand_index(chapters, info, url, timeout)
        chapters = chapters[:max(1, int(max_chapters))]
    else:
        chapters = chapters[max(0, int(start_at)):]
        chapters = chapters[:max(1, int(limit))]

    skip = set(skip_urls or [])
    if skip:
        chapters = [c for c in chapters if c["url"] not in skip]
    total = len(chapters)
    book = {
        "title": info["book_name"] or _title_guess(info["page_title"]) or "未命名",
        "author": info["author"],
        "source": url,
        "chapters": [],
    }
    for i, ch in enumerate(chapters):
        if should_stop and should_stop():
            book["stopped"] = True
            break
        text = ""
        try:
            ch_html, ch_final = fetch(ch["url"], timeout, referer=url)
            ch_info = parse_page(ch_html, ch_final, requested_url=ch["url"])
            if ch_info.get("redirected_to_index"):
                raise FetchError("地址已失效，站点跳转到了目录页")
            text = ch_info["content"]
            title = ch_info["heading"] or ch["title"]
            # 章节内分页：只跟「下一页」，且标题要还是同一章
            nxt, pages = ch_info.get("page_url") or "", 0
            while nxt and pages < 4:
                pages += 1
                try:
                    ph, pfinal = fetch(nxt, timeout, referer=ch_final)
                    pinfo = parse_page(ph, pfinal, requested_url=nxt)
                except FetchError:
                    break
                if pinfo.get("redirected_to_index"):
                    break
                if not _same_chapter(pinfo["heading"], title):
                    break
                if pinfo["content"]:
                    text += chr(10) + pinfo["content"]
                if pinfo.get("page_url") == nxt:
                    break
                nxt = pinfo.get("page_url") or ""
        except FetchError as e:
            title = ch["title"]
            text = ""
            book.setdefault("errors", []).append("%s：%s" % (ch["title"], e))
        book["chapters"].append({
            "index": i + 1,
            "title": title,
            "url": ch["url"],
            "chars": count_chars(text),
            "text": text,
        })
        if progress:
            progress(i + 1, total, title)
        if save and ((i + 1) % 10 == 0 or i == 0 or i == total - 1):
            try:
                save(book)
            except Exception:
                pass
        if i < total - 1 and delay > 0:
            time.sleep(delay)
    return book


def _expand_index(chapters: list, info: dict, url: str, timeout: float,
                  max_pages: int = 12) -> list:
    """目录分页：常见形态 index_2.html / ?page=2 / page/2 / _2.html。"""
    base = (info.get("index_url") or url or "").rstrip("/")
    if not base:
        return chapters
    have = {c["url"] for c in chapters}
    stem = base[:-5] if base.endswith(".html") else base
    patterns = ["%s/index_%d.html", "%s?page=%d", "%s/page/%d", "%s_%d.html"]
    for n in range(2, max_pages + 1):
        got = []
        for pat in patterns:
            cand = pat % (stem, n)
            if cand == base:
                continue
            try:
                h, final = fetch(cand, timeout)
            except FetchError:
                continue
            page = parse_page(h, final, requested_url=cand)
            fresh = [c for c in page["chapters"] if c["url"] not in have]
            if len(fresh) >= 3:
                got = fresh
                break
        if not got:
            break
        for c in got:
            have.add(c["url"])
        chapters = chapters + got
    if len(chapters) > 1:
        nums = [chapter_number(c.get("title") or "") for c in chapters]
        if all(x > 0 for x in nums):
            chapters.sort(key=_chapter_sort_key)
    return chapters


def _same_chapter(a: str, b: str) -> bool:
    norm = lambda s: re.sub(r"[（(]\s*第\s*\d+\s*页\s*[)）]|\s+", "", s or "")
    return norm(a) == norm(b) and bool(norm(a))


def split_txt(text: str, max_chars: int = 0) -> list:
    """本地 TXT 按「第 X 章」切；切不出来就按 3000 字一段。"""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []
    pat = re.compile(
        r"^[ \t]*(第[ \t]*[0-9一二三四五六七八九十百千零两万亿]+[ \t]*[章节回卷集][^\n]{0,40}"
        r"|序章[^\n]{0,30}|楔子[^\n]{0,30}|引子[^\n]{0,30})[ \t]*$", re.M)
    marks = list(pat.finditer(text))
    if marks and (len(marks) >= 2 or not text[:marks[0].start()].strip()):
        out = []
        for i, m in enumerate(marks):
            start = m.end()
            end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
            out.append({"title": m.group(1).strip(), "text": text[start:end].strip()})
        if out:
            return out
    step = max(1, int(max_chars or 3000))
    out = []
    for i in range(0, len(text), step):
        out.append({"title": "第 %d 段" % (i // step + 1), "text": text[i:i + step]})
    return out
