# -*- coding: utf-8 -*-
"""core.genre 的单元测试：12 段题材片段、边界输入、画风映射与词表规模。

覆盖点（对照 core/genre.py 的真实实现）：
  detect      : 每个题材的 genre / name / era / style / confidence / signals
  空输入      : general、不崩、低置信度、signals 为空
  混合文本    : 仙侠 + 都市时取得分高者，置信度低于单题材
  书名单独命中: title 权重 ×3，只有 title 也能判定
  styles_for  : 13 个题材都非空、长度为 3、id 全部落在 9 个已有画风里
  genre_list  : 覆盖 13 个题材，首画风与 styles_for 一致
  词表        : 每类 15~25 个高区分度关键词，且不同题材不共用词
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import genre, styles


STYLE_IDS = {s["id"] for s in styles.STYLES}
EXPECTED_GENRES = [
    "xianxia", "xuanhuan", "wuxia", "urban", "romance", "mystery", "horror",
    "scifi", "history", "game", "school", "fanfic", "general",
]
EXPECTED_STYLES = {
    "xianxia": ["guofeng", "ink", "cinematic"],
    "xuanhuan": ["cinematic", "dark", "oil"],
    "wuxia": ["guofeng", "ink", "cinematic"],
    "urban": ["photo", "cinematic", "watercolor"],
    "romance": ["photo", "cinematic", "watercolor"],
    "mystery": ["dark", "cinematic", "ink"],
    "horror": ["dark", "cinematic", "ink"],
    "scifi": ["cyberpunk", "cinematic", "dark"],
    "history": ["oil", "guofeng", "cinematic"],
    "game": ["anime", "cyberpunk", "cinematic"],
    "school": ["anime", "watercolor", "photo"],
    "fanfic": ["anime", "cyberpunk", "cinematic"],
    "general": ["cinematic", "guofeng", "anime"],
}

# (genre, name, era, 150~300 字的仿真片段)
SNIPPETS = [
    (
        "xianxia", "仙侠", "ancient",
        "夜雨落在青云宗的山门前，沈砚收了御剑术，沿着湿滑的石阶往上走。山下的长街还亮着灯笼，他却没有回头。"
        "山风卷着雨丝，灯火在石阶上碎成一地。丹田里的灵气已经乱了，金丹隐隐作痛；三日前渡劫失败，元婴几乎溃散，"
        "只能靠宗门灵脉续命。守门弟子低声说掌门在洞府等他。沈砚拂去衣袖上的雨水，心里清楚，今夜若不能借法宝压住"
        "天劫余威，这条修仙路便走到头了。",
    ),
    (
        "xuanhuan", "玄幻", "ancient",
        "乌坦城的斗气擂台边，少年萧炎缓缓抬起手，掌心一缕异火跳动。三年前他还是人人嘲笑的废物，武魂破碎，血脉被封，"
        "连最低级的魔兽都打不过。如今魂环在身，斗帝的气息压得整条长街鸦雀无声。他望向高台上的大帝虚影，知道所谓神界"
        "不过是另一座更大的牢笼。药老的声音在戒指里响起：“炼器的事先放一放，先杀了这条龙族的杂种。”萧炎笑了笑，"
        "魔核在掌心裂开。",
    ),
    (
        "wuxia", "武侠", "ancient",
        "洛阳城外的客栈里，最后一盏油灯将熄。顾长风把长剑横在膝上，用内力逼出掌心的毒血。江湖上人人都说，青城派的"
        "剑法天下第一，可今夜来的这位刀客，招式里没有半点门派路数。窗外马蹄声急，镖局的旗子在风里猎猎作响。他想起"
        "师父临终前的话：侠客可以死，侠义不能丢。顾长风笑了笑，点穴封住右臂，提剑推门，走进漫天大雪。",
    ),
    (
        "urban", "都市", "modern",
        "凌晨一点，写字楼的灯还亮着。林舟把第三杯咖啡放在键盘旁，盯着屏幕上的合同条款，脑子里全是明天的融资路演。"
        "总裁在群里发来一条微信，只有四个字：明天上市。他笑了笑，把手机扣在桌上。房贷、车贷、团队的工资，全压在这"
        "一版商业计划书上。地铁已经停运，他叫了辆网约车，路过便利店时买了一瓶水。城市很大，可他连抬头看一眼霓虹的"
        "力气都没有。",
    ),
    (
        "romance", "言情", "modern",
        "毕业五年，苏晚在同学的婚礼上又见到周叙。他替她挡了一杯酒，袖口还是当年那种淡淡的雪松味。她想起高三那年的"
        "暗恋，想起自己塞进他课桌的情书，想起毕业那天没说出口的告白。手机在包里震了震，她没有看。周叙忽然问她："
        "“你还记得白月光这个词吗？”苏晚心跳得厉害，握着杯子的手指发白。散场时他追出来，把伞举到她头顶，低声说："
        "“这次换我追你，行不行？”她没回答，只是脸红了。",
    ),
    (
        "mystery", "悬疑", "modern",
        "雨下了一夜，刑警队赶到旧城区那栋出租屋时，门口已经拉起了警戒线。死者仰面躺在客厅，尸检报告显示死亡时间在"
        "凌晨两点，可监控里没有任何人进出。报案人是楼下的房东，他说昨夜只听见一声闷响，手机里的通话记录停在一点"
        "五十。侦探蹲下身，从沙发缝里夹出一枚纽扣，又看了看桌上没喝完的茶。凶手很谨慎，现场几乎没有指纹，但正是"
        "这份干净，让所有线索都指向那个自称有不在场证明的人。",
    ),
    (
        "horror", "恐怖", "modern",
        "那间凶宅挂在网上半年，租金低得离谱。中介说前一个租客半夜听见敲门声，开门却什么都没有。林小满搬进去的第一晚，"
        "手机信号就断了，墙里传来指甲刮擦的声音。她打开手电，看见衣柜镜子上多了一个血手印。楼道里的声控灯一盏盏灭"
        "下去，阴气顺着门缝往里钻。她想起邻居说过，这栋楼以前做过停尸房，每年七月都要烧纸人。门把手忽然自己转了"
        "一下，她尖叫着后退，后背撞上电梯门。",
    ),
    (
        "scifi", "科幻", "future",
        "“跃迁倒计时三十秒。”舰桥的红色警报一遍遍闪。林澈把手按在控制台上，看着舷窗外那颗被采空的星球。飞船从空间站"
        "脱离时，曲率引擎发出低沉的轰鸣，虫洞在星舰前方张开一道苍白的光。她是这艘船上最后一个还能操作义体的人，"
        "人工智能冷静地报告：氧气剩余四小时，目的地还有六光年。林澈笑了一下，把全息星图放大。只要穿过那片陨石带，"
        "人类殖民地就还在。",
    ),
    (
        "history", "历史", "ancient",
        "天启三年，朝堂上的雪还没化。御史跪在丹墀下，弹劾宰相私吞边关粮草。皇帝没有说话，只把手中的茶盏轻轻放下。"
        "太监尖细的嗓音在殿里回荡，宣读那道早已写好的圣旨：削去相位，发配岭南。丞相没有辩解，起身时衣摆扫过金砖，"
        "像一片落地的枯叶。史官在角落里提笔，把这一天记进年号之下。殿外的长街上，百姓还不知道，一场变法已经死了。",
    ),
    (
        "game", "游戏", "modern",
        "网吧的空调坏了，键盘上全是汗。阿凯戴着耳机，盯着屏幕右下角的血条，手指在技能栏上敲得飞快。今晚是公会战的"
        "最后一场，排行榜第一的战队就在对面。他这号练了三年，副本全通，装备毕业，连复活点都背得下来。队长在语音里"
        "喊：“别管小龙了，直接开团！”阿凯笑了笑，把最后一点蓝灌进大招。屏幕暗下去之前，他看见世界频道刷过一行字："
        "新手村欢迎你。",
    ),
    (
        "school", "校园", "modern",
        "高三的晚自习总是很长。林夏把校服外套搭在椅背上，低头写那套永远写不完的数学卷子。班主任从后门进来，敲了敲"
        "她的课桌，提醒她明天期末考试别迟到。同桌偷偷塞来一张纸条，上面画着操场边的篮球场。手机在桌洞里震了一下，"
        "她没敢看。教室的灯管嗡嗡响，窗外，教导主任正拿着手电巡楼。下课铃响的时候，整栋教学楼都活了过来，只有黑板"
        "上的高考倒计时还亮着。",
    ),
    (
        "fanfic", "同人/轻小说", "modern",
        "论坛上那篇同人文又更新了。楼主在标题里写着“异世界转生×原作向”，底下跟了三百多条回复。作者君说这次要让勇者"
        "终于打败魔王，还要给傲娇女主角加一段好感度爆表的番外。读者们一边喊着龙傲天老套，一边把设定集翻到卷边。"
        "有人贴出二创角色卡，有人认真考据原作的魔法学院时间线。林见夏关了电脑，心想：这群人写轻小说，比写论文还认真。",
    ),
]

MIXED_TEXT = (
    "沈砚御剑落在长街尽头，收剑时灵气还未散尽。他奉宗门之命下山，怀里揣着一枚压制的法宝，神识却始终扫不到元婴的"
    "踪迹。三日前渡劫失败，金丹裂了一道缝，若不尽快找到那味灵药，他连御剑的力气都撑不过今夜。长街另一头，写字楼的"
    "灯亮着，一个自称总裁的男人在等他签合同。沈砚不懂什么叫融资，也不懂上市，只知道手机里那条微信说：东西在顶楼。"
)

CITY_TEXT = "林舟在写字楼里加班，总裁发来一条微信，明天融资上市。"


class TestSnippets(unittest.TestCase):
    """12 个题材各一段 150~300 字的仿真片段。"""

    def test_snippet_length(self):
        for gid, _name, _era, text in SNIPPETS:
            with self.subTest(genre=gid):
                self.assertGreaterEqual(len(text), 150)
                self.assertLessEqual(len(text), 300)

    def test_each_genre_detected(self):
        for gid, name, era, text in SNIPPETS:
            with self.subTest(genre=gid):
                result = genre.detect(text=text)
                self.assertEqual(result["genre"], gid)
                self.assertEqual(result["name"], name)
                self.assertEqual(result["era"], era)
                self.assertIn(result["style"], genre.styles_for(gid))
                self.assertEqual(result["style"], genre.styles_for(gid)[0])
                self.assertGreaterEqual(result["confidence"], 0.2)
                self.assertLessEqual(result["confidence"], 0.95)
                self.assertTrue(result["signals"])
                self.assertIn(result["signals"][0], "".join(text))

    def test_result_shape(self):
        result = genre.detect(text=SNIPPETS[0][3])
        self.assertEqual(
            set(result),
            {"genre", "name", "style", "confidence", "signals", "era"},
        )
        self.assertIsInstance(result["signals"], list)
        self.assertTrue(all(isinstance(s, str) and s for s in result["signals"]))
        self.assertLessEqual(len(result["signals"]), 10)


class TestEdgeCases(unittest.TestCase):
    """空输入、无信号文本、混合文本、书名单独命中。"""

    def test_empty_input_returns_general(self):
        for kwargs in ({}, {"title": ""}, {"text": ""}, {"title": "", "text": ""}):
            with self.subTest(kwargs=kwargs):
                result = genre.detect(**kwargs)
                self.assertEqual(result["genre"], "general")
                self.assertEqual(result["name"], "通用")
                self.assertEqual(result["style"], "cinematic")
                self.assertEqual(result["signals"], [])
                self.assertEqual(result["era"], "")
                self.assertGreaterEqual(result["confidence"], 0.2)
                self.assertLessEqual(result["confidence"], 0.3)

    def test_none_and_neutral_text(self):
        self.assertEqual(genre.detect(None, None)["genre"], "general")
        result = genre.detect(text="他推开门，走了出去。")
        self.assertEqual(result["genre"], "general")
        self.assertEqual(result["signals"], [])
        self.assertLessEqual(result["confidence"], 0.3)

    def test_mixed_text_picks_higher_score(self):
        result = genre.detect(title="", text=MIXED_TEXT)
        self.assertEqual(result["genre"], "xianxia")
        self.assertEqual(result["name"], "仙侠")
        self.assertGreaterEqual(result["confidence"], 0.4)
        self.assertLessEqual(result["confidence"], 0.8)
        self.assertIn("御剑", result["signals"])
        pure = genre.detect(text=SNIPPETS[0][3])
        self.assertLess(result["confidence"], pure["confidence"])

    def test_title_only_hit(self):
        result = genre.detect(title="御剑飞升录")
        self.assertEqual(result["genre"], "xianxia")
        self.assertEqual(result["name"], "仙侠")
        self.assertEqual(result["style"], "guofeng")
        self.assertEqual(result["era"], "")
        self.assertIn("御剑", result["signals"])
        self.assertIn("飞升", result["signals"])
        self.assertGreaterEqual(result["confidence"], 0.2)

    def test_title_weight_three_times(self):
        without_title = genre.detect(text=CITY_TEXT)
        self.assertEqual(without_title["genre"], "urban")
        with_title = genre.detect(title="御剑飞升录", text=CITY_TEXT)
        self.assertEqual(with_title["genre"], "xianxia")
        self.assertIn("御剑", with_title["signals"])

    def test_confidence_is_bounded(self):
        for _gid, _name, _era, text in SNIPPETS:
            with self.subTest(genre=_gid):
                conf = genre.detect(text=text)["confidence"]
                self.assertIsInstance(conf, float)
                self.assertGreaterEqual(conf, 0.2)
                self.assertLessEqual(conf, 0.95)


class TestStyles(unittest.TestCase):
    """画风映射：只能使用 core/styles.py 里已有的 9 个 id。"""

    def test_nine_styles_exist(self):
        self.assertEqual(len(STYLE_IDS), 9)

    def test_styles_for_all_genres(self):
        for gid in EXPECTED_GENRES:
            with self.subTest(genre=gid):
                got = genre.styles_for(gid)
                self.assertTrue(got)
                self.assertEqual(len(got), 3)
                self.assertEqual(len(got), len(set(got)))
                self.assertEqual(got, EXPECTED_STYLES[gid])
                for sid in got:
                    self.assertIn(sid, STYLE_IDS)

    def test_unknown_genre_falls_back(self):
        self.assertEqual(genre.styles_for("不存在"), genre.styles_for("general"))
        self.assertEqual(genre.styles_for(""), genre.styles_for("general"))
        self.assertEqual(genre.styles_for(None), genre.styles_for("general"))

    def test_styles_for_is_case_and_space_tolerant(self):
        self.assertEqual(genre.styles_for("  XIANXIA  "), genre.styles_for("xianxia"))
        self.assertEqual(genre.styles_for("Urban"), genre.styles_for("urban"))

    def test_styles_for_accepts_chinese_name(self):
        self.assertEqual(genre.styles_for("仙侠"), genre.styles_for("xianxia"))
        self.assertEqual(genre.styles_for("同人/轻小说"), genre.styles_for("fanfic"))
        self.assertEqual(genre.styles_for(" 悬疑 "), genre.styles_for("mystery"))

    def test_returned_list_is_a_copy(self):
        got = genre.styles_for("xianxia")
        got.append("cinematic")
        self.assertEqual(len(genre.styles_for("xianxia")), 3)


class TestGenreList(unittest.TestCase):
    """题材清单必须覆盖 13 个题材，且首画风与 styles_for 一致。"""

    def test_cover_all_genres(self):
        items = genre.genre_list()
        self.assertEqual(len(items), 13)
        self.assertEqual([item["genre"] for item in items], EXPECTED_GENRES)
        self.assertEqual(len({item["genre"] for item in items}), 13)

    def test_item_shape_and_style(self):
        for item in genre.genre_list():
            with self.subTest(genre=item["genre"]):
                self.assertEqual(set(item), {"genre", "name", "style"})
                self.assertTrue(item["name"])
                self.assertEqual(item["style"], genre.styles_for(item["genre"])[0])
                self.assertIn(item["style"], STYLE_IDS)

    def test_names_are_chinese(self):
        names = [item["name"] for item in genre.genre_list()]
        self.assertIn("仙侠", names)
        self.assertIn("同人/轻小说", names)
        self.assertIn("通用", names)


class TestKeywordTables(unittest.TestCase):
    """词表规模与去污染：每类 15~25 词，跨题材不共用同一个词。"""

    def test_keyword_counts(self):
        for item in genre.GENRES:
            with self.subTest(genre=item["genre"]):
                if item["genre"] == "general":
                    self.assertEqual(len(item["keywords"]), 0)
                else:
                    self.assertGreaterEqual(len(item["keywords"]), 15)
                    self.assertLessEqual(len(item["keywords"]), 25)

    def test_keywords_non_empty_and_positive_weight(self):
        for item in genre.GENRES:
            for word, weight in item["keywords"].items():
                with self.subTest(genre=item["genre"], word=word):
                    self.assertTrue(word)
                    self.assertGreater(weight, 0)
                    self.assertLessEqual(weight, 1.6)

    def test_no_keyword_shared_between_genres(self):
        seen = {}
        for item in genre.GENRES:
            for word in item["keywords"]:
                with self.subTest(genre=item["genre"], word=word):
                    self.assertNotIn(word, seen)
                seen[word] = item["genre"]


if __name__ == "__main__":
    unittest.main()
