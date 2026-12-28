import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import RunCase, facts, fixture
from gpk import diagnose, lint


def analyze(draft, change=None):
    data = facts()
    if change:
        change(data)
    return lint.analyze(draft, fixture("snapshot.json"), data)[0]


def fact(result, fid):
    return next(f for f in result["facts"] if f["id"] == fid)


def position(draft, fid="f02", cid="c1", change=None):
    return next(c["position"] for c in fact(analyze(draft, change), fid)["conditions"] if c["id"] == cid)


class Positions(unittest.TestCase):
    def test_each_place(self):
        self.assertEqual(position("關閉降噪時最長 10 小時。"), "same_sentence")
        self.assertEqual(position("最長 10 小時。需關閉降噪。"), "same_paragraph")
        self.assertEqual(position("最長 10 小時。\n需關閉降噪。"), "elsewhere")
        self.assertEqual(position("最長 10 小時。"), "absent")

    def test_alias(self):
        self.assertEqual(position("降噪關閉時最長 10 小時。"), "same_sentence")

    def test_best_occurrence_wins(self):
        self.assertEqual(position("可達 10 小時。\n關閉降噪時最長 10 小時。"), "same_sentence")

    def test_distance_and_windows(self):
        entry = fact(analyze("關閉降噪" + "。" + "字" * 70 + "10 小時"), "f02")
        self.assertEqual(entry["conditions"][0]["distance"], 71)
        self.assertFalse(entry["bound_sentence"])
        self.assertFalse(entry["bound_window_60"])
        self.assertTrue(entry["bound_window_120"])

    def test_fact_without_number(self):
        self.assertTrue(fact(analyze("有 IPX4 防潑水。"), "f04")["present"])
        self.assertFalse(fact(analyze("有 IPX5 防潑水。"), "f04")["present"])
        self.assertFalse(fact(analyze("有 IPX4。"), "f04")["present"])


class Wording(unittest.TestCase):
    def test_quote_counts_as_wording(self):
        entry = fact(analyze("關閉降噪時最長 10 小時。", lambda d: d["facts"][1]["conditions"][0].update(text="沒開消噪", aliases=[])), "f02")
        self.assertEqual((entry["conditions"][0]["position"], entry["conditions"][0]["method"]), ("same_sentence", "quote"))

    def test_single_character_is_ignored(self):
        def change(data):
            data["facts"][1]["conditions"][0].update(text="關", aliases=["強"])
        self.assertEqual(position("加強版，關於 10 小時。", change=change), "absent")

    def test_unknown_unit_is_matched_literally(self):
        def change(data):
            data["facts"][5].update(value="30", unit="葉片")
        self.assertTrue(fact(analyze("共 30 組葉片。", change), "f06")["present"])
        self.assertFalse(fact(analyze("共 30 組，另外附贈一整套可以更換的葉片。", change), "f06")["present"])

    def test_unit_from_row_header(self):
        data, snapshot = facts(), fixture("snapshot.json")
        rows = ("風量(m3/小時) | 強 696 | 中 500", "運轉音量 (dB): 16-53")
        for index, row, value, unit in ((4, rows[0], "696", "m3/小時"), (5, rows[1], "53", "dB")):
            snapshot["blocks"][index + 1]["text"] = row
            data["facts"][index].update(value=value, unit=unit, conditions=[])
            data["facts"][index]["source"]["quote"] = row
        for draft in ("強檔 696 m3/小時，最大 53 dB。", "強檔 696 m³/h，音量 16-53 分貝。", "\n".join(rows),
                      "| 風量 (m³/h) | 強 696 |\n| 音量 (dB) | 53 |"):
            result = lint.lint_text(draft, data, snapshot)
            self.assertTrue(fact(result, "f05")["present"] and fact(result, "f06")["present"], draft)
            self.assertEqual(result["metrics"]["untraced_numbers"]["items"], [], draft)
        found = lint.lint_text("強檔 696 分鐘，最大 54 dB。", data, snapshot)
        self.assertEqual(found["metrics"]["untraced_numbers"]["count"], 2)

    def test_count_fact_is_located(self):
        def change(data):
            data["facts"][5].update(value="2", unit="埠")
        for draft in ("2× USB-A", "兩個插孔", "雙介面"):
            self.assertTrue(fact(analyze(draft, change), "f06")["present"], draft)

    def test_interchangeable_counters(self):
        def change(data):
            data["facts"][5].update(value="150", unit="台")
        for draft, expected in (("連 150 個裝置", True), ("連 150 次", False)):
            self.assertEqual(fact(analyze(draft, change), "f06")["present"], expected)

    def test_shorter_wording_inside_longer(self):
        def change(data):
            for f, words in zip(data["facts"][:2], ("無線充電", "磁吸無線充電"), strict=True):
                f["conditions"][0].update(text=words, aliases=[])
        self.assertEqual(position("磁吸無線充電 8 小時。", "f01", change=change), "absent")
        self.assertEqual(position("磁吸無線充電與無線充電都是 8 小時。", "f01", change=change), "same_sentence")

    def test_condition_borrowed_from_peer(self):
        def change(data):
            for f in data["facts"][:2]:
                f["conditions"][1].update(text="示範底座", critical=True)
        draft = "開啟降噪 8 小時，需示範底座。關閉降噪 10 小時。"
        result = analyze(draft, change)
        first, second = (fact(result, f)["conditions"][1] for f in ("f01", "f02"))
        self.assertEqual(first["values_in_sentence"], ["f01"])
        self.assertEqual((second["position"], second["borrowed_from"]), ("absent", ["f01"]))
        self.assertEqual(result["metrics"]["critical_condition_retention"]["num"], 3)
        data = facts()
        change(data)
        self.assertEqual(diagnose.completeness(draft, data)["whole"]["num"], 1)
        self.assertEqual(diagnose.completeness(draft + "都需示範底座。", data)["whole"]["num"], 2)


class Metrics(unittest.TestCase):
    def test_ratios_keep_counts(self):
        metrics = analyze("關閉降噪時最長 10 小時。單次 8 小時。")["metrics"]
        self.assertEqual((metrics["fact_retention"]["num"], metrics["fact_retention"]["den"]), (2, 6))
        self.assertEqual((metrics["bound_sentence"]["num"], metrics["bound_sentence"]["den"]), (1, 2))
        self.assertEqual((metrics["critical_condition_retention"]["num"],
                          metrics["critical_condition_retention"]["den"]), (1, 2))

    def test_untraced(self):
        items = analyze("可聽 12 小時，重 5.2 公克，X9 與 X1，一款好物。")["metrics"]["untraced_numbers"]["items"]
        self.assertEqual([(i["value"], i["unit"]) for i in items], [("12", "小時")])
        self.assertEqual(analyze("可聽 10 分鐘")["metrics"]["untraced_numbers"]["count"], 0)
        self.assertEqual(analyze("可聽 20 分鐘")["metrics"]["untraced_numbers"]["count"], 1)

    def test_qualifier_aliases(self):
        def change(data):
            data["facts"][1]["qualifier_aliases"] = ["破紀錄"]
        self.assertEqual(analyze("關閉降噪破紀錄 10 小時。", change)["metrics"]["qualifier_dropped"]["num"], 0)

    def test_counts_are_not_untraced(self):
        found = analyze("兩台、雙裝置、三頻、2 x 8 小時")["metrics"]["untraced_numbers"]
        self.assertEqual(found["count"], 0)

    def test_qualifier(self):
        self.assertEqual(analyze("關閉降噪 10 小時。")["metrics"]["qualifier_dropped"]["num"], 1)
        self.assertEqual(analyze("關閉降噪最多 10 小時。")["metrics"]["qualifier_dropped"]["num"], 0)


class Mismatch(unittest.TestCase):
    def kinds(self, draft, change=None):
        return {i["fact"]: i["kind"] for i in analyze(draft, change)["metrics"]["mismatch"]["items"]}

    def test_swapped_in_two_sentences(self):
        found = self.kinds("開啟降噪時最長 10 小時。關閉降噪時最長 8 小時。")
        self.assertEqual(set(found), {"f01", "f02"})

    def test_swapped_in_one_sentence(self):
        for draft in ("開啟降噪最長 10 小時，關閉降噪最長 8 小時。", "10 小時（開啟降噪）、8 小時（關閉降噪）",
                      "開啟降噪時，最長 10 小時，關閉降噪時，最長 8 小時"):
            self.assertEqual(set(self.kinds(draft)), {"f01", "f02"}, draft)

    def test_correct_binding(self):
        for draft in ("開啟降噪最長 8 小時，關閉降噪最長 10 小時。", "8 小時（開啟降噪）、10 小時（關閉降噪）",
                      "開啟降噪時，最長 8 小時，關閉降噪時，最長 10 小時", "最長 8 小時或 10 小時，分別為開啟降噪與關閉降噪",
                      "開啟降噪與關閉降噪分別為 8 小時、10 小時", "最長 8 小時。最長 10 小時。"):
            self.assertEqual(self.kinds(draft), {}, draft)

    def test_member_without_own_condition(self):
        def change(data):
            data["facts"][0]["conditions"] = []
        self.assertEqual(self.kinds("單次 8 小時，關閉降噪共 10 小時。", change), {})
        self.assertEqual(self.kinds("關閉降噪 8 小時，單次 10 小時。", change)["f01"], "wrong_binding")

    def test_nested_condition_text(self):
        def change(data):
            data["facts"][0]["conditions"][0]["aliases"] = ["降噪"]
        self.assertEqual(self.kinds("關閉降噪時最長 8 小時。", change), {"f01": "wrong_binding"})


class Interface(unittest.TestCase):
    def test_lint_text(self):
        draft = "安靜模式關掉後最長 10 小時，另有 7 小時。"
        plain = lint.lint_text(draft, facts(), fixture("snapshot.json"))
        self.assertEqual(plain, analyze(draft))
        self.assertEqual(plain["defects"]["critical_absent"], 1)
        mapped = lint.lint_text(draft, facts(), mapping={"f02.c1": "安靜模式關掉後"})
        self.assertEqual(mapped["defects"]["critical_absent"], 0)
        self.assertEqual(mapped["defects"]["untraced_numbers"], 1)


class Command(RunCase):
    def test_map(self):
        self.write("drafts/m.md", "安靜模式關掉後最長 10 小時。")
        self.write("maps/m.json", {"facts": {"f02": {"conditions": {"c1": "安靜模式關掉後"}}}})
        self.gpk("lint", "--draft", "m")
        entry = fact(self.read("lint/m.json"), "f02")["conditions"][0]
        self.assertEqual((entry["position"], entry["method"]), ("same_sentence", "map"))
        self.write("maps/m.json", {"f02.c1": "安靜模式關掉後"})
        self.gpk("lint", "--draft", "m")
        for bad in ({"f02.c1": "稿件沒有這句"}, {"f99": "最長"}):
            self.write("maps/m.json", bad)
            self.gpk("lint", "--draft", "m", expect=2)

    def test_defects_and_notes(self):
        out = self.gpk("lint", "--draft", "direct")
        self.assertIn("缺陷：3", out)
        self.assertEqual(self.read("lint/direct.json")["defects"], {
            "untraced_numbers": 0, "mismatch": 0, "critical_absent": 3, "qualifier_dropped": 0, "total": 3})
        self.gpk("diagnose")
        self.gpk("lint", "--draft", "original", "--with-notes")
        found = self.read("lint/original.json")
        self.assertEqual(found["metrics"]["critical_condition_retention"]["num"], 2)
        self.assertEqual(found["with_notes"]["metrics"]["critical_condition_retention"]["num"], 5)
        self.gpk("lint", "--draft", "bound", "--with-notes", expect=2)

    def strict(self, draft, *extra, expect=1):
        self.write("drafts/s.md", draft)
        out = self.gpk("lint", "--draft", "s", "--strict", *extra, expect=expect)
        return out, self.read("lint/s.json")["strict_failures"]

    def test_invalid_mapping_reports_the_bad_section(self):
        self.write("maps/bound.json", {"facts": {"f01": {"conditions": ["c1"]}}})
        self.assertIn("conditions", self.gpk("lint", "--draft", "bound", expect=2))

    def test_negated_mode_is_not_a_positive_condition(self):
        good = (self.run_dir / "drafts/bound.md").read_text(encoding="utf-8")
        for word in ("未開啟降噪", "不開啟降噪", "並未 開啟降噪", "沒有開啟降噪", "未降噪開啟"):
            with self.subTest(word=word):
                _, failures = self.strict(good.replace("開啟降噪", word))
                self.assertTrue(failures)
        self.assertFalse(self.strict(good, expect=0)[1])

    def test_strict_needs_same_sentence(self):
        out, found = self.strict("關閉降噪；最長 10 小時。\n開啟降噪最長 8 小時。")
        self.assertEqual([(f["kind"], f["fact"], f["condition"], f["position"]) for f in found],
                         [("critical_not_bound", "f02", "c1", "same_paragraph")])
        for piece in ("f02", "關閉降噪", "在同段另一句", "最長 10 小時。", "分號與句號都算句界"):
            self.assertIn(piece, found[0]["message"])
        self.assertIn(found[0]["message"], out)
        self.assertEqual(self.strict("最長 10 小時。\n需關閉降噪。")[1][0]["position"], "elsewhere")

    def test_strict_other_reasons(self):
        def kinds(draft, *extra):
            return [f["kind"] for f in self.strict(draft, *extra)[1]]
        self.assertEqual(kinds("關閉降噪 10 小時。"), ["qualifier_dropped"])
        self.assertEqual(kinds("最長 10 小時。"), ["critical_absent"])
        self.assertEqual(kinds("可聽 77 小時。"), ["untraced_number"])
        self.assertIn("mismatch", kinds("開啟降噪最長 10 小時。"))
        good = "關閉降噪最長 10 小時。"
        self.assertEqual(kinds(good, "--limit", str(len(good) - 1)), ["too_long"])
        self.assertEqual(self.strict(good, "--limit", str(len(good)), expect=0)[1], [])
        self.gpk("lint", "--draft", "s", "--limit", str(len(good) - 1))  # 沒有 --strict 不擋
        self.gpk("lint", "--draft", "s", "--limit", "0", expect=2)

    def test_unrecognized_facts(self):
        out, found = self.strict("關閉降噪最長 10 小時。", expect=0)
        self.assertEqual(found, [])
        self.assertIn("maps/s.json", out)
        self.assertIn("- f05 單耳 重量 5.2 g", out)
        self.assertIn("有 1 筆無數值事實未被認出，其條件未檢查", out)
        listed = self.read("lint/s.json")["unrecognized_facts"]
        self.assertEqual([(f["id"], f["has_value"]) for f in listed],
                         [("f01", True), ("f03", True), ("f04", False), ("f05", True), ("f06", True)])

    def test_explain(self):
        self.write("drafts/s.md", "降噪關閉時最長 10 小時。\n音量 50%。")
        out = self.gpk("lint", "--draft", "s", "--explain")
        for piece in ("f02：「降噪關閉時最長 10 小時。」", "c1（關鍵）「關閉降噪」：同句，以「降噪關閉」認出", "在別段，以「音量 50%」認出", "f01：沒有出現"):
            self.assertIn(piece, out)

    def test_strict(self):
        self.gpk("lint", "--draft", "bound", "--strict")
        self.gpk("lint", "--draft", "direct")
        self.gpk("lint", "--draft", "direct", "--strict", expect=1)
        self.gpk("lint", "--draft", "../facts", expect=2)
        self.gpk("lint", "--draft", "missing", expect=2)


if __name__ == "__main__":
    unittest.main()
