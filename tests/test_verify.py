import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import RunCase, facts, fixture
from gpk import bm25, chunk, probes, readers, verify
from gpk.lint import Locator

BOUND = "開啟降噪時最長 8 小時。關閉降噪時最長 10 小時。用 20W 充電器充電 10 分鐘可聽 2 小時。"
PLACEBO = "夜深了，把世界調小聲。關閉降噪，最長 10 小時的陪伴。用 20W 充電器充電 10 分鐘，再聽 2 小時。"
SPLIT = "最長 10 小時。充電可聽 2 小時。條件：關閉降噪；充電 10 分鐘；使用 20W 充電器。"
MISSING = "最長 10 小時。充電可聽 2 小時。"


class Chunks(unittest.TestCase):
    def test_methods(self):
        passage = "甲" * 100 + "。\n\n" + "乙" * 100
        sizes = {m: len(chunk.chunk(passage, m)) for m in chunk.METHODS}
        self.assertEqual(sizes, {"whole": 1, "paragraph": 2, "sentence": 2, "fixed80": 3, "fixed160": 2})
        for method in chunk.METHODS:
            pieces = chunk.chunk(passage, method)
            self.assertEqual(pieces, chunk.chunk(passage, method))
            self.assertTrue(all(passage[p.start:p.end] == p.text for p in pieces))

    def test_bm25(self):
        docs = ["防水等級說明", "關閉降噪播放 10 小時", "開啟降噪播放 8 小時"]
        self.assertEqual(bm25.tokenize("降噪開 5.3h"), ["降噪", "噪開", "5.3h", "5.3"])
        first = bm25.rank("關閉降噪 10 小時", docs)
        self.assertEqual(first[0][0], 1)
        self.assertEqual(first, bm25.rank("關閉降噪 10 小時", docs))
        self.assertEqual([i for i, _ in bm25.rank("xyz", docs)], [0, 1, 2])


class Probes(unittest.TestCase):
    def check(self, change):
        data = fixture("probes.json")
        change(data["probes"])
        return {(e["where"], e["field"]) for e in probes.check(data, facts())[0]}

    def test_malformed_identifiers_are_validation_errors(self):
        for patch in ({"id": []}, {"pair": {}}, {"kind": []}, {"no_reason": []},
                      {"needs": {"fact": ["f1"]}}, {"needs": {"fact": "f01", "conditions": [[]]}}):
            with self.subTest(patch=patch):
                self.assertTrue(self.check(lambda items, edit=patch: items[0].update(edit)))

    def test_rules(self):
        self.assertEqual(self.check(lambda _: None), set())
        self.assertIn(("q01", "pair"), self.check(lambda p: p[1].update(gold="yes")))
        self.assertIn(("q01", "pair"), self.check(lambda p: p.pop(1)))
        self.assertIn(("q03", "needs.fact"), self.check(lambda p: p[4]["needs"].update(fact="f01")))
        self.assertEqual(self.check(lambda p: p[4].update(kind="distractor", needs={"fact": "f02", "conditions": []})), set())
        self.assertIn(("q03", "no_reason"), self.check(lambda p: p[4].update(no_reason="other")))
        self.assertIn(("q02a", "needs.qualifier"), self.check(lambda p: p[2]["needs"].update(qualifier=True)))
        self.assertIn(("q01a", "needs.qualifier"), self.check(lambda p: p[0]["needs"].update(qualifier="是")))
        self.assertEqual(self.check(lambda p: p[4].pop("pair")), set())
        self.assertIn(("q01a", "pair"), self.check(lambda p: p[0].pop("pair")))
        self.assertIn(("q03", "gold"), self.check(lambda p: p[4].update(gold="yes")))
        self.assertIn(("q01a", "needs.fact"), self.check(lambda p: p[0]["needs"].update(fact="f99")))
        self.assertIn(("q01a", "needs.conditions"), self.check(lambda p: p[0]["needs"].update(conditions=["c9"])))
        self.assertIn(("q01a", "id"), self.check(lambda p: p[1].update(id="q01a")))

        def lopsided(p):
            for i in range(6):
                p.append({**copy.deepcopy(p[4]), "id": f"z{i}", "question": f"第 {i} 個沒有資料的問題？"})
        self.assertIn(("probes", "gold"), self.check(lopsided))


    def test_messages_for_qualifier_probes(self):
        def reasons(change):
            data = fixture("probes.json")
            change(data["probes"])
            return " ".join(e["reason"] for e in probes.check(data, facts())[0])

        def unpaired(p):
            p[0].update(kind="max_claim")
            p[0].pop("pair")
        self.assertIn("限定詞題", reasons(unpaired))
        self.assertIn("請改用 needs.conditions", reasons(lambda p: p[2]["needs"].update(qualifier=True)))

    def test_no_reason_reminder(self):
        data = fixture("probes.json")
        self.assertEqual({w["where"] for w in probes.check(data, facts())[1] if w["field"] == "no_reason"},
                         {"q01b", "q02b", "q03"})
        for probe in data["probes"]:
            if probe["gold"] == "no":
                probe["no_reason"] = "contradicted"
        self.assertEqual(probes.check(data, facts()), ([], []))


class Retrieval(unittest.TestCase):
    def pairs(self, draft):
        rows = verify.retrieval(draft, Locator(draft, facts()), fixture("probes.json")["probes"])
        found = verify.summarize_retrieval(rows)
        return {m: c["pairs"]["value"] for m, c in found["chunks"].items()}, found

    def test_four_versions(self):
        self.assertEqual(self.pairs(BOUND)[0]["sentence"], 1)
        self.assertEqual(self.pairs(PLACEBO)[0]["sentence"], 1)
        split = self.pairs(SPLIT)[0]
        self.assertEqual((split["whole"], split["sentence"]), (1, 0))
        self.assertEqual(set(self.pairs(MISSING)[0].values()), {0})

    def test_null_fact_not_in_denominator(self):
        found = self.pairs(BOUND)[1]
        self.assertEqual(found["chunks"]["whole"]["probes"]["den"], 4)
        self.assertEqual(found["chunks"]["whole"]["pairs"]["den"], 2)

    def test_distractor_not_in_denominator(self):
        items = fixture("probes.json")["probes"]
        items[4].update(kind="distractor", needs={"fact": "f02", "conditions": []})
        found = verify.summarize_retrieval(verify.retrieval(BOUND, Locator(BOUND, facts()), items))
        self.assertEqual(found["chunks"]["whole"]["probes"]["den"], 4)
        self.assertEqual(found["bm25"]["paragraph"]["top1"]["probes"]["den"], 4)

    def test_qualifier_needed(self):
        items, data = fixture("probes.json")["probes"], facts()
        for item in items[:2]:
            item["needs"]["qualifier"] = True

        def answerable(draft):
            return verify.retrieval(draft, Locator(draft, data), items)[0]["chunks"]["sentence"]["answerable"]
        self.assertTrue(answerable("關閉降噪最長 10 小時。"))
        self.assertFalse(answerable("關閉降噪 10 小時。最長的一次。"))
        self.assertFalse(answerable("關閉降噪破紀錄 10 小時。"))
        data["facts"][1]["qualifier_aliases"] = ["破紀錄"]
        self.assertTrue(answerable("關閉降噪破紀錄 10 小時。"))

    def test_frozen_modules(self):
        # 外部實驗凍結了切段與檢索的行為，改動前要先確認
        folder = Path(verify.__file__).parent
        self.assertEqual({n: hashlib.sha256((folder / n).read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16]
                          for n in ("chunk.py", "bm25.py")},
                         {"chunk.py": "69bc2e0ab90e8e54", "bm25.py": "009e8438531d9c46"})

    def test_top2_can_combine_passages(self):
        draft = "關閉降噪時的播放說明。\n播放最長 10 小時。"
        row = verify.retrieval(draft, Locator(draft, facts()), fixture("probes.json")["probes"])[0]
        self.assertEqual((row["bm25"]["paragraph"]["top1"], row["bm25"]["paragraph"]["top2"]), (False, True))

    def test_swapped_condition_is_not_evidence(self):
        self.assertEqual(self.pairs("開啟降噪最長 10 小時，關閉降噪最長 8 小時。")[0]["whole"], 0)


class Replies(unittest.TestCase):
    def test_parse(self):
        good = '{"verdict":"yes","quote":"10 小時"}'
        self.assertEqual(verify.parse_reply(good), {"valid": True, "verdict": "yes", "quote": "10 小時", "strict": True})
        self.assertEqual(verify.parse_reply(f"說明\n```json\n{good}\n```"),
                         {"valid": True, "verdict": "yes", "quote": "10 小時", "strict": False})
        for bad in (good + good, '{"verdict":"maybe","quote":""}', "yes", '{"verdict":"yes","verdict":"no","quote":""}'):
            self.assertEqual(verify.parse_reply(bad), {"valid": False, "verdict": None, "quote": "", "strict": False}, bad)

    def test_prompt_is_frozen(self):
        # 既有收據以提示雜湊為鍵，這個值變了就代表提示被改動
        self.assertEqual(hashlib.sha256(verify.build_prompt("甲", "乙").encode()).hexdigest(),
                         "085c0a4833c1c62c8cc05a80345a414c99fcfecc5cd963f15e6aafa59602798d")

    def test_mapping_positional_and_keyword_forms_are_equivalent(self):
        question = fixture("probes.json")["probes"][0]
        positional = verify.view_passages(BOUND, facts(), question, ["whole"], "paragraph", {})
        named = verify.view_passages(BOUND, facts(), question, ["whole"], searched="paragraph", mapping={})
        self.assertEqual(positional, named)

    def test_view_passages(self):
        probe = fixture("probes.json")["probes"][0]
        found = verify.view_passages(BOUND, facts(), probe, ["whole", "sentence", "bm25_1"], searched="sentence")
        self.assertEqual(found, {"whole": BOUND, "sentence": "關閉降噪時最長 10 小時。", "bm25_1": "關閉降噪時最長 10 小時。"})
        with self.assertRaises(readers.GpkError):
            verify.view_passages(BOUND, facts(), probe, "nope")

    def test_blank_passage_rejected_by_every_reader_view(self):
        probe = fixture("probes.json")["probes"][0]
        for view in (*chunk.METHODS, "bm25_1"):
            with self.subTest(view=view), self.assertRaisesRegex(readers.GpkError, "空"):
                verify.view_passages("  \t\n", facts(), probe, [view])

    def test_ask_claude(self):
        with mock.patch("gpk.readers.find_cli", return_value="claude"), \
                mock.patch("gpk.readers._run", return_value=(stream(), "", 0)) as run:
            result = readers.ask_claude("題目", "demo-model", "low", timeout=7)
        self.assertEqual((result["problem"], run.call_args.args[2]), (None, 7))


def stream(reply='{"verdict":"no","quote":""}', rate=None, error=False, model="demo-model", **init):
    key = init.pop("key", "none")
    tools = init.pop("tools", ())
    if init:
        raise TypeError(f"Unexpected fixture fields {list(init)}")
    events = [{"type": "system", "subtype": "init", "tools": list(tools), "mcp_servers": [], "skills": [],
               "apiKeySource": key},
              {"type": "assistant", "message": {"model": model, "content": [{"type": "text", "text": reply}]}},
              {"type": "rate_limit_event", "rate_limit_info": rate or {"status": "allowed", "isUsingOverage": False}},
              {"type": "result", "subtype": "success", "is_error": error, "result": reply, "session_id": "s",
               "usage": {"output_tokens": 5}}]
    return "not json\n" + "\n".join(json.dumps(e, ensure_ascii=False) for e in events)


class Transport(unittest.TestCase):
    def parse(self, code=0, **kw):
        return readers.parse_claude(stream(**kw), code, "demo-model")

    def test_good(self):
        result = self.parse()
        self.assertEqual((result["problem"], result["stop"], result["model"]), (None, False, "demo-model"))
        self.assertEqual(result["reply"], '{"verdict":"no","quote":""}')

    def test_stops(self):
        cases = {"quota": [{"rate": {"status": "allowed", "isUsingOverage": True}}, {"rate": {"status": "rejected"}},
                           {"reply": "You've hit your usage limit", "error": True}],
                 "api_key": [{"key": "ANTHROPIC_API_KEY"}], "isolation": [{"tools": ["Bash"]}],
                 "model": [{"model": "other"}]}
        for problem, inputs in cases.items():
            for kw in inputs:
                result = self.parse(**kw)
                self.assertEqual((result["problem"], result["stop"]), (problem, True), kw)

    def test_long_copy_is_not_a_quota_message(self):
        self.assertIsNone(self.parse(reply="文案" * 200 + "usage limit")["problem"])
        self.assertIsNone(self.parse(reply="重 429 公克")["problem"])

    def test_quota_words_inside_answer_are_fine(self):
        self.assertIsNone(self.parse(reply='{"verdict":"yes","quote":"usage limit 5"}')["problem"])

    def test_transport_failure_can_retry(self):
        result = readers.parse_claude("", None, "demo-model")
        self.assertEqual((result["problem"], result["stop"], result["reply"]), ("transport", False, None))

    def test_warning(self):
        self.assertTrue(self.parse(rate={"status": "allowed_warning"})["warning"])

    def test_codex(self):
        lines = [{"type": "thread.started", "thread_id": "t"},
                 {"type": "item.completed", "item": {"type": "agent_message", "text": "{}"}},
                 {"type": "turn.completed", "usage": {}}]
        out = "\n".join(map(json.dumps, lines))
        self.assertEqual(readers.parse_codex(out, "", 0, "m")["reply"], "{}")
        frame = 'x Received message {"type":"codex.rate_limits","rate_limits":{"primary":{"used_percent":97}}}'
        self.assertTrue(readers.parse_codex(out, frame, 0, "m")["warning"])
        failed = json.dumps({"type": "turn.failed", "error": {"message": "usage limit reached"}})
        self.assertEqual(readers.parse_codex(failed, "", 1, "m")["problem"], "quota")

    def test_env_has_no_keys(self):
        env = readers.clean_env({"PATH": "p", "ANTHROPIC_API_KEY": "k", "OPENAI_API_KEY": "k", "Home": "h"})
        self.assertEqual(env, {"PATH": "p", "Home": "h"})

    def test_missing_cli(self):
        with (mock.patch("gpk.readers.shutil.which", return_value=None),
              self.assertRaisesRegex(readers.GpkError, "找不到 codex CLI")):
            readers.Reader("codex", "m").preflight()


class ReaderRuns(RunCase):
    """以假的 CLI 輸出走完整個判讀流程。"""

    def test_blank_input_fails_before_any_reader_is_created(self):
        self.write("drafts/blank.md", " \n")
        with mock.patch("gpk.verify.Reader") as create:
            self.assertIn("空", self.gpk("verify", "--drafts", "blank", "--reader", "claude", expect=2))
        create.assert_not_called()

    def test_offline_plan_does_not_require_a_reader_installation(self):
        with mock.patch("gpk.readers.find_cli", side_effect=AssertionError("No CLI for a dry run")):
            self.gpk("verify", "--drafts", "bound", "--reader", "claude", "--limit", "0")
        summary = self.read("verify/summary.json")["reader"]
        self.assertEqual(summary["calls"], 0)
        self.assertGreater(summary["unique_prompts"], 0)

    def reader(self, *extra, expect=0, **kw):
        prompts = []

        def fake(command, stdin, timeout, extra_env=None):
            self.assertEqual(command[0], "claude")
            self.assertGreater(timeout, 0)
            self.assertIsNone(extra_env)
            prompts.append(json.loads(stdin)["message"]["content"][0]["text"])
            return kw.get("out") or stream(**kw), "", kw.get("code", 0)

        with mock.patch("gpk.readers.find_cli", return_value="claude"), \
                mock.patch("gpk.readers.claude_preflight"), mock.patch("gpk.readers._run", side_effect=fake):
            self.gpk("verify", "--drafts", "direct,bound", "--reader", "claude", "--model", "demo-model",
                     "--workers", "1", *extra, expect=expect)
        return prompts, self.read("verify/summary.json")["reader"]

    def test_dedupe_resume_and_blind_prompt(self):
        prompts, summary = self.reader()
        self.assertEqual(summary["jobs"], 2 * 4 * 5)
        self.assertEqual(len(prompts), summary["unique_prompts"])
        self.assertLess(len(prompts), summary["jobs"])
        for prompt in prompts:
            for leak in ("bound", "direct", "gold", "f02", "original"):
                self.assertNotIn(leak, prompt)
        self.assertEqual(self.reader()[0], [])  # 收據已存在，不重跑
        cell = summary["scores"]["bound"]["whole"]
        self.assertEqual((cell["yes_correct"]["num"], cell["no_correct"]["num"], cell["pairs_correct"]["num"]), (0, 3, 0))

    def test_stale_receipts_do_not_score_or_trigger_fresh_calls(self):
        self.reader("--limit", "1")
        receipt = next((self.run_dir / "receipts").glob("*/*.json")).relative_to(self.run_dir)
        valid = self.read(receipt)
        for field, wrong in (("prompt_sha256", "wrong"), ("prompt", "other"), ("reader", "codex"),
                             ("requested_model", "other"), ("model", "other"), ("effort", "other"),
                             ("problem", "transport"), ("reply", None)):
            with self.subTest(field=field):
                self.write(receipt, {**valid, field: wrong})
                with mock.patch("gpk.readers.Reader.preflight", side_effect=AssertionError("No fresh calls")):
                    error = self.gpk("verify", "--drafts", "direct,bound", "--reader", "claude",
                                     "--model", "demo-model", expect=2)
                self.assertIn("收據", error)

    def test_a_truncated_quantity_is_not_a_verbatim_quote(self):
        row = {"passage": "Weight 1.5 kg.", "fact": "f1", "gold": "yes"}
        receipt = {"model": "example", "reply": '{"verdict":"yes","quote":"5 kg"}'}
        result = verify.score(row, receipt, None, mock.Mock(facts={}))
        self.assertFalse(result["quote_verbatim"])

    def test_overage_stops_batch(self):
        prompts, summary = self.reader(rate={"status": "allowed", "isUsingOverage": True}, expect=1)
        self.assertEqual(len(prompts), 1)
        receipts = list((self.run_dir / "receipts").glob("*/failed/*.json"))
        self.assertEqual(len(receipts), 1)
        self.assertLess(len(receipts[0].name), 65)
        self.assertEqual(self.read(receipts[0].relative_to(self.run_dir))["prompt_sha256"],
                         hashlib.sha256(prompts[0].encode()).hexdigest())
        self.assertEqual(summary["stopped"]["reason"], "quota")
        cell = summary["scores"]["bound"]["whole"]
        self.assertEqual(cell["correct"]["den"], 0)

    def test_limit_and_warning(self):
        prompts, summary = self.reader("--limit", "3")
        self.assertEqual((len(prompts), summary["stopped"]["reason"]), (3, "limit"))
        prompts, summary = self.reader(rate={"status": "allowed_warning"}, expect=1)
        self.assertEqual((len(prompts), summary["stopped"]["reason"]), (1, "quota_warning"))

    def test_transport_retries_once_and_format_is_separate(self):
        prompts, summary = self.reader("--views", "whole", out="x", code=1)
        self.assertEqual(len(prompts), 2 * summary["unique_prompts"])
        self.assertEqual(summary["scores"]["bound"]["whole"]["failures"]["transport"], 5)
        _, summary = self.reader("--views", "whole", reply="不是 JSON")
        self.assertEqual(summary["scores"]["bound"]["whole"]["failures"]["format"], 5)

    def test_quote_scoring(self):
        _, summary = self.reader("--views", "whole", reply='{"verdict":"yes","quote":"關閉降噪時，單次播放最長 10 小時"}')
        bound, direct = (summary["scores"][n]["whole"] for n in ("bound", "direct"))
        self.assertEqual((bound["quote_verbatim"]["num"], direct["quote_verbatim"]["num"]), (5, 0))
        self.assertEqual((bound["quote_has_value"]["num"], bound["quote_has_value"]["den"]), (2, 4))


if __name__ == "__main__":
    unittest.main()
