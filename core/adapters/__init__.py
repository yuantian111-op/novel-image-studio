# -*- coding: utf-8 -*-
"""站点适配器注册表。

每个适配器模块约定：
    NAME   = "kakuyomu"
    HOSTS  = ("kakuyomu.jp",)
    match(url) -> bool
    parse(html, url, info) -> dict   # 只回需要覆盖的字段，其它留空

parse_page 会先跑通用解析，再用适配器的返回值覆盖：
    book_name / author / heading / content / chapters / next_url / page_url / index_url
适配器抛异常时自动退回通用结果（info 里会记 adapter_error）。
"""
from . import ao3, kakuyomu, novelbin, readnovelfull, royalroad, syosetu, webnovel

MODULES = [kakuyomu, royalroad, syosetu, webnovel, ao3, novelbin, readnovelfull]


def for_url(url: str):
    for m in MODULES:
        try:
            if m.match(url):
                return m
        except Exception:
            continue
    return None


def list_adapters() -> list:
    out = []
    for m in MODULES:
        out.append({"name": getattr(m, "NAME", m.__name__), "hosts": list(getattr(m, "HOSTS", ()))})
    return out
