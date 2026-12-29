import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import SCRIPTS, RunCase, facts, fixture
from gpk import diagnose


def by_kind(result):
    found = {}
    for issue in result["issues"]:
        found.setdefault(issue["kind"], []).append(issue)
    return found


class Diagnose(unittest.TestCase):
    def test_issues(self):
        result = diagnose.diagnose(fixture("snapshot.json"), facts())
        found = by_kind(result)
        self.assertEqual({i["fact"] for i in found["split_condition"]}, {"f01", "f02", "f03"})
        self.assertEqual([(m["text"], m["block_id"]) for m in found["split_condition"][2]["missing"]],
                         [("20W 充電器", "b0011")])
        self.assertEqual(found["ambiguous_number"][0]["facts"], ["f01", "f02"])
        self.assertEqual({i["fact"] for i in found["qualifier_risk"]}, {"f01", "f02"})
        self.assertEqual(found["bare_marker"][0]["marker"], "9")
        self.assertEqual(len(found["gap"]), 1)
        self.assertNotIn("footnote_only", found)
        self.assertEqual(result["chunks"]["main"]["whole"]["num"], 1)
        self.assertEqual(result["chunks"]["main_plus_notes"]["whole"]["num"], 4)

    def test_issue_shape_and_order(self):
        issues = diagnose.diagnose(fixture("snapshot.json"), facts())["issues"]
        self.assertEqual([i["id"] for i in issues], [f"i{n:02d}" for n in range(1, len(issues) + 1)])
        ranks = [diagnose.SEVERITIES.index(i["severity"]) for i in issues]
        self.assertEqual(ranks, sorted(ranks))
        for issue in issues:
            self.assertLessEqual({"kind", "fact", "where", "detail", "suggestion"}, set(issue))
            self.assertLessEqual({"block_id", "sentence"}, set(issue["where"]))

    def noted(self, headline):
        """數值與條件都在註腳同一句，主文只有一句標語。"""
        snapshot, data = fixture("snapshot.json"), facts()
        snapshot["blocks"][2].update(text=headline, refs=[])
        for fact, quote in zip(data["facts"][:2], ("開啟降噪時最長 8 小時", "關閉降噪時最長 10 小時"), strict=True):
            fact["source"] = {"block_id": "b0010", "quote": quote}
        return snapshot, data

    def test_source_in_note_but_headline_in_main(self):
        found = by_kind(diagnose.diagnose(*self.noted("10 小時超長播放*")))
        split = next(i for i in found["split_condition"] if i["fact"] == "f02")
        self.assertEqual((split["severity"], split["where"]["block_id"], split["where"]["sentence"]),
                         ("high", "b0003", "10 小時超長播放*"))
        self.assertEqual([m["block_id"] for m in split["missing"]], ["b0010"])
        self.assertEqual([i["fact"] for i in found["footnote_only"]], ["f01"])
        self.assertIn(("f02", "*"), {(i["fact"], i["marker"]) for i in found["bare_marker"]})
        self.assertIn("f02", {i["fact"] for i in found["qualifier_risk"]})

    def test_mentions_and_resolved_marker(self):
        snapshot, data = self.noted("關閉降噪時最長 10 小時*")
        snapshot["footnotes"].append({"marker": "*", "block_id": "b0010", "scope": "b0002"})
        data["facts"][1]["mentions"] = [{"block_id": "b0003", "quote": "10 小時*"}]
        result = diagnose.diagnose(snapshot, data)
        self.assertEqual([i for i in result["issues"] if i["fact"] == "f02"], [])
        self.assertEqual(result["facts"][1]["occurrences"][0]["found_by"], "mention")
        snapshot["footnotes"].append({"marker": "*", "block_id": "b0011", "scope": "b0002"})
        self.assertNotIn("*", [i.get("marker") for i in diagnose.diagnose(snapshot, data)["issues"]])  # 有候選已在範圍內
        snapshot["footnotes"][-2:] = [{"marker": "*", "block_id": b, "scope": "b0002"} for b in ("b0001", "b0002")]
        found = by_kind(diagnose.diagnose(snapshot, data))
        self.assertIn("2 個候選", next(i for i in found["bare_marker"] if i["marker"] == "*")["detail"])

    def test_gap_suggestion(self):
        gap = by_kind(diagnose.diagnose(fixture("snapshot.json"), facts()))["gap"][0]
        self.assertEqual(gap["suggestion"], "原廠資料本身有矛盾或缺依據。交付稿只能照原文保留並在修改紀錄標出，或不寫；不要自行挑選或補充。")

    def test_same_value_twice(self):
        data = facts()
        data["facts"].append({**data["facts"][5], "id": "f07", "attribute": "電池保固"})
        result = diagnose.diagnose(fixture("snapshot.json"), data)
        self.assertIn(["f06", "f07"], [i["facts"] for i in by_kind(result)["ambiguous_number"]])

    def markers(self, snapshot, data=None):
        return [(i["kind"], i["marker"]) for i in diagnose.diagnose(snapshot, data or facts())["issues"] if "marker" in i]

    def test_unresolved_footnote_points_to_notes(self):
        snapshot = fixture("snapshot.json")
        snapshot["blocks"][6]["text"] = "詳見說明頁*。"
        found = by_kind(diagnose.diagnose(snapshot, facts()))["unresolved_footnote"]
        self.assertIn("ledger init --add-notes", found[0]["suggestion"])

    def test_marker_reported_once_per_block(self):
        snapshot = fixture("snapshot.json")
        snapshot["blocks"][3].update(text="充電 10 分鐘，可聽 2 小時。另有 10 分鐘模式。", refs=["7", "8"])
        issues = [i for i in diagnose.diagnose(snapshot, facts())["issues"] if i["where"]["block_id"] == "b0004" and "marker" in i]
        self.assertEqual([i["marker"] for i in issues], ["7", "8"])
        self.assertEqual(issues[0]["where"]["sentence"], "充電 10 分鐘，可聽 2 小時。 ／ 另有 10 分鐘模式。")

    def test_same_note_twice_and_inline_note(self):
        snapshot = fixture("snapshot.json")
        for block_id in ("b0020", "b0021"):
            snapshot["blocks"].append({**snapshot["blocks"][-1], "id": block_id, "text": "9. 需先註冊。"})
            snapshot["footnotes"].append({"marker": "9", "block_id": block_id, "scope": None})
        self.assertEqual(self.markers(snapshot), [])
        snapshot = fixture("snapshot.json")
        snapshot["blocks"][6]["text"] = "保固 1 年，詳見第 3 頁。 9. 需先註冊。"
        self.assertEqual(self.markers(snapshot), [])
        snapshot["blocks"][6].update(text="保固 1 年*，詳見第 3 頁*。", refs=[])
        self.assertEqual(self.markers(snapshot), [("bare_marker", "*")])
        snapshot["blocks"][6].update(text="保固 1 年*，詳見第 3 頁。*需先註冊。")
        self.assertEqual(self.markers(snapshot), [])

    def test_shorthand_mention_is_an_occurrence(self):
        snapshot, data = self.noted("10K 大電量")
        data["facts"][1].update(value="10,000", unit="mAh", source={"block_id": "b0011", "quote": "10,000 mAh"},
                                mentions=[{"block_id": "b0003", "quote": "10K", "shorthand": True}])
        snapshot["blocks"][-1]["text"] = "2. 使用示範牌 20W 充電器測得，容量 10,000 mAh。"
        result = diagnose.diagnose(snapshot, data)
        self.assertEqual([(o["block_id"], o["found_by"]) for o in result["facts"][1]["occurrences"]], [("b0003", "mention")])
        self.assertNotIn("f02", [i["fact"] for i in by_kind(result).get("footnote_only", [])])

    def test_condition_known_only_by_quote(self):
        data = facts()
        data["facts"][4]["conditions"][0].update(text="只算一隻耳機", quote="（單耳）")
        result = diagnose.diagnose(fixture("snapshot.json"), data)
        self.assertNotIn("f05", [i["fact"] for i in by_kind(result)["split_condition"]])
        self.assertNotIn("f05", result["chunks"]["main"]["sentence"]["incomplete"])

    def test_supplementary_blocks_are_not_main(self):
        snapshot, data = fixture("snapshot.json"), facts()
        data["scope"]["note_block_ids"] = ["b0006"]
        result = diagnose.diagnose(snapshot, data)
        self.assertEqual([i["fact"] for i in by_kind(result)["footnote_only"]], ["f05"])
        self.assertEqual(result["chunks"]["main"]["whole"]["num"], 0)
        self.assertEqual(result["chunks"]["main_plus_notes"]["whole"]["num"], 4)

    def test_value_twice_in_a_sentence_and_label(self):
        snapshot, data = fixture("snapshot.json"), facts()
        snapshot["blocks"][3]["text"] = "充電 10 分鐘，可聽 2 小時+2 小時。"
        result = diagnose.diagnose(snapshot, data)
        self.assertEqual(len(result["facts"][2]["occurrences"]), 1)
        self.assertEqual(diagnose.to_markdown(result).count("2 小時+2 小時。 |"), 2)  # 問題清單一列、出現處一列
        self.assertEqual(diagnose.label(data["facts"][2]), "耳機 快充 2 小時")
        self.assertEqual(diagnose.label({**data["facts"][2], "subject": ""}), "快充 2 小時")

    def test_repeated_sentence_is_one_issue(self):
        snapshot, data = self.noted("10 小時超長播放")
        snapshot["blocks"][4].update(text="10 小時超長播放")
        data["facts"].pop(3)
        found = by_kind(diagnose.diagnose(snapshot, data))
        split = [i for i in found["split_condition"] if i["fact"] == "f02"]
        self.assertEqual([i["where"]["also_in"] for i in split], [["b0005"]])


class Pipeline(RunCase):
    def test_all_commands(self):
        self.gpk("ledger", "check")
        self.gpk("diagnose")
        self.gpk("probes", "check")
        for name in ("original", "direct", "bound"):
            self.gpk("lint", "--draft", name)
        self.gpk("verify", "--drafts", "original,direct,bound")
        self.gpk("report", "--final", "bound", "--baseline", "direct")
        log = self.read("run.json")
        self.assertEqual([r["status"] for r in log], [0] * 8)
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{64}", h) for r in log for h in r["outputs"].values()))
        markdown = (self.run_dir / "report.md").read_text(encoding="utf-8")
        titles = ["本次結果摘要", "可直接複製的優化文案", "修改前後對照", "逐項修改原因", "事實與來源證據", "發現的問題與未解決缺口", "驗證結果", "執行紀錄"]
        self.assertEqual(re.findall(r"^## (.+)$", re.sub(r"(?s)~~~markdown.*?~~~", "", markdown), re.M), titles)
        self.assertIn((self.run_dir / "drafts/bound.md").read_text(encoding="utf-8").strip(), markdown)
        self.assertIn("未能核對", markdown)
        self.assertIn("判讀模型：未執行", markdown)
        self.assertEqual([c["verified"] for c in self.read("report.json")["changes"]], [True, False])

    def test_report_tables(self):
        self.gpk("diagnose")
        self.gpk("lint", "--draft", "original", "--with-notes")
        self.gpk("verify", "--drafts", "original,direct,bound")
        summary = self.read("verify/summary.json")["drafts"]
        self.assertEqual(set(summary), {"original", "original+notes", "direct", "bound"})
        self.assertEqual(summary["original"]["chunks"]["whole"]["pairs"]["num"], 0)
        self.assertEqual(summary["original+notes"]["chunks"]["whole"]["pairs"]["num"], 2)
        self.gpk("report", "--final", "bound", "--baseline", "direct")
        data = self.read("report.json")
        row = next(r for r in data["comparison"] if r["fact"] == "f02")
        self.assertEqual({n: d["bound"] for n, d in row["drafts"].items()},
                         {"original": False, "direct": False, "bound": True})
        self.assertEqual(row["drafts"]["original"]["missing"], [{"text": "關閉降噪", "position": "absent"}])
        self.assertTrue(row["issues"])
        markdown = (self.run_dir / "report.md").read_text(encoding="utf-8")
        opening = markdown[:markdown.index("## 可直接複製")]
        for piece in ("9 個區塊", "註腳 2 則", "6 筆事實、5 個關鍵條件", "原稿（正文加註腳）", "單句成對可答", "固定 80 字元成對可答",
                      "| 判讀模型 | 未執行"):
            self.assertIn(piece, opening)
        self.assertIn("| 事實 | 原稿正文的句子 | 原稿該句缺的關鍵條件 | 對照稿的句子 | 對照稿綁定 | 交付稿的句子 | 交付稿綁定 | 診斷問題 |",
                      markdown)

    def test_each_file_runs_alone(self):
        for name in ("text", "ledger"):
            done = subprocess.run([sys.executable, str(Path(__file__).with_name(f"test_{name}.py"))],
                                  check=False, capture_output=True, cwd=self.run_dir)
            self.assertEqual(done.returncode, 0, done.stderr[-500:])

    def test_added_and_removed_sentences(self):
        self.gpk("diagnose")
        self.write("drafts/bound.changes.json", [
            {"fact": "f01", "before": "", "after": "開啟降噪時，單次播放最長 8 小時。", "why": "補"},
            {"before": "支援無線充電。", "after": "", "why": "刪"}, {"before": "", "after": "", "why": "空"},
            {"before": "", "after": "不在稿件", "why": "錯"}])
        self.gpk("report", "--final", "bound")
        self.assertEqual([c["verified"] for c in self.read("report.json")["changes"]], [True, True, False, False])
        markdown = (self.run_dir / "report.md").read_text(encoding="utf-8")
        self.assertIn("（新增）", markdown)
        self.assertIn("（刪除）", markdown)

    def test_report_without_data_says_not_run(self):
        self.gpk("ledger", "init", "--force", "--blocks", "b0003")  # 只為了產生原稿
        self.write("facts.json", facts())
        (self.run_dir / "drafts/bound.changes.json").unlink()
        self.gpk("report", "--final", "bound")
        for name in ("report.md", "report.html"):
            body = (self.run_dir / name).read_text(encoding="utf-8")
            self.assertGreaterEqual(body.count("未執行"), 6, name)

    def test_report_discloses_manual_maps(self):
        self.write("maps/direct.json", {"facts": {"f02": {"value": "10 小時", "conditions": {"c1": "單次播放"}},
                                                  "f01": {"value": "8 小時"}}})
        self.gpk("diagnose")
        self.gpk("lint", "--draft", "direct", "--limit", "300")
        self.gpk("lint", "--draft", "bound")
        self.gpk("report", "--final", "bound", "--baseline", "direct")
        none = {"fact_count": 0, "condition_count": 0, "facts": [], "conditions": []}
        self.assertEqual(self.read("report.json")["manual_maps"], {
            "original": none, "bound": none,
            "direct": {"fact_count": 2, "condition_count": 1, "facts": ["f01", "f02"], "conditions": ["f02.c1"]}})
        markdown = (self.run_dir / "report.md").read_text(encoding="utf-8")
        section = markdown[markdown.index("## 驗證結果"):]
        for piece in ("不是程式自動比對出來的，稿件文字沒有因此更動", "| 原稿（正文） | 0 | 0 | 無 |",
                      "| 對照稿（direct） | 2 | 1 | f01、f02、f02.c1 |", "| 交付稿（bound） | 0 | 0 | 無 |",
                      "原稿（正文） 未執行、對照稿（direct） 300 字元、交付稿（bound） 未設定"):
            self.assertIn(piece, section)
        self.assertIn("人工指認：", (self.run_dir / "report.html").read_text(encoding="utf-8"))
        # 扁平寫法與原稿的指認也要列出
        self.write("maps/original.json", {"f01": (self.run_dir / "drafts/original.md").read_text(encoding="utf-8")[:4]})
        self.write("maps/direct.json", {})
        self.gpk("report", "--final", "bound", "--baseline", "direct")
        maps = self.read("report.json")["manual_maps"]
        self.assertEqual((maps["original"]["facts"], maps["direct"]), (["f01"], none))

    def test_html_is_offline_and_escaped(self):
        self.gpk("diagnose")
        self.write("drafts/bound.md", "<script>alert(1)</script> 關閉降噪最長 10 小時\n")
        self.gpk("report", "--final", "bound", "--baseline", "direct")
        page = (self.run_dir / "report.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>alert", page)
        self.assertNotRegex(page, r"(src|href)=|@import|url\(")
        self.assertEqual(page.count('<article class="box">'), 3)

    def test_report_invalidates_verification_when_questions_change_or_disappear(self):
        self.gpk("diagnose")
        self.gpk("verify", "--drafts", "original,direct,bound")
        args = ("report", "--final", "bound", "--baseline", "direct")
        self.gpk(*args)
        self.assertFalse(self.read("report.json")["verify"]["stale"])
        questions = self.read("probes.json")
        questions["probes"] = questions["probes"][2:]
        self.write("probes.json", questions)
        self.gpk("probes", "check")
        for missing in (False, True):
            if missing:
                (self.run_dir / "probes.json").unlink()
            self.assertIn("已過期", self.gpk(*args))
            self.assertTrue(self.read("report.json")["verify"]["stale"])
            for ext in ("html", "md"):
                self.assertIn("已過期", (self.run_dir / f"report.{ext}").read_text(encoding="utf-8"))

    def test_report_follows_manual_evidence_and_source_snapshot(self):
        self.gpk("diagnose")
        self.gpk("lint", "--draft", "bound")
        self.gpk("verify", "--drafts", "original,direct,bound")
        args = ("report", "--final", "bound", "--baseline", "direct")
        self.write("maps/bound.json", {"f01": "最長 8 小時"})
        self.gpk(*args)
        result = self.read("report.json")
        self.assertTrue(result["verify"]["stale"])
        self.assertTrue(result["lint"]["bound"]["stale"])
        self.assertFalse(result["diagnosis_stale"])
        self.gpk("verify", "--drafts", "original,direct,bound")
        self.gpk(*args)
        self.assertFalse(self.read("report.json")["verify"]["stale"])
        (self.run_dir / "maps/bound.json").unlink()
        self.write("snapshot.json", {**self.read("snapshot.json"), "title": "changed"})
        self.gpk(*args)
        result = self.read("report.json")
        self.assertTrue(result["diagnosis_stale"])
        self.assertTrue(result["verify"]["stale"])
        self.assertTrue(result["lint"]["bound"]["stale"])

    def test_stale_lint_is_reported(self):
        self.gpk("diagnose")
        self.gpk("lint", "--draft", "bound")
        self.write("drafts/bound.md", "改過了，10 小時")
        self.assertIn("已過期", self.gpk("report", "--final", "bound"))

    def test_entry_script_json_and_utf8(self):
        env = {**os.environ, "PYTHONIOENCODING": "cp950", "PYTHONUTF8": "0"}
        done = subprocess.run([sys.executable, str(SCRIPTS / "gpk.py"), "ledger", "check", "--run", str(self.run_dir),
                               "--json"], check=False, capture_output=True, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(json.loads(done.stdout.decode("utf-8"))["ok"])

    def test_unchecked_ledger_blocks_later_steps(self):
        data = facts()
        data["facts"][0]["value"] = "9"
        self.write("facts.json", data)
        for command in (["diagnose"], ["probes", "check"], ["lint", "--draft", "bound"], ["verify", "--drafts", "bound"]):
            self.assertIn("ledger check", self.gpk(*command, expect=1))


if __name__ == "__main__":
    unittest.main()
