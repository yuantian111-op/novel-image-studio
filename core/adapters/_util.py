# -*- coding: utf-8 -*-
"""适配器共用的小工具。"""
import html as _html
import re

TAG_RE = re.compile(r"<[^>]+>")


def strip_tags(fragment: str) -> str:
    frag = re.sub(r"<br\s*/?>", "\n", fragment or "", flags=re.I)
    frag = re.sub(r"</p>", "\n", frag, flags=re.I)
    return _html.unescape(TAG_RE.sub("", frag))


def extract_div(html: str, class_or_id: str, depth_limit: int = 40) -> str:
    """取 <div class|id="...marker..."> 的内部 HTML，按标签深度配平。"""
    m = re.search(r"<(div|section|article)[^>]*(?:class|id)=\"[^\"]*%s[^\"]*\"[^>]*>" % re.escape(class_or_id),
                  html or "", re.I)
    if not m:
        return ""
    start = m.end()
    tag = m.group(1).lower()
    depth = 1
    i = start
    open_re = re.compile(r"<%s\b" % tag, re.I)
    close_re = re.compile(r"</%s\s*>" % tag, re.I)
    while i < len(html) and depth > 0 and depth < depth_limit:
        o = open_re.search(html, i)
        c = close_re.search(html, i)
        if not c:
            break
        if o and o.start() < c.start():
            depth += 1
            i = o.end()
        else:
            depth -= 1
            if depth == 0:
                return html[start:c.start()]
            i = c.end()
    return html[start:]
