# -*- coding: utf-8 -*-
"""core.promptgen / core.styles 的单元测试：提示词拼装契约、稳定性、比例表合法性。

覆盖点（对照 core/promptgen.py、core/styles.py 的真实实现）：
  build      : 字段齐全、无模板残留（{ / %s / None）、同输入同输出、bible 外观进提示词
  styles     : RATIOS 每个比例都能映射到 512~2048 且被 8 整除的宽高
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import promptgen, styles


TEXT = "沈青梧站在街心的雨里，没有撑伞。远处灯笼摇晃，长街空无一人。"
BIBLE = {"沈青梧": "白衣，长发及腰，眉眼清冷"}
ANCIENT_TEXT = "他拔出长剑，站在长街上，青石板被雨水打湿。"
MODERN_TEXT = "林晚推开玻璃门，走进便利店，掏出手机看了一眼时间。"
DIALOGUE_TEXT = "“你终于来了。”他说。“我等了三年。”她低声答道。"

REQUIRED_FIELDS = ("prompt", "negative", "ratio", "shot", "subject", "emotion", "style")
RESIDUE_TOKENS = ("{", "}", "%s", "%(", "%r", "None", "NoneType", "{{", "}}")
SAMPLE_TEXTS = (TEXT, ANCIENT_TEXT, DIALOGUE_TEXT, "短句。", "")


class TestRatios(unittest.TestCase):
    """styles.RATIOS：每个比例都要能落到合法的出图宽高上。"""

    def test_ratios_valid_dimensions(self):
        self.assertTrue(styles.RATIOS)
        for key, size in styles.RATIOS.items():
            with self.subTest(ratio=key):
                self.assertIsInstance(size, tuple)
                self.assertEqual(len(size), 2)
                w, h = size
                self.assertIsInstance(w, int)
                self.assertIsInstance(h, int)
                self.assertEqual(w % 8, 0, "%s 宽 %d 不能被 8 整除" % (key, w))
                self.assertEqual(h % 8, 0, "%s 高 %d 不能被 8 整除" % (key, h))
                self.assertTrue(512 <= w <= 2048, "%s 宽 %d 越界" % (key, w))
                self.assertTrue(512 <= h <= 2048, "%s 高 %d 越界" % (key, h))

    def test_ratio_keys_are_well_formed(self):
        for key in styles.RATIOS:
            self.assertRegex(key, r"^\d+(?:\.\d+)?:\d+(?:\.\d+)?$")

    def test_every_style_ratio_exists(self):
        for st in styles.STYLES:
            with self.subTest(style=st["id"]):
                self.assertIn(st["ratio"], styles.RATIOS)

    def test_styles_have_required_metadata(self):
        ids = [st["id"] for st in styles.STYLES]
        self.assertEqual(len(ids), len(set(ids)), "style id 重复")
        self.assertGreaterEqual(len(ids), 5)
        for st in styles.STYLES:
            for key in ("id", "name", "ratio", "anchor", "negative"):
                self.assertTrue(st.get(key), "style %r 缺少 %s" % (st.get("id"), key))


class TestBuildContract(unittest.TestCase):
    """build 的返回契约：字段齐全、无模板残留、可复现。"""

    def test_required_fields_present_and_non_empty(self):
        res = promptgen.build(TEXT, style_id="cinematic", bible=BIBLE)
        for key in REQUIRED_FIELDS:
            with self.subTest(field=key):
                self.assertIn(key, res)
                self.assertIsInstance(res[key], str)
                self.assertTrue(res[key].strip(), "%s 为空" % key)
        self.assertIsInstance(res["features"], dict)
        self.assertIn("style_name", res)
        self.assertIn("shot_key", res)
        self.assertGreater(len(res["prompt"]), 50)

    def test_no_template_residue(self):
        for style in (None, "guofeng", "anime", "ink"):
            for text in SAMPLE_TEXTS:
                with self.subTest(style=style, text=text[:12]):
                    res = promptgen.build(text, style_id=style or "cinematic")
                    for token in RESIDUE_TOKENS:
                        self.assertNotIn(
                            token, res["prompt"], "提示词残留模板片段 %r" % token
                        )
                    self.assertNotIn("，，", res["prompt"])
                    self.assertFalse(res["prompt"].startswith("，"))
                    self.assertFalse(res["prompt"].endswith("，"))
                    self.assertNotIn("\u3000", res["prompt"])
                    self.assertNotIn("  ", res["prompt"])

    def test_features_block_shape(self):
        res = promptgen.build(TEXT)
        self.assertEqual(
            set(res["features"].keys()),
            {"names", "props", "clothing", "dialogue", "dialogue_count"},
        )
        self.assertIsInstance(res["features"]["names"], list)
        self.assertIsInstance(res["features"]["props"], list)
        self.assertIsInstance(res["features"]["clothing"], list)
        self.assertIsInstance(res["features"]["dialogue"], list)
        self.assertIsInstance(res["features"]["dialogue_count"], int)

    def test_features_capture_dialogue(self):
        res = promptgen.build(DIALOGUE_TEXT)
        self.assertEqual(res["features"]["dialogue_count"], 2)
        self.assertEqual(res["features"]["dialogue"], ["你终于来了。", "我等了三年。"])

    def test_deterministic_same_text_same_bible(self):
        first = promptgen.build(TEXT, style_id="cinematic", bible=BIBLE)
        second = promptgen.build(TEXT, style_id="cinematic", bible=dict(BIBLE))
        third = promptgen.build(TEXT, style_id="cinematic", bible=BIBLE)
        self.assertEqual(first, second)
        self.assertEqual(first, third)
        self.assertEqual(first["prompt"], third["prompt"])
        self.assertEqual(
            promptgen.build(DIALOGUE_TEXT), promptgen.build(DIALOGUE_TEXT)
        )

    def test_bible_look_appears_in_prompt(self):
        prompt = promptgen.build(TEXT, bible=BIBLE)["prompt"]
        self.assertIn("眉眼清冷", prompt)
        self.assertIn("白衣", prompt)
        self.assertEqual(promptgen.build(TEXT, bible=BIBLE)["subject"], "沈青梧")


class TestBuildContent(unittest.TestCase):
    """build 的内容选择：画风锚点、比例、景别、古风标记、语言混排。"""

    def test_style_anchor_negative_and_ratio(self):
        for st in styles.STYLES:
            with self.subTest(style=st["id"]):
                res = promptgen.build(TEXT, style_id=st["id"])
                self.assertEqual(res["style"], st["id"])
                self.assertEqual(res["style_name"], st["name"])
                self.assertEqual(res["negative"], st["negative"])
                self.assertEqual(res["ratio"], st["ratio"])
                self.assertIn(st["anchor"], res["prompt"])

    def test_ratio_override(self):
        res = promptgen.build(TEXT, ratio="1:1")
        self.assertEqual(res["ratio"], "1:1")
        self.assertIn(res["ratio"], styles.RATIOS)

    def test_default_ratio_follows_style(self):
        self.assertEqual(promptgen.build(TEXT, style_id="photo")["ratio"], "9:16")
        self.assertEqual(promptgen.build(TEXT, style_id="cinematic")["ratio"], "3:4")

    def test_shot_selection_and_lens(self):
        cases = (
            (DIALOGUE_TEXT, "dialogue", styles.SHOT_DIALOGUE, styles.LENS["SHOT_DIALOGUE"]),
            ("她拔剑出鞘，站在长街的雨里。", "action", styles.SHOT_ACTION, styles.LENS["SHOT_ACTION"]),
            ("她心里想着从前的事。", "mental", styles.SHOT_MENTAL, styles.LENS["SHOT_MENTAL"]),
            ("远处山峦起伏，长街空无一人。", "scenery", styles.SHOT_SCENERY, styles.LENS["SHOT_SCENERY"]),
            ("窗台上落了一层灰。", "default", styles.SHOT_DEFAULT, styles.LENS["SHOT_DEFAULT"]),
        )
        for text, key, shot, lens in cases:
            with self.subTest(shot=key):
                res = promptgen.build(text)
                self.assertEqual(res["shot_key"], key)
                self.assertEqual(res["shot"], shot)
                self.assertIn(shot, res["prompt"])
                self.assertIn(lens, res["prompt"])

    def test_ancient_marker(self):
        self.assertIn("中国古代背景", promptgen.build(ANCIENT_TEXT)["prompt"])
        self.assertNotIn("中国古代背景", promptgen.build(MODERN_TEXT)["prompt"])

    def test_empty_text_still_builds(self):
        res = promptgen.build("")
        self.assertTrue(res["prompt"].strip())
        self.assertTrue(res["subject"].strip())
        self.assertEqual(res["shot_key"], "default")
        self.assertEqual(res["features"]["dialogue_count"], 0)
        for token in RESIDUE_TOKENS:
            self.assertNotIn(token, res["prompt"])

    def test_lang_mix_appends_english_quality(self):
        self.assertNotIn("masterpiece", promptgen.build(TEXT)["prompt"])
        mixed = promptgen.build(TEXT, lang="mix")["prompt"]
        self.assertIn("cinematic lighting", mixed)
        self.assertIn("masterpiece", mixed)

    def test_extra_is_appended(self):
        plain = promptgen.build(TEXT)["prompt"]
        custom = promptgen.build(TEXT, extra="赛博霓虹")["prompt"]
        self.assertIn("赛博霓虹", custom)
        self.assertNotEqual(plain, custom)
        self.assertEqual(promptgen.build(TEXT, extra="   ")["prompt"], plain)

    def test_unknown_style_falls_back_to_first(self):
        res = promptgen.build(TEXT, style_id="no-such-style")
        self.assertEqual(res["style"], styles.STYLES[0]["id"])
        self.assertIs(styles.style_by_id("no-such-style"), styles.STYLES[0])

    def test_contact_sheet_prompt(self):
        self.assertEqual(promptgen.contact_sheet_prompt(["甲", "乙"]), "甲，乙")
        self.assertEqual(promptgen.contact_sheet_prompt([]), "")


class TestSubject(unittest.TestCase):
    """subject 字段的人名抽取。"""

    def test_bible_name_wins(self):
        self.assertEqual(promptgen.build(TEXT, bible=BIBLE)["subject"], "沈青梧")

    def test_subject_never_empty(self):
        for text in SAMPLE_TEXTS:
            with self.subTest(text=text[:10]):
                self.assertTrue(promptgen.build(text)["subject"].strip())

    def test_subject_is_not_pronoun_phrase(self):
        """主语不能是「她低声」这类代词加状语的碎片。"""
        subject = promptgen.build(DIALOGUE_TEXT)["subject"]
        self.assertNotIn("低声", subject)


if __name__ == "__main__":
    unittest.main()
