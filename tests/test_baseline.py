import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import RunCase
from gpk import baseline
from test_verify import stream

MODEL = "demo-model"


class Prompt(unittest.TestCase):
    def test_fixed_text(self):
        head = "請把這段商品文案改得清楚、有吸引力，保留重要規格和限制。"
        tail = ("只回傳一版可直接替換原廠主文的台灣繁體中文文案，不要解釋。\n\n【原廠主文】\n主{文}\n\n"
                "【原廠註腳與補充資料（會保留在頁面其他位置）】\n")
        self.assertEqual(baseline.build_prompt("主{文}\n", "註\n"), head + tail + "註")
        self.assertEqual(baseline.build_prompt("主{文}", "\n", 300), head + "總長不超過 300 字元。" + tail + "（無）")

    def test_clean_reply(self):
        for reply in ("\n甲\n乙\n", "```markdown\n甲\n乙\n```", "~~~\n甲\n乙\n~~~\n"):
            self.assertEqual(baseline.clean_reply(reply), "甲\n乙")
        self.assertEqual(baseline.clean_reply("說明\n```\n甲\n```"), "說明\n```\n甲\n```")


class Command(RunCase):
    def setUp(self):
        super().setUp()
        self.gpk("diagnose")  # 產生原稿
        (self.run_dir / "drafts/direct.md").unlink()

    def ask(self, *extra, expect=0, out=None, code=0, **kw):
        kw.setdefault("model", MODEL)
        self.calls = []

        def fake(command, stdin, timeout, extra_env=None):
            self.assertTrue(stdin)
            self.assertGreater(timeout, 0)
            self.assertIsNone(extra_env)
            self.calls.append(command)
            return stream(**kw) if out is None else out, "", code
        with mock.patch("gpk.readers.find_cli", return_value="claude"), mock.patch("gpk.readers.claude_preflight"), \
                mock.patch("gpk.readers._run", side_effect=fake):
            model = () if "--model" in extra else ("--model", MODEL)
            return self.gpk("baseline", "--reader", "claude", *model, *extra, expect=expect)

    def receipts(self):
        return sorted((self.run_dir / "receipts/baseline").glob("*.json"))

    def test_no_model_client_until_explicit_reader_choice(self):
        with mock.patch("gpk.baseline.Reader") as create:
            self.assertIn("--reader", self.gpk("baseline", expect=2))
        create.assert_not_called()

    def test_baseline_needs_an_explicit_model(self):
        with mock.patch("gpk.baseline.Reader", side_effect=AssertionError("No model was selected")):
            for reader in ("claude", "codex"):
                self.assertIn("--model", self.gpk("baseline", "--reader", reader, expect=2))
                self.assertIn("--model", self.gpk("baseline", "--reader", reader, "--model", " ", expect=2))

    def test_requested_model_is_never_displayed_as_observed(self):
        output = ('{"type":"item.completed","item":{"type":"agent_message","text":"Example"}}\n'
                  '{"type":"turn.completed","usage":{}}')
        with mock.patch("gpk.readers.find_cli", return_value="codex"), mock.patch("gpk.readers.codex_preflight"), \
                mock.patch("gpk.readers._run", return_value=(output, "", 0)):
            result = self.gpk("baseline", "--reader", "codex", "--model", "requested")
        self.assertIn("未回報", result)
        receipt = self.read(self.receipts()[0].relative_to(self.run_dir))
        self.assertEqual(receipt["requested_model"], "requested")
        self.assertIsNone(receipt["model"])

    def test_alias_records_the_resolved_model(self):
        self.ask("--model", "sonnet", model="demo-actual-model")
        receipt = self.read(self.receipts()[0].relative_to(self.run_dir))
        self.assertEqual(receipt["requested_model"], "sonnet")
        self.assertEqual(receipt["model"], "demo-actual-model")

    def test_writes_draft_and_receipt(self):
        self.ask(reply="```\n新文案 10 小時\n```")
        path = self.run_dir / "drafts/direct.md"
        self.assertEqual(path.read_text(encoding="utf-8"), "新文案 10 小時\n")
        receipt = self.read(self.receipts()[0].relative_to(self.run_dir))
        self.assertEqual(receipt["reply"], "```\n新文案 10 小時\n```")
        self.assertLessEqual({"prompt", "prompt_sha256", "model", "started_at", "ended_at", "rate"}, set(receipt))
        self.assertIn("單次最長 8 小時或 10 小時", receipt["prompt"])
        self.assertNotIn("f02", receipt["prompt"])
        self.assertEqual((self.calls[0][self.calls[0].index("--effort") + 1], receipt["requested_model"]), ("medium", MODEL))
        self.assertIn("--force", self.ask(expect=2))
        self.assertEqual(self.calls, [])
        self.ask("--force", "--limit", "3", reply="第二版文案")
        self.assertEqual(path.read_text(encoding="utf-8"), "第二版文案\n")

    def test_failures_use_code_3_and_keep_no_draft(self):
        for kw, words in (({"rate": {"status": "allowed", "isUsingOverage": True}}, "額度"), ({"key": "X"}, "登入"),
                          ({"reply": "  "}, "空的"), ({"out": "", "code": 1}, "完整結果")):
            self.assertIn(words, self.ask(expect=3, **kw))
            self.assertFalse((self.run_dir / "drafts/direct.md").exists())
        self.assertEqual(len(self.calls), 2)  # 傳輸失敗重試一次
        self.assertEqual(len(self.receipts()), 4)

    def test_missing_cli_and_login(self):
        with mock.patch("gpk.readers.shutil.which", return_value=None):
            self.assertIn("找不到 claude CLI", self.gpk("baseline", "--reader", "claude", "--model", MODEL, expect=3))
        with mock.patch("gpk.readers.find_cli", return_value="claude"), \
                mock.patch("gpk.readers._run", return_value=('{"loggedIn": false}', "", 0)):
            self.assertIn("訂閱帳號登入", self.gpk("baseline", "--reader", "claude", "--model", MODEL, expect=3))

    def test_original_is_protected(self):
        self.gpk("baseline", "--reader", "claude", "--model", MODEL, "--name", "original", "--force", expect=2)


if __name__ == "__main__":
    unittest.main()
