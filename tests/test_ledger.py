import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import SCRIPTS, RunCase, facts, fixture
from gpk import diagnose, ledger, text


def errors_after(change=None, snapshot_change=None):
    data, snapshot = facts(), fixture("snapshot.json")
    if change:
        change(data)
    if snapshot_change:
        snapshot_change(snapshot)
    return ledger.check(snapshot, data)[0]


class Invariants(unittest.TestCase):
    def bad(self, change, where, field):
        found = errors_after(change)
        self.assertIn((where, field), {(e["where"], e["field"]) for e in found}, found)
        self.assertTrue(all(e["reason"] for e in found))

    def test_fixture_passes(self):
        self.assertEqual(errors_after(), [])

    def test_collection_instead_of_id_returns_validation_errors(self):
        edits = [
            lambda d: d["facts"][0].update(id=["f1"]),
            lambda d: d["facts"][0]["source"].update(block_id=["b0001"]),
            lambda d: d["facts"][0]["conditions"][0].update(id={}),
            lambda d: d["facts"][0].update(status=["checked"]),
            lambda d: d["facts"][0].update(group=["same"]),
            lambda d: d["scope"].update(block_ids=[{}]),
        ]
        for change in edits:
            with self.subTest(change=change):
                self.assertTrue(errors_after(change))

    def test_schema(self):
        self.bad(lambda d: d.update(schema="x"), "facts.json", "schema")

    def test_scope(self):
        self.bad(lambda d: d["scope"].update(block_ids=[]), "scope", "block_ids")
        self.bad(lambda d: d["scope"]["block_ids"].append("b9999"), "scope", "block_ids")

    def test_out_of_scope_quote_is_rejected_even_if_verbatim(self):
        self.bad(lambda d: d["scope"]["block_ids"].remove("b0006"), "f05", "source.block_id")

    def test_out_of_scope_number_cannot_be_marked_ignored(self):
        self.bad(lambda d: d["scope"]["block_ids"].remove("b0007"), "ignored_numbers 第 1 筆", "block_id")

    def test_grep_observes_the_same_scope_as_section(self):
        page = fixture("snapshot.json")
        page["blocks"][2]["zone"] = "related"
        self.assertEqual(ledger.select_blocks(page, grep="10 小時"), ["b0010"])
        self.assertEqual(ledger.select_blocks(page, grep="10 小時", all_zones=True), ["b0003", "b0010"])

    def test_references_do_not_auto_add_unrelated_product_cards(self):
        page = fixture("snapshot.json")
        page["blocks"][-1]["zone"] = "related"
        self.assertEqual(ledger.select_blocks(page, blocks="b0004"), ["b0004"])

    def test_no_facts(self):
        self.bad(lambda d: d.update(facts=[]), "facts", "facts")

    def test_source_quote(self):
        self.bad(lambda d: d["facts"][0]["source"].update(quote="單次最長 9 小時"), "f01", "source.quote")
        self.bad(lambda d: d["facts"][0]["source"].update(block_id="b0004"), "f01", "source.quote")
        self.bad(lambda d: d["facts"][0]["source"].update(block_id="nope"), "f01", "source.block_id")

    def test_quote_is_normalized_before_comparison(self):
        self.assertEqual(errors_after(lambda d: d["facts"][0]["source"].update(quote="單次最長８小時")), [])

    def test_a_partial_number_cannot_be_quoted_as_a_different_measurement(self):
        for whole, fragment in (("15 W", "5 W"), ("1.5 kg", "5 kg"), ("1,500 g", "500 g"),
                                ("-20 °C", "20 °C"), ("108 hours", "8 hours"), ("1.5 kg", "1")):
            with self.subTest(whole=whole, fragment=fragment):
                self.assertFalse(ledger.locate(f"Spec {whole}.", fragment))
                self.assertTrue(ledger.locate(f"Spec {whole}.", whole))
        self.assertTrue(ledger.locate("Footnote¹", "¹"))

    def test_condition_quote(self):
        self.bad(lambda d: d["facts"][0]["conditions"][0].update(quote="不存在"), "f01.c1", "quote")

    def test_value_in_quote(self):
        self.bad(lambda d: d["facts"][0].update(value="9"), "f01", "source.quote")
        self.bad(lambda d: d["facts"][0].update(unit="分鐘"), "f01", "source.quote")
        self.assertEqual(errors_after(lambda d: d["facts"][0].update(unit="hr")), [])

    def test_table_header_unit(self):
        self.assertTrue(ledger.value_in("續航（小時） | 7", "7", "小時"))
        self.assertFalse(ledger.value_in("續航 | 7", "7", "小時"))

    def test_duplicate_ids(self):
        self.bad(lambda d: d["facts"][1].update(id="f01"), "f01", "id")
        self.bad(lambda d: d["facts"][0]["conditions"][1].update(id="c1"), "f01.c1", "id")

    def test_group_needs_distinguishing_critical(self):
        def change(d):
            for f in d["facts"][:2]:
                f["conditions"][0]["critical"] = False
        self.bad(change, "f01、f02", "group")

    def test_number_coverage(self):
        self.bad(lambda d: d.update(ignored_numbers=[]), "b0007", "scope")

    def test_repeated_number_is_a_reminder(self):
        def repeat(s):
            s["blocks"][1]["text"] = "10 小時續航"
            s["blocks"][2]["text"] += "充電 10 分鐘。"
        data, snapshot = facts(), fixture("snapshot.json")
        data["scope"]["block_ids"].append("b0002")
        repeat(snapshot)
        errors, warnings = ledger.check(snapshot, data)
        self.assertEqual(errors, [])
        found = {w["where"]: w["reason"] for w in warnings}
        self.assertIn("f02", found["b0002"])  # 與事實同值
        self.assertIn("f03", found["b0003"])  # 出現在條件引文內
        data["facts"].append({**data["facts"][1], "id": "f08", "group": ""})
        self.assertIn("f02、f08", " ".join(ledger.reasons(ledger.check(snapshot, data)[1])))
        data["facts"].pop()
        data["facts"][1]["mentions"] = [{"block_id": "b0002", "quote": "10 小時續航"}]
        self.assertEqual({w["where"] for w in ledger.check(snapshot, data)[1]}, {"b0003"})
        snapshot["blocks"][1]["text"] = "11 小時續航"
        data["facts"][1]["mentions"] = []
        self.assertEqual([e["where"] for e in ledger.check(snapshot, data)[0]], ["b0002"])

    def test_mentions_are_verified(self):
        self.bad(lambda d: d["facts"][0].update(mentions=[{"block_id": "b0003", "quote": "不存在"}]), "f01", "mentions[0].quote")
        self.bad(lambda d: d["facts"][0].update(mentions=[{"block_id": "b0003", "quote": "播放時間"}]), "f01", "mentions[0].quote")
        self.bad(lambda d: d["facts"][0].update(mentions="b0003"), "f01", "mentions")

    def test_mention_index_starts_at_zero(self):
        def change(d):
            quote = d["facts"][0]["source"]
            d["facts"][0]["mentions"] = [dict(quote), {"block_id": "b0003", "quote": "不存在"}]
        self.bad(change, "f01", "mentions[1].quote")
        self.assertNotIn("mentions[0].quote", {e["field"] for e in errors_after(change)})
        fact = {"id": "f01", "mentions": [{"block_id": "b1"}, {"block_id": "b2"}]}
        self.assertEqual([row[1:] for row in ledger.citations([fact])][1:],
                         [("mentions[0].block_id", "b1"), ("mentions[1].block_id", "b2")])

    def test_unit_problem_is_explained(self):
        found = errors_after(lambda d: d["facts"][0].update(unit="分鐘"))
        self.assertIn("單位寫法對不上：帳本寫「分鐘」，引文附近是「8 小時", found[0]["reason"])

    def test_unknown_unit_range_end_and_counters(self):
        self.assertTrue(ledger.value_in("釋放 900 萬 foo/bar", "900", "foo/bar"))
        self.assertTrue(ledger.value_in("每分鐘 30（葉片）", "30", "葉片"))
        self.assertFalse(ledger.value_in("30 組，另外附贈一整套可以更換的葉片", "30", "葉片"))
        self.assertTrue(ledger.value_in("噪音 16-53 dB", "53", "dB"))
        self.assertTrue(ledger.value_in("噪音 16-53 dB", "16-53", "dB"))
        self.assertFalse(ledger.value_in("噪音 16-53 dB", "40", "dB"))
        self.assertTrue(ledger.value_in("可連 150個", "150", "台"))
        self.assertTrue(ledger.value_in("2× 2.5 Gbps", "2", ""))
        self.assertTrue(ledger.value_in("雙裝置連線", "2", "裝置"))
        self.assertTrue(ledger.value_in("2.5G 網路", "2.5", "G"))

    def test_count_facts(self):
        for unit in ("個", "台", "部", "埠", "孔", "入", "組", "款", "支"):
            for quote in ("2× USB-A", "2 x USB-A", "兩個 USB-A", "雙 USB-A".replace(" ", "介面")):
                self.assertTrue(ledger.value_in(quote, "2", unit), (quote, unit))
        self.assertFalse(ledger.value_in("雙介面", "3", "埠"))
        self.assertFalse(ledger.value_in("雙介面", "2", "小時"))

    def test_mention_with_one_end_of_a_range(self):
        def change(quote):
            def apply(d):
                d["facts"][5].update(value="1-12", unit="小時", source={"block_id": "b0010", "quote": "1-12 小時"},
                                     mentions=[{"block_id": "b0005", "quote": quote}])
            return apply

        def snap(s):
            s["blocks"][4]["text"] += "定時12小時。"
            s["blocks"][7]["text"] += "定時 1-12 小時。"
            s["blocks"][6]["text"] = "第 3 頁"
        self.assertEqual(errors_after(change("定時12小時"), snap), [])
        self.assertIn("mentions[0].quote", {e["field"] for e in errors_after(change("無線充電"), snap)})
        data, snapshot = facts(), fixture("snapshot.json")
        change("定時12小時")(data)
        snap(snapshot)
        entry = diagnose.diagnose(snapshot, data)["facts"][5]
        self.assertEqual([(o["block_id"], o["found_by"]) for o in entry["occurrences"]], [("b0005", "mention")])

    def test_unit_from_row_header(self):
        row = "風量(m3/小時) | 強 696 | 中 500"
        noise = "運轉音量 (dB): 16-53"
        cases = [(row, "強 696", "696", u) for u in ("m3/小時", "m3/h", "m³/hr", "㎥/時")]
        cases += [(row, row, "500", "m3/h")]
        cases += [(noise, q, v, "dB") for q in (noise, "16-53") for v in ("16", "53", "16-53")]
        for block, quote, value, unit in cases:
            with self.subTest(quote=quote, value=value, unit=unit):
                data, snapshot = facts(), fixture("snapshot.json")
                snapshot["blocks"][5]["text"] = block
                data["facts"][4] = {**data["facts"][4], "value": value, "unit": unit, "conditions": [],
                                    "source": {"block_id": "b0006", "quote": quote}}
                errors, warnings = ledger.check(snapshot, data)
                self.assertEqual([e for e in errors if e["where"] == "f05"], [])
                self.assertTrue([w for w in warnings if w["where"] == "f05" and "單位取自欄名" in w["reason"]])
                data["facts"][4]["unit"] = "kg"
                self.assertIn("f05", {e["where"] for e in ledger.check(snapshot, data)[0]})

    def test_adjacent_unit_has_no_reminder(self):
        self.assertEqual([w for w in ledger.check(fixture("snapshot.json"), facts())[1] if "欄名" in w["reason"]], [])

    def test_shorthand_mention(self):
        def change(d, **extra):
            d["facts"][5]["mentions"] = [{"block_id": "b0005", "quote": "無線充電", **extra}]
        self.bad(change, "f06", "mentions[0].quote")
        self.assertEqual(errors_after(lambda d: change(d, shorthand=True)), [])
        self.bad(lambda d: d["facts"][5].update(mentions=[{"block_id": "b0005", "quote": "沒有", "shorthand": True}]),
                 "f06", "mentions[0].quote")

    def test_loose_shorthand_is_a_reminder(self):
        def change(s):
            s["blocks"][4]["text"] += "10K 電量。"
        self.assertEqual(errors_after(None, change), [])
        snapshot = fixture("snapshot.json")
        change(snapshot)
        self.assertIn("shorthand", ledger.reasons(ledger.check(snapshot, facts())[1])[0])

    def test_raw_can_be_copied_into_ignored(self):
        passage = "面積 5² 與 4369mm²、2× 2.5 Gbps、NT$1,990、-20℃、**7** 小時"
        for number in text.numeric_expressions(passage):
            self.assertIn(number.raw, passage)
            self.assertTrue(ledger.locate(passage, number.raw), number.raw)
        self.assertTrue(ledger.locate("上標²", "²"))

    def test_wording_reminders(self):
        def warnings(change):
            data = facts()
            change(data)
            return " ".join(ledger.reasons(ledger.check(fixture("snapshot.json"), data)[1]))
        self.assertIn("只有一個字", warnings(lambda d: d["facts"][0]["conditions"][0].update(aliases=["強"])))
        self.assertIn("都不在自己的 quote", warnings(lambda d: d["facts"][0]["conditions"][0].update(text="有開消噪", aliases=[])))
        self.assertIn("互相包含", warnings(lambda d: d["facts"][0]["conditions"][0].update(aliases=["降噪"])))
        self.assertEqual(warnings(lambda _: None), "")

    def test_ignored_needs_reason_and_text(self):
        self.bad(lambda d: d["ignored_numbers"][0].update(reason=""), "ignored_numbers 第 1 筆", "reason")
        self.bad(lambda d: d["ignored_numbers"][0].update(text="第 5 頁"), "ignored_numbers 第 1 筆", "quote")

    def test_enums(self):
        self.bad(lambda d: d["facts"][0].update(status="ok"), "f01", "status")
        self.bad(lambda d: d["facts"][0]["conditions"][0].update(kind="x"), "f01.c1", "kind")
        self.bad(lambda d: d["gaps"][0].update(kind="x"), "gaps 第 1 筆", "kind")

    def test_underscore_fields_are_ignored(self):
        self.assertEqual(errors_after(lambda d: d.update(_todo_numbers=[1])), [])


class Commands(RunCase):
    def test_check_exit_codes(self):
        self.gpk("ledger", "check")
        data = facts()
        data["facts"][0]["value"] = "9"
        self.write("facts.json", data)
        self.assertIn("f01", self.gpk("ledger", "check", expect=1))
        self.assertEqual([r["status"] for r in self.read("run.json")], [0, 1])
        self.write("facts.json", "{")
        self.gpk("ledger", "check", expect=2)

    def test_init_selects_section_with_notes(self):
        self.gpk("ledger", "init", expect=2)  # 不覆寫既有帳本
        (self.run_dir / "facts.json").unlink()
        self.gpk("ledger", "init", "--section", "b0002")
        data = self.read("facts.json")
        self.assertIn("b0010", data["scope"]["block_ids"])
        self.assertNotIn("b0001", data["scope"]["block_ids"])
        self.assertIn(("20", "W"), {(n["value"], n["unit"]) for n in data["_todo_numbers"]})
        original = (self.run_dir / "drafts/original.md").read_text(encoding="utf-8")
        self.assertIn("單次最長 8 小時或 10 小時", original)
        self.assertNotIn("20W", original)
        self.assertIn("20W", (self.run_dir / "drafts/original.notes.md").read_text(encoding="utf-8"))

    def test_init_by_grep_and_blocks(self):
        self.gpk("ledger", "init", "--grep", "防潑水", "--force")
        self.assertEqual(self.read("facts.json")["scope"]["block_ids"], ["b0005"])
        self.gpk("ledger", "init", "--blocks", "b0006,b0005", "--force")
        self.assertEqual(self.read("facts.json")["scope"]["block_ids"], ["b0005", "b0006"])
        self.gpk("ledger", "init", "--blocks", "zzz", "--force", expect=2)


class InitScope(RunCase):
    def prepare(self, change):
        snapshot = self.read("snapshot.json")
        change(snapshot, {b["id"]: b for b in snapshot["blocks"]})
        self.write("snapshot.json", snapshot)

    def test_note_scope_prefers_own_section(self):
        def change(s, _blocks):
            s["footnotes"] = [{"marker": "1", "block_id": "b0010", "scope": "b0002"},
                              {"marker": "1", "block_id": "b0011", "scope": "b0001"}]
        self.prepare(change)
        self.gpk("ledger", "init", "--blocks", "b0003", "--force")
        self.assertEqual(self.read("facts.json")["scope"]["block_ids"], ["b0003", "b0010"])
        self.assertEqual(self.read("facts.json")["_footnote_candidates"], [])

    def test_unclear_notes_become_candidates(self):
        def change(s, b):
            s["footnotes"].append({"marker": "1", "block_id": "b0011", "scope": None})
            b["b0005"]["text"] += "*"
            b["b0011"]["text"] = "* " + b["b0011"]["text"]
        self.prepare(change)
        out = self.gpk("ledger", "init", "--blocks", "b0003,b0005", "--force")
        self.assertIn("--blocks", out)
        self.assertIn("ledger init --add-notes 區塊id", out)
        self.assertNotIn("--add 區塊id", out)
        data = self.read("facts.json")
        self.assertEqual(data["scope"]["block_ids"], ["b0003", "b0005"])
        found = {(c["for_block"], c["marker"], c["block_id"]) for c in data["_footnote_candidates"]}
        self.assertEqual(found, {("b0003", "1", "b0010"), ("b0003", "1", "b0011"), ("b0005", "*", "b0011")})

    def test_add_keeps_facts(self):
        data = facts()
        data["scope"]["block_ids"] = ["b0003", "b0004", "b0005", "b0006", "b0010", "b0011"]
        self.write("facts.json", data)
        self.gpk("ledger", "init", "--add", "b0007")
        after = self.read("facts.json")
        self.assertEqual(after["facts"], data["facts"])
        self.assertIn("b0007", after["scope"]["block_ids"])
        self.assertIn("保固 1 年", (self.run_dir / "drafts/original.md").read_text(encoding="utf-8"))
        self.gpk("ledger", "init", "--add", "b9999", expect=2)
        self.gpk("ledger", "init", "--add", "b0007", "--grep", "x", expect=2)

    def edit(self, *argv, expect=0):
        before = self.read("facts.json")
        out = self.gpk("ledger", "init", *argv, expect=expect)
        after = self.read("facts.json")
        for key in ("facts", "ignored_numbers", "gaps"):
            self.assertEqual(before[key], after[key])
        return out, after

    def texts(self):
        return [(self.run_dir / "drafts" / n).read_text(encoding="utf-8") for n in ("original.md", "original.notes.md")]

    def test_notes_and_main_switch(self):
        out, data = self.edit("--as-notes", "b0006")
        main, notes = self.texts()
        self.assertNotIn("5.2 g", main)
        self.assertIn("5.2 g", notes)
        self.assertEqual(data["scope"]["note_block_ids"], ["b0006"])
        self.assertEqual(data["scope"]["main_chars"], len(main.strip()))
        self.assertIn(f"已重寫 original.md（主文 {len(main.strip())} 字元，不含空白 {len(''.join(main.split()))} 字元", out)
        self.assertIn(f"已重寫 original.notes.md（註腳與補充資料 {len(notes.strip())} 字元", out)
        self.gpk("ledger", "check")
        self.gpk("lint", "--draft", "original", "--with-notes")
        found = self.read("lint/original.json")
        self.assertEqual(found["metrics"]["length_chars"], data["scope"]["main_chars"])
        self.assertEqual([m["fact_retention"]["num"] for m in (found["metrics"], found["with_notes"]["metrics"])], [5, 6])
        out, data = self.edit("--as-main", "b0006")
        self.assertIn("5.2 g", self.texts()[0])
        self.assertEqual(data["scope"]["note_block_ids"], [])
        self.assertIn("已依目前範圍重新產生 original.md 與 original.notes.md", out)
        self.assertNotIn("覆寫", out)
        self.edit("--as-main", "b0010", expect=2)  # 快照判定的註腳
        self.edit("--as-notes", "b0002", expect=2)  # 不在範圍內
        self.edit("--as-notes", "b0006", "--add", "b0002", expect=2)

    def test_add_notes(self):
        _, data = self.edit("--add-notes", "b0002")
        self.assertIn("b0002", data["scope"]["block_ids"])
        self.assertEqual(data["scope"]["note_block_ids"], ["b0002"])
        self.assertTrue(self.texts()[1].startswith("續航"))

    def test_remove(self):
        self.edit("--add", "b0002")
        _, data = self.edit("--remove", "b0002")
        self.assertNotIn("b0002", data["scope"]["block_ids"])
        before = (self.run_dir / "facts.json").read_bytes(), self.texts()
        out, _ = self.edit("--remove", "b0011", expect=1)
        self.assertIn("f03.c2", out)
        self.assertEqual(before, ((self.run_dir / "facts.json").read_bytes(), self.texts()))
        self.edit("--remove", "b0011", "--force")
        self.assertIn("f03.c2", self.gpk("ledger", "check", expect=1))
        for argv in (["--add", "b0002"], ["--add-notes", "b0001"], ["--as-notes", "b0006"]):
            _, data = self.edit(*argv)  # b0004 仍有記號指向 b0011，不可自動加回
            self.assertNotIn("b0011", data["scope"]["block_ids"])
            self.assertEqual(data["scope"]["excluded_block_ids"], ["b0011"])
            self.assertNotIn("20W", self.texts()[1])
        _, data = self.edit("--add", "b0011")
        self.assertEqual(data["scope"]["excluded_block_ids"], [])
        self.gpk("ledger", "check")

    def test_note_ids_must_be_in_scope(self):
        data = facts()
        data["scope"]["note_block_ids"] = ["b0002"]
        self.assertIn(("scope", "note_block_ids"),
                      {(e["where"], e["field"]) for e in ledger.check(fixture("snapshot.json"), data)[0]})

    def test_help_covers_common_problems(self):
        done = subprocess.run([sys.executable, str(SCRIPTS / "gpk.py"), "ledger", "check", "--help"], check=True, capture_output=True)
        shown = done.stdout.decode("utf-8")
        for words in ("--add-notes", "distractor", "missing", "16-53", "m³/hr", "shorthand"):
            self.assertIn(words, shown)

    def test_section_skips_other_zones(self):
        self.prepare(lambda _, b: (b["b0005"].update(zone="review"), b["b0006"].update(zone="unknown")))
        self.gpk("ledger", "init", "--section", "b0002", "--force")
        ids = self.read("facts.json")["scope"]["block_ids"]
        self.assertNotIn("b0005", ids)
        self.assertIn("b0006", ids)
        self.gpk("ledger", "init", "--section", "b0002", "--all-zones", "--force")
        self.assertIn("b0005", self.read("facts.json")["scope"]["block_ids"])


if __name__ == "__main__":
    unittest.main()
