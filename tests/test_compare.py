import json
import subprocess
import sys
import unittest
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / "skills/lslabs-geo-for-ecommerce"


def compare(**changes):
    spec = json.loads((BASE/"examples/comparison.json").read_bytes())
    result = subprocess.run([sys.executable, "-B", str(BASE/"scripts/compare.py"), "-"],
                            input=json.dumps({**spec, **changes}), capture_output=True, text=True, encoding="utf8")
    if result.returncode:
        raise ValueError(result.stderr)
    return json.loads(result.stdout)


class Compare(unittest.TestCase):
    def test_rival_evidence_is_separate(self):
        data = compare()
        self.assertIn("not included", data["copy"])
        self.assertNotIn("included in the box", data["copy"])
        self.assertIn("missing", [r["own"] for r in data["matrix"]])
        self.assertIsNone(data["cause"])

    def test_unknown_rival_is_not_a_win(self):
        data = compare(rival=None)
        self.assertEqual({r["rival"] for r in data["matrix"]}, {"unknown"})

    def test_recheck_final_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            draft = Path(tmp)/"draft.md"
            for value, expected in [("8 hours", 0), ("450 g", 1), ("10 小時", 1)]:
                draft.write_text(value, encoding="utf8")
                run = subprocess.run([sys.executable,"-B",str(BASE/"scripts/compare.py"),
                                      str(BASE/"examples/comparison.json"),"--draft",str(draft)],
                                     capture_output=True,timeout=20)
                self.assertEqual(run.returncode, expected, run.stderr)

    def test_unknown_quote_is_not_evidence(self):
        spec = json.loads((BASE/"examples/comparison.json").read_bytes())
        spec["questions"][0]["own"] = ["Battery included in the box."]
        with self.assertRaises(ValueError):
            compare(questions=spec["questions"])
