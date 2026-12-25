# -*- coding: utf-8 -*-
"""core.novel 的单元测试：文本清洗、段落切分、分镜切分、要素抽取。

覆盖点（对照 core/novel.py 的真实实现）：
  normalize / paragraphs : 全角空格、\r\n、单换行与双换行、空串
  split_scenes           : max_scenes 1~30 上限、字段结构、空文本
  make_title             : 纯对白不当标题、标题不超过 14 字
  detect_place           : 「站在街心的雨里」抽出「街心」
  _negated               : 「没有撑伞」判为否定
  analyze                : 古风 ancient=True / 现代 ancient=False

这里的用例都是当前实现必须满足的断言：一旦改坏，先看对应用例。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import novel


ANCIENT_TEXT = "他拔出长剑，站在长街上，青石板被雨水打湿。"
MODERN_TEXT = "林晚推开玻璃门，走进便利店，掏出手机看了一眼时间。"

# 三段都超过 12 字，切分时不会被「短段并入上一段」改写，便于核对覆盖关系。
STORY = (
    "沈青梧站在街心的雨里，没有撑伞。远处灯笼摇晃，长街空无一人。\n\n"
    "他抬头看天，雨丝落在眼睫上，街口的风卷起衣角。\n\n"
    "入夜了，街口的酒肆还亮着灯，灯笼在风里轻轻晃。"
)

# 两篇长文：一篇用空行分段，一篇用单换行分段，用来跑 max_scenes 1~30 全量扫描。
def _build_doc(separator):
    parts = []
    for i in range(1, 13):
        parts.append(
            "第%d章 夜行。他握着长剑走过长街，青石板上的雨水映着灯笼。" % i * 3
        )
    return separator.join(parts)


SWEEP_DOCS = {"blank_line": _build_doc("\n\n"), "single_line": _build_doc("\n")}


class TestNormalize(unittest.TestCase):
    """normalize：只做清洗，不改语义，且幂等。"""

    def test_full_width_space_becomes_single_space(self):
        self.assertEqual(novel.normalize("沈青梧\u3000\u3000站在街心"), "沈青梧 站在街心")
        self.assertEqual(novel.normalize("甲\u3000乙"), "甲 乙")

    def test_crlf_and_cr_become_lf(self):
        self.assertEqual(
            novel.normalize("第一行\r\n第二行\r第三行"), "第一行\n第二行\n第三行"
        )

    def test_tab_and_bom_removed(self):
        self.assertEqual(novel.normalize("甲\t乙"), "甲 乙")
        self.assertEqual(novel.normalize("\ufeff第一章 夜行"), "第一章 夜行")

    def test_strips_leading_and_trailing_whitespace(self):
        self.assertEqual(novel.normalize("\u3000 前后 有空格 \n\n"), "前后 有空格")

    def test_empty_inputs(self):
        self.assertEqual(novel.normalize(""), "")
        self.assertEqual(novel.normalize(None), "")
        self.assertEqual(novel.normalize("  \u3000 \n\t "), "")

    def test_idempotent(self):
        messy = "\ufeff \u3000第一章\u3000\r\n\r\n  他来了\t \u3000"
        once = novel.normalize(messy)
        self.assertEqual(novel.normalize(once), once)

    def test_returns_str(self):
        self.assertIsInstance(novel.normalize("文本"), str)
        self.assertIsInstance(novel.normalize(""), str)


class TestParagraphs(unittest.TestCase):
    """paragraphs：单换行也算分段；连续空行只算一次分隔；空串返回 []。"""

    def test_single_newline_splits(self):
        self.assertEqual(
            novel.paragraphs("第一段文字\n第二段文字\n第三段文字"),
            ["第一段文字", "第二段文字", "第三段文字"],
        )

    def test_blank_line_splits(self):
        self.assertEqual(
            novel.paragraphs("第一段文字\n\n第二段文字\n\n\n第三段文字"),
            ["第一段文字", "第二段文字", "第三段文字"],
        )

    def test_mixed_separators(self):
        # 有空行时按空行分块，块内的单换行保留在同一个段落里。
        self.assertEqual(
            novel.paragraphs("第一段文字\n第二段文字\n\n第三段文字"),
            ["第一段文字\n第二段文字", "第三段文字"],
        )

    def test_empty_input_returns_empty_list(self):
        self.assertEqual(novel.paragraphs(""), [])
        self.assertEqual(novel.paragraphs(None), [])
        self.assertEqual(novel.paragraphs("\n\n   \u3000 \n"), [])

    def test_no_blank_entries_and_stripped(self):
        for p in novel.paragraphs("  甲  \n\n 乙 \n\n丙  "):
            self.assertTrue(p)
            self.assertEqual(p, p.strip())
            self.assertNotIn("\u3000", p)

    def test_paragraph_order_preserved(self):
        text = "甲甲甲甲\n\n乙乙乙乙\n\n丙丙丙丙"
        self.assertEqual(novel.paragraphs(text), ["甲甲甲甲", "乙乙乙乙", "丙丙丙丙"])


class TestSplitScenes(unittest.TestCase):
    """split_scenes：空文本返回 []，段数不超过 max_scenes，段结构稳定。"""

    def test_empty_text_returns_empty_list(self):
        self.assertEqual(novel.split_scenes(""), [])
        self.assertEqual(novel.split_scenes("\n\n   \n"), [])

    def test_sweep_max_scenes_1_to_30(self):
        """max_scenes 取 1~30，两篇长文都必须切出不超过上限的段。"""
        for name, doc in SWEEP_DOCS.items():
            for n in range(1, 31):
                with self.subTest(doc=name, max_scenes=n):
                    scenes = novel.split_scenes(doc, max_scenes=n)
                    self.assertGreaterEqual(len(scenes), 1)
                    self.assertLessEqual(len(scenes), n)
                    for s in scenes:
                        self.assertTrue(s["text"].strip())
                        self.assertTrue(s["title"].strip())
                        self.assertEqual(s["chars"], len(s["text"]))
                        self.assertLessEqual(len(s["title"]), 14)

    def test_scene_schema(self):
        scenes = novel.split_scenes(STORY, max_scenes=2)
        self.assertTrue(scenes)
        for i, s in enumerate(scenes, 1):
            self.assertEqual(
                set(s.keys()), {"index", "id", "title", "text", "chars"}
            )
            self.assertEqual(s["index"], i)
            self.assertEqual(s["id"], "sc%d" % i)
            self.assertIsInstance(s["title"], str)
            self.assertIsInstance(s["text"], str)
            self.assertIsInstance(s["chars"], int)
            self.assertEqual(s["chars"], len(s["text"]))

    def test_scene_order_and_coverage(self):
        """所有段落按顺序完整出现在分镜里，没有丢字、没有乱序。"""
        paras = novel.paragraphs(STORY)
        scenes = novel.split_scenes(STORY, max_scenes=3)
        self.assertLessEqual(len(scenes), 3)
        self.assertEqual("\n".join(s["text"] for s in scenes), "\n".join(paras))

    def test_granularity_variants_respect_limit(self):
        doc = SWEEP_DOCS["blank_line"]
        for g in ("fine", "medium", "coarse"):
            with self.subTest(granularity=g):
                scenes = novel.split_scenes(doc, granularity=g, max_scenes=6)
                self.assertGreaterEqual(len(scenes), 1)
                self.assertLessEqual(len(scenes), 6)

    def test_default_call_respects_default_limit(self):
        # 默认 max_scenes=8
        scenes = novel.split_scenes(SWEEP_DOCS["blank_line"])
        self.assertLessEqual(len(scenes), 8)
        self.assertGreaterEqual(len(scenes), 1)

    def test_short_text_not_dropped(self):
        """十几个字的短句也要成段：至少 1 段，且原文不丢。"""
        scenes = novel.split_scenes("他走进客栈。")
        self.assertEqual(len(scenes), 1)
        self.assertEqual(scenes[0]["text"], "他走进客栈。")


class TestMakeTitle(unittest.TestCase):
    """make_title：优先取旁白分句，标题不超过 14 字。"""

    def test_title_length_limit(self):
        bodies = [
            "沈青梧站在街心的雨里，没有撑伞。",
            "这是一段没有任何标点的很长很长的文字需要被截断处理的标题测试",
            "他说这话的时候，窗外的雨停了。",
            "短句。",
            "",
            "   ",
        ]
        for body in bodies:
            with self.subTest(body=body):
                title = novel.make_title(body)
                self.assertTrue(title)
                self.assertLessEqual(len(title), 14)

    def test_takes_first_narration_clause(self):
        self.assertEqual(
            novel.make_title("沈青梧站在街心的雨里，没有撑伞。"), "沈青梧站在街心的雨里"
        )

    def test_skips_short_clauses(self):
        # 首句「他说这话」不足 5 字（去掉「的时候」），应跳到下一个分句。
        self.assertEqual(novel.make_title("他说这话的时候，窗外的雨停了。"), "窗外的雨停了")

    def test_empty_body_falls_back(self):
        self.assertEqual(novel.make_title(""), "分镜")
        self.assertEqual(novel.make_title("   \n "), "分镜")

    def test_clause_title_has_no_trailing_punctuation(self):
        title = novel.make_title("他抬头看天，雨丝落在眼睫上。")
        self.assertFalse(title.endswith(("。", "！", "？")))

    def test_dialogue_is_not_used_as_title(self):
        """标题只从旁白取：任何一句台词都不能成为标题。"""
        body = "“你终于来了。”他说。“我等了三年。”"
        title = novel.make_title(body)
        quotes = novel.RE_QUOTE.findall(body)
        self.assertTrue(quotes)
        for q in quotes:
            self.assertNotIn(title, q.strip())

    def test_fallback_title_keeps_no_quotes(self):
        """兜底分支也要洗掉引号与句末标点。"""
        title = novel.make_title("“走。”她说。")
        self.assertNotIn("“", title)
        self.assertNotIn("”", title)
        self.assertFalse(title.endswith("。"))


class TestDetectPlace(unittest.TestCase):
    """detect_place：只取地点词，不把动词/介词带进结果。"""

    def test_street_center(self):
        place = novel.detect_place("沈青梧站在街心的雨里")
        self.assertEqual(place, "街心")
        self.assertNotIn("站", place)
        self.assertNotIn("在", place)

    def test_inn(self):
        self.assertEqual(novel.detect_place("他走进客栈，坐在窗边"), "客栈")

    def test_no_place_returns_empty(self):
        self.assertEqual(novel.detect_place("他说完这句话就走了。"), "")
        self.assertEqual(novel.detect_place(""), "")


class TestNegated(unittest.TestCase):
    """_negated：否定词紧贴动作词时判为否定（私有函数，按实现直接测）。"""

    def test_negated_action(self):
        self.assertTrue(novel._negated("她没有撑伞", "撑伞"))
        self.assertTrue(novel._negated("他没有拔剑", "拔剑"))
        self.assertTrue(novel._negated("雨里，她没有撑伞", "撑伞"))

    def test_positive_action(self):
        self.assertFalse(novel._negated("她撑伞走过长街", "撑伞"))
        self.assertFalse(novel._negated("她拔剑出鞘", "拔剑"))

    def test_non_adjacent_bu_is_not_negation(self):
        # 「不慌不忙地拔剑」里的「不」不修饰「拔剑」，不应误判。
        self.assertFalse(novel._negated("她不慌不忙地拔剑", "拔剑"))

    def test_analyze_drops_negated_action(self):
        self.assertNotIn("撑伞", novel.analyze("她没有撑伞，也没有回头。")["actions"])
        self.assertIn("拔剑", novel.analyze("她拔剑出鞘，站在长街的雨里。")["actions"])

    def test_negated_props_not_in_scene(self):
        """被否定的道具不进 props，避免画出与情节相反的东西。"""
        props = novel.analyze("她没有撑伞，手里也没有灯笼。")["props"]
        self.assertNotIn("伞", props)
        self.assertNotIn("灯笼", props)


class TestAnalyze(unittest.TestCase):
    """analyze：古风/现代判定与要素字段。"""

    def test_ancient_text_detected(self):
        feat = novel.analyze(ANCIENT_TEXT)
        self.assertIs(feat["ancient"], True)
        self.assertEqual(feat["place"], "长街")
        self.assertIn("长剑", feat["props"])
        self.assertEqual(feat["weather"], "雨")

    def test_modern_text_not_ancient(self):
        feat = novel.analyze(MODERN_TEXT)
        self.assertIs(feat["ancient"], False)
        self.assertEqual([w for w in novel.ANCIENT_WORDS if w in MODERN_TEXT], [])

    def test_ancient_needs_two_hits(self):
        # 单个古风词不算古风
        self.assertIs(novel.analyze("她握着剑。")["ancient"], False)
        self.assertIs(novel.analyze("她握着剑，站在长街。")["ancient"], True)

    def test_empty_text(self):
        feat = novel.analyze("")
        self.assertEqual(feat["chars"], 0)
        self.assertIs(feat["ancient"], False)
        self.assertEqual(feat["place"], "")
        self.assertEqual(feat["weather"], "")
        self.assertEqual(feat["props"], [])
        self.assertEqual(feat["clothing"], [])
        self.assertEqual(feat["actions"], [])
        self.assertEqual(feat["emotion"], "平静")
        self.assertEqual(feat["quotes"], [])
        self.assertEqual(feat["dialogue_count"], 0)
        self.assertEqual(feat["names"], [])

    def test_schema_keys(self):
        feat = novel.analyze(ANCIENT_TEXT)
        for key in (
            "place", "time", "weather", "props", "clothing", "actions",
            "emotion", "quotes", "dialogue_count", "names", "role_words",
            "ancient", "mental", "scenery", "chars",
        ):
            self.assertIn(key, feat)

    def test_bible_look_attached_to_name(self):
        feat = novel.analyze("沈青梧站在街心。沈青梧抬头。", {"沈青梧": "白衣，长发"})
        names = {n["name"]: n for n in feat["names"]}
        self.assertIn("沈青梧", names)
        self.assertEqual(names["沈青梧"]["look"], "白衣，长发")

    def test_quotes_extracted(self):
        feat = novel.analyze("“你终于来了。”他说。“我等了三年。”她低声答道。")
        self.assertEqual(feat["quotes"], ["你终于来了。", "我等了三年。"])
        self.assertEqual(feat["dialogue_count"], 2)


if __name__ == "__main__":
    unittest.main()
