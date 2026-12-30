import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "lslabs-geo-for-ecommerce" / "scripts"))

from gpk import text


def nums(passage, *kinds):
    return [(n.value, n.unit) for n in text.numeric_expressions(passage) if not kinds or n.kind in kinds]


class Normalize(unittest.TestCase):
    def test_variants_match(self):
        self.assertTrue(text.contains("續航（最長）７ 小時：關閉ANC", "續航(最長)7小時: 關閉 ANC"))
        self.assertTrue(text.contains("5–10 公分", "5-10公分"))
        self.assertTrue(text.contains("a\u00a0b", "a b"))

    def test_span_points_to_original(self):
        passage = "最長 **７** 小時（關閉降噪）"
        start, end = text.find_all(passage, "7 小時(關閉降噪)")[0]
        self.assertEqual(passage[start:end], "７** 小時（關閉降噪）")

    def test_words_are_not_cut(self):
        self.assertFalse(text.contains("15 W", "5 W"))
        self.assertFalse(text.contains("ANC", "AN"))


class Sentences(unittest.TestCase):
    def test_split(self):
        passage = "甲，乙（丙）。丁；戊 7.5 小時！\n己"
        found = text.sentences(passage)
        self.assertEqual([s.text for s in found], ["甲，乙（丙）。", "丁；", "戊 7.5 小時！", "己"])
        for s in found:
            self.assertEqual(passage[s.start:s.end], s.text)

    def test_decimal_and_list_marker_do_not_split(self):
        self.assertEqual(len(text.sentences("1. 重 5.2 g")), 1)


class Numbers(unittest.TestCase):
    def test_single_letter_hyphenated_units_and_decimal_commas(self):
        for sample, expected in [("450-g lamp", ("450", "g")), ("25-W bulb", ("25", "W")),
                                 ("2 pounds", ("2", "lb")), ("USD 999", ("999", "美元")),
                                 ("1,5 kg", ("1.5", "kg")), ("1,500 g", ("1500", "g"))]:
            self.assertEqual(nums(sample), [expected], sample)
        self.assertEqual([n.kind for n in text.numeric_expressions("AB-450-G")], ["model"])

    def test_distinct_units_keep_significant_case(self):
        for small, large in [("mW", "MW"), ("mV", "MV"), ("mA", "MA"), ("mHz", "MHz"),
                             ("Mbps", "MBps"), ("Mb/s", "MB/s"), ("Gb", "GB")]:
            with self.subTest(unit=large):
                self.assertNotEqual(nums("5 " + small), nums("5 " + large))
        self.assertEqual(nums("100 Mbps"), nums("100 Mb/s"))
        self.assertEqual(nums("100 MBps"), nums("100 MB/s"))
    def test_same_unit_different_spelling(self):
        for a, b in (("1.5 hr", "1.5 小時"), ("10 mins", "10分鐘"), ("7 公分", "7cm"), ("3 inch", "3 吋"),
                     ("20 ㎡", "20 平方公尺"), ("1,200 mAh", "１２００mAh"), ("50％", "50 %"), ("7-hour", "7 小時")):
            self.assertEqual(nums(a), nums(b), a)

    def test_fraction_range_dimension(self):
        self.assertEqual(nums("1/2 杯"), [("0.5", "杯")])
        self.assertEqual(nums("5–10 坪"), [("5-10", "坪")])
        self.assertEqual(nums("5 小時至 10 小時"), [("5-10", "小時")])
        self.assertEqual(nums("-10°C 至 35°C"), [("-10-35", "°C")])
        self.assertEqual(nums("12 x 6 × 3 mm"), [("12", "mm"), ("6", "mm"), ("3", "mm")])
        self.assertEqual(nums("3x"), [("3", "倍")])
        self.assertEqual(nums("50/60Hz"), [("50", "Hz"), ("60", "Hz")])
        self.assertEqual(nums("2.4 / 5 GHz"), [("2.4", "GHz"), ("5", "GHz")])
        self.assertEqual(nums("10W/7.5W"), [("10", "W"), ("7.5", "W")])

    def test_chinese_large_units_are_not_multiplied_twice(self):
        for phrase, expected in [("一億二萬", 100020000), ("一億零二萬三千", 100023000),
                                 ("一千萬", 10000000), ("一萬億", 10**12), ("十二萬三千", 123000)]:
            with self.subTest(phrase=phrase):
                self.assertEqual(text.chinese_number(phrase), expected)
        self.assertIsNone(text.chinese_number("二百天"))
        self.assertIsNone(text.chinese_number("兩點"))

    def test_chinese_numbers(self):
        self.assertEqual(nums("三次、兩小時、一成、半小時、一個半小時、兩年半、二十四小時、十分鐘"),
                         [("3", "次"), ("2", "小時"), ("10", "%"), ("0.5", "小時"), ("1.5", "小時"), ("2.5", "年"),
                          ("24", "小時"), ("10", "分鐘")])
        atoms = {a for n in text.numeric_expressions("四分之一、25%、百分之二十五") for a in n.atoms}
        self.assertEqual(atoms, {("25", "%")})
        self.assertEqual(nums("十分好用，萬一不適合也沒有一定要買"), [])

    def test_multiplier_and_money(self):
        self.assertEqual(nums("10 萬次"), [("100000", "次")])
        self.assertEqual(nums("NT$1,990"), nums("1990 元"))

    def test_models_are_marked(self):
        for name in ("AB-1000X", "X1", "IPX4", "802.11ax", "5XL", "AB-1000", "1.2.3"):
            found = text.numeric_expressions(f"型號 {name} 上市")
            self.assertEqual([n.kind for n in found], ["model"], name)
        self.assertEqual(nums("5V2A"), [("5", "V"), ("2", "A")])

    def test_area_and_rate_units(self):
        self.assertEqual(nums("4369mm²"), [("4369", "mm2")])
        self.assertEqual(nums("5 cm² 6 m² 7 m³ 8㎡"), [("5", "cm2"), ("6", "m2"), ("7", "m3"), ("8", "m2")])
        for spelled in ("300 m³/h", "300 m3/hr", "300㎥/h", "３００ m³／hr", "300 立方公尺/小時"):
            self.assertEqual(nums(spelled), [("300", "m3/h")], spelled)
        self.assertEqual(nums("5 m³/min"), [("5", "m3/min")])
        self.assertEqual(text.numeric_expressions("5 m³/min")[0].raw, "5 m³/min")
        self.assertEqual(nums("50 μg/m³ 900 ion/cm³"), [("50", "μg/m3"), ("900", "ion/cm3")])
        for a, b in (("m³/hr", "㎥/h"), ("dBA", "dB(A)"), ("微米", "μm"), ("㎡", "m²")):
            self.assertEqual(text.canonical_unit(a), text.canonical_unit(b))

    def test_rate_spellings(self):
        for spelled in ("m³/小時", "㎥/時", "m3/hr", "立方公尺/小時"):
            self.assertEqual(text.canonical_unit(spelled), "m3/h", spelled)
            self.assertEqual(nums(f"696 {spelled}"), [("696", "m3/h")], spelled)
            self.assertTrue(text.mentions_unit(f"風量({spelled})", "m3/h"), spelled)
        self.assertEqual({text.canonical_unit(u) for u in ("L/分鐘", "L/分", "公升/min")}, {"L/min"})
        self.assertEqual(text.canonical_unit("m/秒"), "m/s")
        for unit in ("m", "小時", "m3"):
            self.assertFalse(text.mentions_unit("風量(m³/小時)", unit), unit)

    def test_times_sign_is_a_count(self):
        def full(passage):
            return [(n.value, n.unit, n.kind) for n in text.numeric_expressions(passage)]
        self.assertEqual(full("2× 2.5 Gbps"), [("2", "", "count"), ("2.5", "Gbps", "quantity")])
        self.assertEqual(full("2 x 2.4/5 GHz"), [("2", "", "count"), ("2.4", "GHz", "quantity"), ("5", "GHz", "quantity")])
        self.assertEqual(full("1 x WPS button"), [("1", "", "count")])
        self.assertEqual(nums("10 x 15 cm"), [("10", "cm"), ("15", "cm")])
        self.assertEqual(nums("3x 變焦"), [("3", "倍")])

    def test_unit_character_inside_a_word(self):
        for passage in ("1024 升級", "3 天線", "10 分享", "2 次世代", "5 台灣", "3 段落", "5 秒殺", "10 分析"):
            self.assertEqual([n.unit for n in text.numeric_expressions(passage)], [""], passage)
        self.assertEqual(nums("2 升 3 天 10 分鐘"), [("2", "L"), ("3", "天"), ("10", "分鐘")])

    def test_shorthand_and_chinese_counts(self):
        found = [(n.value, n.unit, n.kind) for n in text.numeric_expressions("2.5G、10K、5G")]
        self.assertEqual(found, [("2.5", "G", "shorthand"), ("10", "K", "shorthand"), ("5", "G", "shorthand")])
        found = text.numeric_expressions("三部、兩台、三層、雙裝置、雙頻、三頻")
        self.assertEqual([(n.value, n.unit) for n in found], [("3", "部"), ("2", "台"), ("3", "層"), ("2", ""), ("2", ""), ("3", "")])
        self.assertEqual({(n.kind, n.countable) for n in found}, {("count", False)})

    def test_revision_suffix_is_not_a_unit(self):
        self.assertEqual([n.unit for n in text.numeric_expressions("1999+A1")][:1], [""])

    def test_kinds(self):
        self.assertEqual(nums("無線 5.3", "bare"), [("5.3", "")])
        self.assertEqual(nums("1. 甲\n2. 乙 [3] 註4", "quantity", "bare"), [])
        self.assertEqual(nums("這是一款耳機", "quantity", "bare"), [])
        self.assertEqual(nums("5，100 台"), [("5", ""), ("100", "台")])

    def test_superscript_note_is_not_glued(self):
        self.assertEqual(nums("7 小時¹"), [("7", "小時")])


if __name__ == "__main__":
    unittest.main()
