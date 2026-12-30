import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import RunCase, fixture
from gpk import capture

BASE = Path(__file__).resolve().parents[1] / "skills/lslabs-geo-for-ecommerce"


def compare(**changes):
    spec = json.loads((BASE / "examples/comparison.json").read_bytes())
    result = subprocess.run(
        [sys.executable, "-B", str(BASE / "scripts/compare.py"), "-"],
        input=json.dumps({**spec, **changes}),
        check=False,
        capture_output=True,
        text=True,
        encoding="utf8",
    )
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
            draft = Path(tmp) / "draft.md"
            for value, expected in [("8 hours", 0), ("450 g", 1), ("10 小時", 1)]:
                draft.write_text(value, encoding="utf8")
                run = subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        str(BASE / "scripts/compare.py"),
                        str(BASE / "examples/comparison.json"),
                        "--draft",
                        str(draft),
                    ],
                    check=False,
                    capture_output=True,
                    timeout=20,
                )
                self.assertEqual(run.returncode, expected, run.stderr)

    def test_unknown_quote_is_not_evidence(self):
        spec = json.loads((BASE / "examples/comparison.json").read_bytes())
        spec["questions"][0]["own"] = ["Battery included in the box."]
        with self.assertRaises(ValueError):
            compare(questions=spec["questions"])

    def test_a_disputed_line_does_not_count_as_ready_elsewhere(self):
        spec = json.loads((BASE / "examples/comparison.json").read_bytes())
        questions = spec["questions"]
        questions[0]["own_review"] = "Two conflicting package descriptions"
        questions[1]["own"] = questions[0]["own"]
        result = compare(questions=questions)
        self.assertNotIn("Battery", result["copy"])
        self.assertEqual(result["counts"], {"supported": 2, "missing": 1, "review": 2})
        self.assertEqual(result["review_first"], [q["ask"] for q in questions[:2]])
        self.assertIn("Two conflicting", result["matrix"][1]["own_review"])

    def test_blank_draft_is_not_a_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.md"
            path.write_text(" \t\n", encoding="utf-8")
            done = subprocess.run(
                [
                    sys.executable,
                    str(BASE / "scripts/compare.py"),
                    str(BASE / "examples/comparison.json"),
                    "--draft",
                    str(path),
                ],
                check=False,
                capture_output=True,
                encoding="utf-8",
            )
            self.assertEqual(done.returncode, 2)
            self.assertIn("empty", done.stderr)


class SnapshotEvidence(RunCase):
    def run_compare(self, *args, expect=0):
        done = subprocess.run(
            [sys.executable, str(BASE / "scripts/compare.py"), *args],
            cwd=self.run_dir,
            check=False,
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(done.returncode, expect, done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        return done.stderr if expect else json.loads(done.stdout)

    def brief(self, own, sku="L1"):
        digest = hashlib.sha256((self.run_dir / "snapshot.json").read_bytes()).hexdigest()
        self.write(
            "brief.json",
            {
                "own": {"snapshot": "snapshot.json", "sku": sku, "sha256": digest},
                "questions": [{"ask": "How long?", "own": own}, {"ask": "What color?"}],
            },
        )

    def test_packaged_example_is_the_source_example_in_any_directory(self):
        result = self.run_compare("--example", "--out", "trial")
        self.assertEqual(result, compare())
        self.assertEqual(self.read("trial/matrix.json"), result)
        for output in ("matrix.json", "source-copy.txt", "share.md"):
            content = (self.run_dir / "trial" / output).read_bytes()
            self.assertNotIn(b"\r", content, f"{output} should be identical on Windows and Linux")
        self.assertEqual(result["counts"], {"supported": 3, "missing": 2, "review": 0})
        self.run_compare("--example", "--out", "trial", expect=2)
        self.run_compare("--example", "brief.json", expect=2)

    def test_captured_zones_and_exact_block_links(self):
        self.write(
            "page.html",
            '<nav><a href="/">Our range</a></nav><main><h1>Lamp</h1><p>Up to 8 hours.</p>'
            + "<p>"
            + "Brightness depends on your battery. " * 6
            + "</p>"
            + '<div class="reviews"><p>Mine lasts 9 hours.</p></div>'
            + '<aside class="related"><a href="/other">Another model lasts 20 hours.</a></aside></main>'
            + "<footer>Shipping in 3 days.</footer>",
        )
        page = capture.capture_url("https://shop.example/lamp", html_file=self.run_dir / "page.html")
        self.write("snapshot.json", page)
        blocked = [b for b in page["blocks"] if b["zone"] in ("nav", "review", "related", "footer")]
        self.assertEqual({b["zone"] for b in blocked}, {"nav", "review", "related", "footer"})
        result = self.run_compare("snapshot.json", "--inspect")
        self.assertFalse(set(result["lines"]) & {b["text"] for b in blocked})
        for block in blocked:
            self.brief([block["text"]])
            self.assertIn("full line", self.run_compare("brief.json", expect=2))
        self.brief(["Up to 8 hours."])
        evidence = self.run_compare("brief.json")["matrix"][0]["own_lines"][0]
        original = next(b for b in page["blocks"] if b["id"] == evidence["block_id"])
        self.assertEqual((original["zone"], original["text"]), ("main", evidence["text"]))
        self.write("snapshot.json", {**page, "title": "Edited after review"})
        self.assertIn("changed", self.run_compare("brief.json", expect=2))

    def test_only_known_content_zones_can_supply_evidence(self):
        page = fixture("snapshot.json")
        for block, zone in zip(page["blocks"][:3], ["unknown", "sidebar", "related"], strict=True):
            block["zone"] = zone
        del page["blocks"][3]["zone"]
        self.write("snapshot.json", page)
        inspected = self.run_compare("snapshot.json", "--inspect")
        self.assertEqual(
            inspected["lines"], [b["text"] for b in page["blocks"] if b.get("zone") in ("main", "unknown")]
        )
        self.brief([page["blocks"][0]["text"]])
        self.assertEqual(self.run_compare("brief.json")["matrix"][0]["own_lines"][0]["zone"], "unknown")

    def test_jsonld_sku_and_offer_are_reviewed_separately_from_page_quotes(self):
        page = fixture("snapshot.json")
        offer = {"@type": "Offer", "price": "12.95", "priceCurrency": "USD"}
        page["jsonld"] = [{"@type": "https://schema.org/Product", "sku": "X1", "offers": [offer]}]
        self.write("snapshot.json", page)
        result = self.run_compare("snapshot.json", "--inspect")
        self.assertEqual(
            result["products"], [{"sku": "X1", "offers": [{"price": "12.95", "priceCurrency": "USD"}]}]
        )
        self.assertNotIn("12.95", result["lines"])
        self.brief([page["blocks"][0]["text"]], sku="X2")
        self.assertIn("SKU", self.run_compare("brief.json", expect=2))
        self.brief([page["blocks"][0]["text"]], sku="X1")
        record = self.run_compare("brief.json")
        self.assertNotIn("12.95", record["copy"])
        self.assertEqual(record["sources"][0]["products"], result["products"])

    def test_repeated_snapshot_line_requires_a_block_id(self):
        page = fixture("snapshot.json")
        duplicate = page["blocks"][0]["text"]
        page["blocks"].append({**page["blocks"][0], "id": "b0100"})
        self.write("snapshot.json", page)
        self.brief([duplicate])
        self.assertIn("block_id", self.run_compare("brief.json", expect=2))
        self.brief([{"text": duplicate, "block_id": "b0100"}])
        self.assertEqual(self.run_compare("brief.json")["matrix"][0]["own_lines"][0]["block_id"], "b0100")
        self.brief([{"text": duplicate, "block_id": "b0007"}])
        self.assertIn("full line", self.run_compare("brief.json", expect=2))

    def test_inconsistent_inline_variant_and_offer_skus_block_copy(self):
        page = fixture("snapshot.json")
        for product in [
            {"@type": "ProductGroup", "hasVariant": [{"@type": "Product", "sku": "L2"}]},
            {"@type": "Product", "offers": {"@type": "Offer", "sku": "L2"}},
            {"@type": "Product", "sku": "L1", "offers": [{"sku": "L1"}, {"sku": "L2"}]},
        ]:
            with self.subTest(product=product):
                self.write("snapshot.json", {**page, "jsonld": [product]})
                self.brief([page["blocks"][0]["text"]], sku="L1")
                self.assertIn("SKU", self.run_compare("brief.json", expect=2))

    def test_new_or_changed_units_are_flagged_in_the_draft(self):
        for source, draft in [
            ("5 mW", "5 MW"), ("100 Mbps", "100 MBps"), ("10 Mb/s", "10 MB/s"), ("8 Gb", "8 GB"),
            ("5 kg", "1,5 kg"), ("1 kg", "450-g lamp"), ("2 W", "25-W lamp"),
            ("1 pound", "2 pounds"), ("USD 100", "USD 999"),
        ]:
            with self.subTest(draft=draft):
                self.write("brief.json", {
                    "own": {"source": "Supplier", "date": "2026-12-01", "sku": "L1", "lines": [source]},
                    "questions": [{"ask": "What specification?", "own": [source]}, {"ask": "What color?"}],
                })
                self.write("draft.md", draft)
                self.run_compare("brief.json", "--draft", "draft.md", expect=1)

    def test_malformed_or_empty_evidence_does_not_generate_a_report(self):
        for blocks in ([], ["bad"], [{"id": "a", "zone": "nav", "text": "Hello"}]):
            with self.subTest(blocks=blocks):
                self.write("snapshot.json", {**fixture("snapshot.json"), "blocks": blocks})
                self.run_compare("snapshot.json", "--inspect", expect=2)

    def test_duplicate_id_is_ambiguous_even_when_a_block_is_excluded(self):
        page = fixture("snapshot.json")
        page["blocks"].append({**page["blocks"][0], "zone": "related", "text": "A different product"})
        self.write("snapshot.json", page)
        self.assertIn("Duplicate", self.run_compare("snapshot.json", "--inspect", expect=2))
