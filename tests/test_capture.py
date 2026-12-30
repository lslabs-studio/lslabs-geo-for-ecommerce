"""capture 模組測試。全部使用自製的合成頁面，不連外網。"""

import argparse
import contextlib
import gzip
import http.server
import io
import json
import pathlib
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "skills" / "lslabs-geo-for-ecommerce" / "scripts"))

from gpk import capture

URL = "https://shop.example.com/item/sample-one"
FILLER = "<p>" + "這是一段用來說明範例商品用途與材質的文字，內容為測試所需。" * 8 + "</p>"


def page(body, head="", title="範例商品"):
    return (f'<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><title>{title}</title>'
            f"{head}</head><body>{body}</body></html>")


class CaptureCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = pathlib.Path(folder.name)

    def snap(self, body, **kwargs):
        path = self.dir / "page.html"
        path.write_text(page(body, **kwargs), encoding="utf-8")
        return capture.capture_url(URL, html_file=path)

    def find(self, snapshot, text):
        found = [b for b in snapshot["blocks"] if text in b["text"]]
        self.assertTrue(found, f"找不到 {text!r}：{[b['text'] for b in snapshot['blocks']]}")
        return found[0]

    def notes(self, snapshot):
        texts = {b["id"]: b["text"] for b in snapshot["blocks"]}
        return [(f["marker"], texts[f["block_id"]]) for f in snapshot["footnotes"]]

    def cli(self, *argv):
        parser = argparse.ArgumentParser()
        capture.register(parser.add_subparsers(dest="command", required=True))
        args = parser.parse_args([str(a) for a in argv])
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = args.func(args)
        return code, out.getvalue(), err.getvalue()


class FootnoteTests(CaptureCase):
    def test_sup_marker_is_not_glued_to_number(self):
        s = self.snap('<p>續航 38 小時<sup>2</sup></p><p>重 38<sup>2</sup>公克</p>'
                      '<p>滿電 24<sup><a href="#n1">1</a></sup>10 分鐘</p>')
        self.assertEqual(self.find(s, "續航")["text"], "續航 38 小時")
        self.assertEqual(self.find(s, "續航")["refs"], ["2"])
        self.assertEqual(self.find(s, "重")["text"], "重 38公克")
        self.assertEqual(self.find(s, "滿電")["text"], "滿電 24 10 分鐘")

    def test_linked_ordered_list(self):
        s = self.snap('<h2>電池</h2><p>可用 9 小時<sup class="footnote"><a href="#footnote-2">2</a></sup></p>'
                      '<section aria-label="註腳"><ol><li id="footnote-1">第一則說明文字。</li>'
                      '<li id="footnote-2">音量設為 50% 時測得。</li></ol></section>')
        self.assertIn(("2", "音量設為 50% 時測得。"), self.notes(s))
        self.assertEqual(self.find(s, "音量設為")["kind"], "footnote")
        self.assertEqual(s["diagnostics"]["unresolved_markers"], [])

    def test_note_class_with_leading_sup(self):
        s = self.snap('<p>可用 9 小時<sup>1</sup></p><div class="product-disclaimer">'
                      '<p><sup>1</sup> 依內部測試結果。</p></div>')
        self.assertEqual(self.notes(s), [("1", "依內部測試結果。")])
        self.assertEqual(self.find(s, "依內部")["refs"], [])

    def test_trailing_plain_list_and_numbered_tail(self):
        s = self.snap('<p>可用 9 小時<sup>1</sup>，待機 30 天<sup>2</sup></p>' + FILLER
                      + '<ol><li>室溫下測得。</li><li>關閉燈光時測得。</li></ol>')
        self.assertEqual([m for m, _ in self.notes(s)], ["1", "2"])
        s = self.snap('<p>可用 9 小時[1]</p>' + FILLER + "<p>1. 室溫下測得。</p>")
        self.assertEqual(self.find(s, "可用")["text"], "可用 9 小時")
        self.assertEqual(self.notes(s), [("1", "1. 室溫下測得。")])

    def test_unresolved_marker(self):
        s = self.snap("<p>可用 9 小時<sup>3</sup></p>" + FILLER)
        self.assertEqual(s["diagnostics"]["unresolved_markers"], ["3"])
        self.assertEqual(s["footnotes"], [])
        self.assertTrue(any("找不到對應" in w for w in s["diagnostics"]["warnings"]))

    def test_typed_markers(self):
        s = self.snap("<p>可用 9 小時²</p><p>面積 30 m²</p><p>待機 30 天（註 1）</p><p>亮度 90 流明※3</p>"
                      "<p>附贈轉接頭*2</p><p>尺寸 10*20*30 cm</p>")
        self.assertEqual((self.find(s, "可用")["text"], self.find(s, "可用")["refs"]), ("可用 9 小時", ["2"]))
        self.assertEqual((self.find(s, "面積")["text"], self.find(s, "面積")["refs"]), ("面積 30 m²", []))
        self.assertEqual((self.find(s, "待機")["text"], self.find(s, "待機")["refs"]), ("待機 30 天", ["1"]))
        self.assertEqual(self.find(s, "亮度")["refs"], ["※3"])
        self.assertEqual(self.find(s, "附贈")["refs"], [])
        self.assertEqual(self.find(s, "尺寸")["refs"], [])

    def test_exponent_in_sup_is_kept(self):
        s = self.snap("<p>適用 30 m<sup>2</sup> 空間</p>")
        self.assertEqual((s["blocks"][0]["text"], s["blocks"][0]["refs"]), ("適用 30 m² 空間", []))

    def test_same_symbol_for_many_notes_is_flagged(self):
        s = self.snap("<p>可用 9 小時*</p><p>防潑水*</p><p>*室溫下測得的結果。</p><p>*僅限機身部分。</p>")
        self.assertEqual(len(s["footnotes"]), 2)
        self.assertTrue(any("對到 2 則" in w for w in s["diagnostics"]["warnings"]))

    def test_note_inside_same_block(self):
        s = self.snap("<p>可用 9 小時。* 充電快速。（*關閉燈光時）</p>")
        self.assertEqual(s["footnotes"], [{"marker": "*", "block_id": "b0001", "scope": "b0000"}])
        self.assertEqual(s["diagnostics"]["unresolved_markers"], [])


    def scoped(self, snapshot, marker, holder):
        """依 scope 找出某個區塊的記號適用哪些註腳。"""
        section = self.find(snapshot, holder)["section"]
        texts = {b["id"]: b["text"] for b in snapshot["blocks"]}
        return [texts[f["block_id"]] for f in snapshot["footnotes"]
                if f["marker"] == marker and f["scope"] in (section, None)]

    def test_numbering_restarts_per_section(self):
        s = self.snap("<h2>電池</h2><p>可用 9 小時<sup>1</sup></p><div class='notes'><p>1. 室溫下測得。</p></div>"
                      "<h2>亮度</h2><p>最高 90 流明<sup>1</sup></p><h3>細節</h3><p>霧面燈罩</p>"
                      "<div class='notes'><p>1. 距離一公尺測得。</p></div>")
        self.assertEqual(self.scoped(s, "1", "可用"), ["1. 室溫下測得。"])
        self.assertEqual(self.scoped(s, "1", "最高"), ["1. 距離一公尺測得。"])
        self.assertIn("在不同區段各有說明", " ".join(s["diagnostics"]["warnings"]))

    def test_numbering_restarts_without_headings(self):
        s = self.snap("<p>可用 9 小時<sup>1</sup></p><ol class='notes'><li>室溫下測得。</li></ol>"
                      "<p>最高 90 流明<sup>1</sup></p><ol class='notes'><li>距離一公尺測得。</li></ol>")
        self.assertEqual(sorted(f["block_id"] for f in s["footnotes"]), ["b0002", "b0004"])

    def test_several_notes_on_one_line(self):
        s = self.snap("<p>可用 9 小時† 待機 30 天‡</p><p>† 室溫下測得。‡ 關閉燈光時測得。</p>")
        self.assertEqual(self.notes(s), [("†", "† 室溫下測得。"), ("‡", "‡ 關閉燈光時測得。")])
        s = self.snap("<p>可用 9 小時<sup>1</sup></p><div class='disclaimer'>1. 室溫 25 度測得。2. 僅限單機。<br>3. 實際依使用而異。</div>")
        self.assertEqual([b["text"] for b in s["blocks"]][1:],
                         ["1. 室溫 25 度測得。", "2. 僅限單機。", "3. 實際依使用而異。"])
        s = self.snap("<p>可用 9 小時<sup>1</sup></p><p><sup>1</sup>室溫下測得。<sup>2</sup>僅限單機使用。</p>")
        self.assertEqual(self.notes(s), [("1", "室溫下測得。"), ("2", "僅限單機使用。")])
        s = self.snap("<p>1. 打開上蓋。2. 按下按鈕。</p>")
        self.assertEqual(len(s["blocks"]), 1)

    def test_parenthesised_markers(self):
        s = self.snap("<p>風量提升至 400 m³/hr (2) 標準，只要 8 分鐘。(1)</p><p>容量 5（1）公升</p>" + FILLER
                      + "<ul><li>(1) 依內部公式計算。</li><li>（2） 已通過測試。</li></ul>")
        lead = self.find(s, "風量")
        self.assertEqual((lead["text"], lead["refs"]), ("風量提升至 400 m³/hr 標準，只要 8 分鐘。", ["2", "1"]))
        self.assertEqual(self.find(s, "容量")["text"], "容量 5公升")
        self.assertEqual(self.notes(s), [("2", "（2） 已通過測試。"), ("1", "(1) 依內部公式計算。")])
        self.assertEqual(self.find(s, "依內部")["kind"], "footnote")

    def test_parentheses_without_entries_are_untouched(self):
        s = self.snap("<p>可用 9 小時 (2) 其他</p>")
        self.assertEqual((s["blocks"][0]["text"], s["blocks"][0]["refs"]), ("可用 9 小時 (2) 其他", []))

    def test_other_numbered_notations(self):
        for body, note in (("可用 9 小時*1", "*1 室溫下測得。"), ("可用 9 小時※1", "※1 室溫下測得。"),
                           ("可用 9 小時註1", "註1：室溫下測得。"), ("可用 9 小時[註1]", "[註1] 室溫下測得。"),
                           ("可用 9 小時＊", "＊室溫下測得。")):
            with self.subTest(body=body):
                s = self.snap(f"<p>{body}</p>{FILLER}<p>{note}</p>")
                self.assertRegex(s["blocks"][0]["text"], r"^可用 9 小時\*?$")
                self.assertEqual(len(s["blocks"][0]["refs"]), 1)
                self.assertEqual(s["footnotes"][0]["block_id"], s["blocks"][-1]["id"])
                self.assertEqual(s["diagnostics"]["unresolved_markers"], [])

    def test_notes_after_unnumbered_lead_line(self):
        s = self.snap("<p>可用 9 小時<sup>[1]</sup>，亮 90 流明<sup>[2]</sup></p><p>名詞解釋一段。<br>[1] 室溫下測得。<br>"
                      "[2] 距離一公尺測得。<br><br>其餘數據僅供參考。</p>")
        self.assertEqual([b["text"] for b in s["blocks"]][1:],
                         ["名詞解釋一段。", "[1] 室溫下測得。", "[2] 距離一公尺測得。", "其餘數據僅供參考。"])
        self.assertEqual([m for m, _ in self.notes(s)], ["1", "2"])
        self.assertEqual(s["blocks"][-1]["kind"], "text")

    def test_symbol_note_on_its_own_line(self):
        s = self.snap("<p>適用 60 坪<br>*不含濾材</p>")
        self.assertEqual([(b["kind"], b["text"]) for b in s["blocks"]], [("text", "適用 60 坪"), ("footnote", "*不含濾材")])
        s = self.snap("<h2>甲</h2><p>雙重保護**</p><h2>乙</h2><table><tr><th>插孔</th><td>2 個<br>**皆可自動切換</td></tr></table>")
        self.assertEqual(s["footnotes"], [{"marker": "**", "block_id": "b0004", "scope": "b0003"}])
        self.assertEqual(s["diagnostics"]["unresolved_markers"], ["**"])  # 甲區的 ** 不硬配
        self.assertEqual(s["diagnostics"]["unresolved_reasons"], {"**": "elsewhere"})

    def test_symbol_is_not_assigned_to_nearest_unrelated_note(self):
        s = self.snap("<h2>甲</h2><p>家長監護功能*</p><h2>乙</h2><p>*目前僅部分機型支援</p>"
                      "<h2>丙</h2><p>*進階功能需要付費訂閱。</p>")
        self.assertEqual(self.scoped(s, "*", "家長監護"), ["*目前僅部分機型支援", "*進階功能需要付費訂閱。"])
        self.assertIn("對到 2 則", " ".join(s["diagnostics"]["warnings"]))

    def test_shape_symbols_need_a_definition(self):
        s = self.snap("<p>相容所有機型。☆</p><p>評分 ★★★★☆</p><p><sup>☆</sup>需搭配轉接器。</p>")
        self.assertEqual([b["refs"] for b in s["blocks"]], [["☆"], [], []])
        self.assertEqual(self.notes(s), [("☆", "需搭配轉接器。")])
        self.assertEqual(self.snap("<p>相容所有機型。☆</p>")["blocks"][0]["refs"], [])

    def test_unreferenced_entries_of_a_note_list(self):
        for form in ("({})", "[{}]", "※{}", "*{}", "註{}"):
            with self.subTest(form=form):
                entries = "".join(f"<li>{form.format(n)} 第{'一二三四'[n - 1]}則說明文字。</li>" for n in range(1, 5))
                s = self.snap(f"<p>可用 9 小時{form.format(2)}</p><ul>{entries}<li>一般條目</li></ul>"
                              f"<ol><li>別的清單</li></ol>{FILLER * 3}<p>結尾</p>")
                kinds = [b["kind"] for b in s["blocks"][1:7]]
                self.assertEqual(kinds, ["footnote"] * 4 + ["list"] * 2)
                self.assertEqual(len(s["footnotes"]), 4)

    def test_steps_are_not_notes(self):
        s = self.snap("<ol><li>1. 打開上蓋</li><li>2. 按下按鈕</li></ol><p>方法：<br>1. 插電<br>2. 開機</p>" + FILLER)
        self.assertNotIn("footnote", {b["kind"] for b in s["blocks"]})
        self.assertFalse(any("混排" in w for w in s["diagnostics"]["warnings"]))

    def test_notes_inside_body_block_are_split(self):
        cases = {
            "small": "可用 9 小時<sup>1</sup>。<small>1. 室溫下測得。</small><small>2. 僅限單機使用。</small>",
            "small sup": "可用 9 小時<sup>1</sup>。<small><sup>1</sup>室溫下測得。</small><small><sup>2</sup>僅限單機使用。</small>",
            "br": "可用 9 小時<sup>1</sup>。<br>(1) 室溫下測得。<br>(2) 僅限單機使用。",
            "br dot": "可用 9 小時<sup>1</sup>。<br>1. 室溫下測得。<br>2. 僅限單機使用。",
            "skipped number": "可用 9 小時<sup>3</sup>。<br>[3] 室溫下測得。<br>[5] 僅限單機使用。",
        }
        for name, body in cases.items():
            with self.subTest(name):
                s = self.snap(f"<div>{body}</div>{FILLER}")
                self.assertEqual([b["kind"] for b in s["blocks"][:3]], ["text", "footnote", "footnote"])
                self.assertEqual(s["blocks"][0]["text"], "可用 9 小時。")
                self.assertIn("室溫下測得。", s["blocks"][1]["text"])
                self.assertEqual(s["footnotes"][0]["block_id"], "b0002")
                self.assertEqual(s["diagnostics"]["unresolved_markers"], [])

    def test_mixed_block_without_line_breaks_is_only_reported(self):
        s = self.snap("<p>可用 9 小時*，隨處可用。*在室溫二十五度的環境下測得的結果。</p><p>續航* 很長。* 接著說明其他完全無關的功能內容。</p>")
        self.assertEqual(len(s["blocks"]), 2)
        hints = [w for w in s["diagnostics"]["warnings"] if "混排" in w]
        self.assertEqual(len(hints), 1)
        self.assertIn("b0001", hints[0])
        self.assertNotIn("b0002", hints[0])

    def test_unresolved_reason(self):
        s = self.snap("<p>可用 9 小時<sup>1</sup>，亮 90 流明<sup>2</sup></p><div hidden><p>1. 室溫下測得。</p></div>")
        self.assertEqual(s["diagnostics"]["unresolved_reasons"], {"1": "hidden", "2": "absent"})
        text = " ".join(s["diagnostics"]["warnings"])
        self.assertIn("收合區", text)
        self.assertIn("圖片中", text)

    def test_glued_plain_digit_is_only_reported(self):
        s = self.snap("<p>支援快速充電3，可用 9 小時</p><p>第3代，附贈轉接頭2 個，長度約5</p>")
        self.assertEqual(self.find(s, "快速充電")["text"], "支援快速充電3，可用 9 小時")
        hints = [w for w in s["diagnostics"]["warnings"] if "疑似黏附" in w]
        self.assertEqual(len(hints), 1)
        self.assertIn("快速充電3", hints[0])
        self.assertIn("1 處", hints[0])


class ZoneTests(CaptureCase):
    BODY = ("<header><p>站名</p><ul><li><a href='/x'>選單 1 組</a></li></ul></header><main><h1>範例</h1><p>可用 9 小時<sup>1</sup></p>"
            "<div class='customer-reviews'><p>用了 3 個月</p></div>"
            "<div class='you-may-also-like recommend'><p>別款 NT$500</p></div>"
            "<div class='swiper'><a href='/a'><img>甲 5 組</a><a href='/b'><img>乙 6 組</a><a href='/c'><img>丙 7 組</a></div>"
            + FILLER + "</main><p>其他文字</p><footer><p id='note-1'>1. 室溫下測得。</p><p>公司 8 樓</p></footer>")

    def test_zones(self):
        s = self.snap(self.BODY)
        zone = {text: self.find(s, text)["zone"] for text in
                ("站名", "選單", "範例", "可用", "用了", "別款", "甲 5", "其他文字", "公司")}
        self.assertEqual(zone, {"站名": "nav", "選單": "nav", "範例": "main", "可用": "main", "用了": "review",
                                "別款": "related", "甲 5": "related", "其他文字": "unknown", "公司": "footer"})
        self.assertEqual(self.find(s, "室溫")["zone"], "main")  # 被主要內容引用的註腳
        diag = s["diagnostics"]
        self.assertEqual(diag["main_numeric_expressions"], 1)
        self.assertLess(diag["main_text_chars"], diag["text_chars"])
        self.assertEqual(sum(z["blocks"] for z in diag["zones"].values()), len(s["blocks"]))

    def test_wrapper_class_does_not_swallow_product(self):
        s = self.snap("<div class='page has-reviews related'><h1>範例</h1><p>可用 9 小時</p></div>")
        self.assertEqual({b["zone"] for b in s["blocks"]}, {"main"})

    def test_unknown_charset_falls_back_to_utf8_or_warns(self):
        warnings = []
        self.assertEqual(capture._decode("燈具".encode(), "text/html; charset=bogus", warnings), "燈具")
        self.assertFalse(warnings)
        self.assertIn("�", capture._decode(b"a\xff", "text/html; charset=bogus", warnings))
        self.assertTrue(warnings)

    def test_related_aside_and_review_notes_are_not_product_evidence(self):
        s = self.snap("<main><h1>範例</h1><p>亮燈 8 小時<sup>1</sup></p>" + FILLER +
                      "<aside class='related'><p>另一款可用 20 小時</p></aside>"
                      "<div class='reviews'><p id='note-1'>1. 我用了 15 小時。</p></div></main>")
        self.assertEqual(self.find(s, "另一款")["zone"], "related")
        self.assertEqual(self.find(s, "我用了")["zone"], "review")

    def zones(self, body):
        return {b["text"]: b["zone"] for b in self.snap(body)["blocks"]}

    def test_spec_table_under_noise_container_stays_visible(self):
        rows = "<table><tr><td>風量</td><td>400 m³</td></tr><tr><td>噪音</td><td>20 分貝</td></tr></table>"
        for tag in ("<div class='middle-menu-content'>", "<nav>", "<header>", "<footer>", "<div class='related'>",
                    "<div class='reviews'>"):
            with self.subTest(tag=tag):
                name = tag.split()[0].strip("<>")
                zones = self.zones(f"<div><p>前文</p></div>{tag}{rows}</{name}>{FILLER}")
                self.assertIn(zones["風量 | 400 m³"], ("main", "unknown"))

    def test_nested_articles_and_site_chrome_do_not_inherit_main(self):
        body = ("<main><article><h1>Lamp L1</h1><p>Up to 8 hours.</p></article>"
                "<article class='related-products'><a href='/other'>Lamp L2: 450 g.</a></article>"
                "<article class='customer-review'><p>Mine lasts 9 hours.</p></article>"
                "<footer>Other offer 750 g.</footer>"
                "<nav>Other brands: 400 g, 500 g, 600 g.</nav></main>")
        zones = self.zones(body)
        self.assertEqual(zones["Up to 8 hours."], "main")
        for line, zone in (("Lamp L2: 450 g.", "related"), ("Mine lasts 9 hours.", "review"),
                           ("Other offer 750 g.", "footer"), ("Other brands: 400 g, 500 g, 600 g.", "nav")):
            with self.subTest(line=line):
                self.assertEqual(zones[line], zone)

    def test_tab_content_is_not_nav(self):
        body = ("<main><h1>範例</h1>" + FILLER + "<ul class='item-tab-menu'><li>綠燈代表 0 至 75</li><li>橘燈代表 76 以上</li></ul>"
                "<div class='nav-tabs tab-content' role='tabpanel'><p>寬 20 公分</p></div></main>")
        self.assertEqual(set(self.zones(body).values()), {"main"})

    def test_link_lists_are_nav(self):
        links = "".join(f"<li><a href='/c{n}'>分類{n}</a></li>" for n in range(6))
        tail = f"<h1>範例</h1>{FILLER}"
        self.assertEqual(self.zones(f"<ul>{links}</ul>{tail}")["分類3"], "nav")
        self.assertEqual(self.zones(f"<div class='main-menu'>{links}</div>{tail}")["分類3"], "nav")
        self.assertNotEqual(self.zones(f"<div class='main-menu'><p>一般說明文字</p></div>{tail}")["一般說明文字"], "nav")

    def test_ambiguous_names_without_evidence_stay_in_content(self):
        zones = self.zones("<div><h1>範例</h1><div class='recommended-use'><p>建議用於臥室</p></div>"
                           "<div class='energy-rating'><p>每年 90 度</p></div>" + FILLER + "</div>")
        self.assertEqual((zones["建議用於臥室"], zones["每年 90 度"]), ("main", "main"))

    def test_main_container_is_found_without_semantic_tags(self):
        links = "".join(f"<a href='/c{n}'>分類{n}</a>" for n in range(12))
        body = (f"<div><nav>{links}</nav><div><div><h1>範例</h1></div><div><p>可用 9 小時</p>{FILLER}</div></div>"
                "<div><p>其他活動</p></div><footer><p>公司資訊</p></footer></div>"
                "<div class='modal'><main><p>彈出視窗</p></main></div>")
        zones = self.zones(body)
        self.assertEqual([zones[k] for k in ("範例", "可用 9 小時", "其他活動", "公司資訊", "彈出視窗")],
                         ["main", "main", "unknown", "footer", "unknown"])
        self.assertEqual(self.zones(body.replace("h1>", "h3>"))["可用 9 小時"], "main")

    def test_flat_sections_from_h1_to_footer(self):
        links = "".join(f"<a href='/c{n}'>分類{n}</a>" for n in range(12))
        zones = self.zones(f"<div><nav>{links}</nav><section><p>活動公告</p></section><section><h1>範例</h1></section>"
                           f"<div><p>可用 9 小時</p></div><div>{FILLER}</div><footer><dl><dt>服務</dt><dd><a href='/s'>門市 3 樓</a></dd></dl>"
                           "</footer></div>")
        self.assertEqual([zones[k] for k in ("活動公告", "範例", "可用 9 小時", "服務 | 門市 3 樓")],
                         ["unknown", "main", "main", "footer"])

    def test_zone_confidence(self):
        sure = self.snap("<main><h1>範例</h1><p>可用 9 小時</p>" + FILLER + "</main>")["diagnostics"]
        self.assertEqual(sure["zone_confidence"], 1.0)
        parts = "".join(f"<p>第 {n} 段說明，寬 {n} 公分，內容為測試所需的一般文字。</p>" for n in range(20))
        unsure = self.snap(parts)["diagnostics"]
        self.assertEqual(unsure["zone_confidence"], 0.0)
        self.assertIn("主要內容區辨識不確定，請用 `blocks --all` 檢視", unsure["warnings"])

    def test_blocks_hides_noise_unless_all(self):
        capture.write_snapshot(self.dir, self.snap(self.BODY))
        _, brief, _ = self.cli("blocks", "--run", self.dir)
        _, full, _ = self.cli("blocks", "--run", self.dir, "--all")
        self.assertNotIn("用了 3 個月", brief)
        self.assertIn("--all", brief)
        self.assertIn("用了 3 個月", full)
        code, out, _ = self.cli("blocks", "--run", self.dir, "--zone", "review, footer", "--json")
        self.assertEqual((code, {b["zone"] for b in json.loads(out)["blocks"]}), (0, {"review", "footer"}))
        self.assertEqual(self.cli("blocks", "--run", self.dir, "--zone", "other")[0], 2)

    def test_many_reviews_are_kept_but_not_counted_as_main(self):
        reviews = "".join(f"<li>評論 {n}：用了 {n} 天</li>" for n in range(1, 1501))
        s = self.snap(f"<main><h1>範例</h1><p>可用 9 小時</p>{FILLER * 60}<ul class='reviews'>{reviews}</ul></main>")
        diag = s["diagnostics"]
        self.assertEqual(diag["zones"]["review"]["blocks"], 1500)
        self.assertEqual(diag["main_numeric_expressions"], 1)
        capture.write_snapshot(self.dir, s)
        out = json.loads(self.cli("blocks", "--run", self.dir, "--json")[1])
        self.assertEqual((out["omitted"], {b["zone"] for b in out["blocks"]}), (1500, {"main"}))


class BlockTests(CaptureCase):
    def test_table_rows_and_rowspan(self):
        s = self.snap('<table><tr><th>模式</th><th>時間</th></tr><tr><td rowspan="2">省電</td><td>9 小時</td></tr>'
                      "<tr><td>7 小時<sup>1</sup></td></tr></table>")
        rows = [b for b in s["blocks"] if b["kind"] == "table"]
        self.assertEqual([b["text"] for b in rows], ["模式 | 時間", "省電 | 9 小時", "省電 | 7 小時"])
        self.assertEqual(rows[2]["refs"], ["1"])

    def test_name_value_rows_stay_together(self):
        row = '<div class="r"><div>{}</div><div>{}</div></div>'
        s = self.snap("<div>" + row.format("重量", "5 公克") + row.format("時間", "9 小時") + "</div>"
                      "<dl><dt>寬度</dt><dd>20 公分</dd></dl>")
        self.assertEqual([b["text"] for b in s["blocks"]], ["重量 | 5 公克", "時間 | 9 小時", "寬度 | 20 公分"])

    def test_flat_and_unit_rows(self):
        flat = "".join(f'<div class="k">{k}</div><div class="v">{v}</div>' for k, v in (("寬度", "20"), ("高度", "30")))
        self.assertEqual([b["text"] for b in self.snap(f"<section>{flat}</section>")["blocks"]],
                         ["寬度 | 20", "高度 | 30"])
        rows = "".join(f"<li><span>{k}</span><span>{v}</span><span>公分</span></li>" for k, v in (("寬度", 20), ("高度", 30)))
        self.assertEqual([b["text"] for b in self.snap(f"<ul>{rows}</ul>")["blocks"]],
                         ["寬度 | 20 公分", "高度 | 30 公分"])
        dl = "<dl><dt>寬度</dt><dd><p>20 公分</p></dd><dt>顏色</dt><dd>白</dd><dd>灰</dd></dl>"
        self.assertEqual([b["text"] for b in self.snap(dl)["blocks"]], ["寬度 | 20 公分", "顏色 | 白 灰"])

    def test_adjacent_numbers_in_separate_elements(self):
        s = self.snap("<p><span>38</span><span>50</span></p>")
        self.assertEqual(s["blocks"][0]["text"], "38 50")

    def test_hidden_and_script_content_removed(self):
        s = self.snap('<p>看得到</p><p hidden>甲 5 小時</p><p aria-hidden="true">乙</p>'
                      '<div style="color:red; display : none"><p>丙</p></div><noscript>丁</noscript>'
                      "<script>戊</script><style>己</style><svg><text>庚</text></svg><template>辛</template><p>結尾</p>")
        self.assertEqual([b["text"] for b in s["blocks"]], ["看得到", "結尾"])
        self.assertTrue(any("隱藏內容" in w for w in s["diagnostics"]["warnings"]))

    def test_ids_paths_sections_and_dedupe(self):
        body = ("<main><h1>範例</h1><section><h2>電池</h2><p>甲</p><p>乙</p><p>甲</p><p>乙</p></section>"
                "<section><h2>尺寸</h2><p>丙</p><p>丙</p><p> </p></section></main>")
        s, again = self.snap(body), self.snap(body)
        self.assertEqual(s["blocks"], again["blocks"])
        self.assertEqual([b["text"] for b in s["blocks"]], ["範例", "電池", "甲", "乙", "尺寸", "丙"])
        self.assertEqual([b["id"] for b in s["blocks"]], [f"b{n:04d}" for n in range(1, 7)])
        self.assertEqual([b["section"] for b in s["blocks"]],
                         ["b0000", "b0001", "b0002", "b0002", "b0001", "b0005"])
        self.assertEqual(s["blocks"][3]["path"], "html>body>main>section[1]>p[2]")
        self.assertEqual(s["blocks"][1]["level"], 2)

    def test_faq(self):
        s = self.snap("<details><summary>可以水洗嗎？</summary><p>可以，水溫 30 度以下。</p></details>"
                      "<h2>常見問題</h2><h3>保固多久？</h3><p>保固 2 年。</p><h2>規格</h2><p>寬 20 公分</p>")
        self.assertEqual([b["kind"] for b in s["blocks"]],
                         ["faq_q", "faq_a", "heading", "faq_q", "faq_a", "heading", "text"])

    def test_unclosed_and_deep_markup(self):
        s = self.snap("<ul><li>一<li>二</ul><p>三<p>四" + "<div>" * 3000 + "五")
        self.assertEqual([b["text"] for b in s["blocks"]], ["一", "二", "三", "四", "五"])

    def test_unrendered_placeholders_are_dropped(self):
        s = self.snap("<p>{{price.info.text}}</p><p>${name} / {{b}}</p><p><%= title %></p><p>售價 {{x}} 元起</p>")
        self.assertEqual([b["text"] for b in s["blocks"]], ["售價 {{x}} 元起"])
        self.assertTrue(any("丟棄 3 個" in w for w in s["diagnostics"]["warnings"]))

    def test_jsonld(self):
        graph = {"@context": "https://schema.org", "@graph": [
            {"@type": "Organization", "name": "範例公司"}, {"@type": ["Product"], "name": "範例"}]}
        head = (f'<script type="application/ld+json">{json.dumps(graph)}</script>'
                '<script type="application/ld+json">{壞掉</script>')
        s = self.snap("<p>可用 9 小時</p>", head=head)
        self.assertEqual([o["name"] for o in s["jsonld"]], ["範例"])
        self.assertTrue(any("JSON-LD" in w for w in s["diagnostics"]["warnings"]))


class VerdictTests(CaptureCase):
    def verdict(self, body, **kwargs):
        return self.snap(body, **kwargs)["diagnostics"]["verdict"]

    def test_ok(self):
        s = self.snap("<h1>範例</h1><p>可用 9 小時</p>" + FILLER)
        self.assertEqual(s["diagnostics"]["verdict"], "ok")
        self.assertEqual((s["title"], s["lang"], s["method"]), ("範例商品", "zh-Hant", "file"))

    def test_thin(self):
        s = self.snap('<div id="app"></div>')
        self.assertEqual(s["diagnostics"]["verdict"], "thin")
        self.assertIn("--render", " ".join(s["diagnostics"]["warnings"]))
        self.assertEqual(self.verdict("<h1>範例</h1>" + FILLER), "thin")
        self.assertEqual(self.verdict("<nav>" + "<a href='/a'>選單 5 小時</a>" * 90 + "</nav>"), "thin")

    def test_blocked_page_with_200(self):
        self.assertEqual(self.verdict("<h1>請驗證您是真人</h1>", title="Just a moment..."), "blocked")

    def test_not_product(self):
        cards = "".join(f'<li><a href="/p/{n}"><img src="x.png">範例 {n} 號</a> NT${n}00</li>' for n in range(1, 20))
        self.assertEqual(self.verdict("<h2>全部商品</h2><ul>" + cards + "</ul>" + FILLER), "not_product")

    def test_numeric_expressions(self):
        self.assertEqual(len(capture.numeric_expressions("9 小時、20 cm、45%、$30、重量（公克） 5、第 3 代、三小時")), 6)


class SecurityTests(CaptureCase):
    def test_rejected_urls(self):
        for url in ("ftp://shop.example.com/", "file:///etc/passwd", "https://user:pw@shop.example.com/",
                    "https://user@shop.example.com/", "http://127.0.0.1/", "http://[::1]/", "http://10.0.0.5/",
                    "http://192.168.1.1/", "http://169.254.169.254/", "http://[::ffff:127.0.0.1]/",
                    "http://[64:ff9b::7f00:1]/", "http://0.0.0.0/", "http://100.64.0.1/", "http://a b/", ""):
            with self.subTest(url=url), self.assertRaises(capture.UrlRejected):
                capture.capture_url(url)

    def test_hostname_resolving_to_private(self):
        answer = [(2, 1, 6, "", ("8.8.8.8", 443)), (2, 1, 6, "", ("10.1.2.3", 443))]
        with mock.patch.object(capture.socket, "getaddrinfo", return_value=answer), \
                mock.patch.object(capture.socket, "create_connection") as connect:
            with self.assertRaises(capture.UrlRejected):
                capture.capture_url(URL)
            connect.assert_not_called()

    def test_render_without_playwright(self):
        public = [(2, 1, 6, "", ("8.8.8.8", 443))]
        with mock.patch.object(capture.socket, "getaddrinfo", return_value=public), \
                mock.patch.dict(sys.modules, {"playwright": None, "playwright.sync_api": None}):
            code, _, err = self.cli("capture", URL, "--run", self.dir / "r", "--render")
        self.assertEqual(code, 3)
        self.assertIn("pip install playwright", err)
        self.assertFalse((self.dir / "r").exists())


class Handler(http.server.BaseHTTPRequestHandler):
    seen: list = []

    def log_message(self, *args):
        pass

    def reply(self, status, body=b"", **headers):
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key.replace("_", "-"), value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        Handler.seen.append(dict(self.headers))
        port = self.server.server_address[1]
        ok = page("<h1>範例</h1><p>可用 9 小時</p>" + FILLER).encode()
        html = "text/html; charset=utf-8"
        path = self.path
        if path == "/ok":
            self.reply(200, ok, Content_Type=html, Set_Cookie="a=b")
        elif path == "/gzip":
            self.reply(200, gzip.compress(ok), Content_Type=html, Content_Encoding="gzip")
        elif path == "/bomb":
            self.reply(200, gzip.compress(b"0" * (capture.MAX_BYTES + 5)), Content_Type=html, Content_Encoding="gzip")
        elif path == "/big5":
            text = ok.decode().replace('charset="utf-8"', 'charset="big5"')
            self.reply(200, text.encode("cp950"), Content_Type="text/html")
        elif path in ("/same", "/cross", "/creds", "/loop", "/shop/lamps/one", "/shop/lamps/two"):
            destination = {
                "/same": "/ok", "/cross": f"http://localhost:{port}/ok", "/creds": f"http://u:p@127.0.0.1:{port}/ok",
                "/loop": "/loop", "/shop/lamps/one": "/errors/404", "/shop/lamps/two": "/shop",
            }
            self.reply(302, Location=destination[path])
        elif path in ("/errors/404", "/shop"):
            self.reply(200, ok, Content_Type=html)
        elif path == "/lost":
            self.reply(200, page("<h1>找不到您要的頁面</h1><p>可用 9 小時</p>" + FILLER).encode(), Content_Type=html)
        elif path == "/pdf":
            self.reply(200, b"%PDF", Content_Type="application/pdf")
        else:
            self.reply(int(path[1:]), ok, Content_Type=html)


class HttpTests(CaptureCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def get(self, path):
        s = capture.capture_url(self.base + path, timeout=5, _allow_private=True)
        return s, s["diagnostics"]["verdict"], " ".join(s["diagnostics"]["warnings"])

    def test_loopback_rejected_by_default(self):
        with self.assertRaises(capture.UrlRejected):
            capture.capture_url(self.base + "/ok")

    def test_ok_same_host_redirect_and_no_cookie(self):
        Handler.seen.clear()
        s, verdict, warnings = self.get("/same")
        self.assertEqual((verdict, s["status"], s["final_url"]), ("ok", 200, self.base + "/ok"))
        self.assertEqual(s["method"], "static")
        self.assertEqual(len(s["html_sha256"]), 64)
        self.assertNotIn("跨網域", warnings)
        self.assertTrue(all("Cookie" not in h and h["User-Agent"] == capture.USER_AGENT for h in Handler.seen))

    def test_cross_domain_redirect_warns(self):
        _, verdict, warnings = self.get("/cross")
        self.assertEqual(verdict, "ok")
        self.assertIn("跨網域轉址", warnings)

    def test_redirect_response_is_closed_before_return(self):
        responses = []
        get_response = capture.http.client.HTTPConnection.getresponse

        def remember_response(connection):
            response = get_response(connection)
            responses.append(response)
            self.addCleanup(response.close)
            return response

        with mock.patch.object(capture.http.client.HTTPConnection, "getresponse", remember_response):
            self.assertEqual(self.get("/same")[1], "ok")
        self.assertEqual([r.status for r in responses], [302, 200])
        self.assertTrue(all(r.isclosed() for r in responses))

    def test_redirect_target_is_checked_again(self):
        self.assertEqual(self.get("/creds")[1], "error")
        real = capture._resolve_public
        with mock.patch.object(capture, "_resolve_public",
                               side_effect=lambda parts, _: real(parts, parts.hostname == "127.0.0.1")):
            _, verdict, warnings = self.get("/cross")
        self.assertEqual(verdict, "error")
        self.assertIn("轉址目的地被拒絕", warnings)

    def test_status_codes(self):
        for path, expected in (("/403", "blocked"), ("/429", "blocked"), ("/404", "error"), ("/500", "error"),
                               ("/loop", "error"), ("/pdf", "error"), ("/bomb", "error")):
            with self.subTest(path=path):
                self.assertEqual(self.get(path)[1], expected)

    def test_soft_404(self):
        for path in ("/shop/lamps/one", "/lost"):
            s, verdict, warnings = self.get(path)
            self.assertEqual((s["status"], verdict), (200, "error"))
            self.assertIn("不是商品頁", warnings)
        _, verdict, warnings = self.get("/shop/lamps/two")
        self.assertEqual(verdict, "ok")
        self.assertIn("較上層", warnings)

    def test_connection_error(self):
        s = capture.capture_url("http://127.0.0.1:1/", timeout=3, _allow_private=True)
        self.assertEqual((s["diagnostics"]["verdict"], s["status"]), ("error", None))

    def test_encodings(self):
        expected = self.get("/ok")[0]["blocks"]
        self.assertEqual(self.get("/gzip")[0]["blocks"], expected)
        self.assertEqual(self.get("/big5")[0]["blocks"], expected)


class CommandTests(CaptureCase):
    def test_invalid_product_link_does_not_hide_later_headings(self):
        from gpk.capture_tree import _page_signals, _TreeBuilder

        builder = _TreeBuilder()
        builder.feed(page('<a href="https://[bad"><img></a><h1>Still here</h1>'))
        builder.close()
        signals = _page_signals(builder.root, URL)
        self.assertEqual(signals["h1"], 1)
        self.assertFalse(signals["cards"])

    def test_snapshot_and_log_do_not_overwrite_existing_temporary_files(self):
        source = self.dir / "source.txt"
        source.write_text("測試商品規格 " * 48, encoding="utf-8")
        neighbors = [self.dir / name for name in ("snapshot.json.tmp", "run.json.tmp")]
        for path in neighbors:
            path.write_text("existing", encoding="utf-8")
        self.cli("capture", URL, "--run", self.dir, "--text", source, "--json")
        for path in neighbors:
            self.assertEqual(path.read_text(encoding="utf-8"), "existing")
        self.assertTrue((self.dir / "snapshot.json").is_file())
        self.assertTrue((self.dir / "run.json").is_file())

    def test_user_agent_identifies_the_package(self):
        from gpk import __version__
        self.assertIn("lslabs-geo-for-ecommerce/" + __version__, capture.USER_AGENT)

    def test_text_import_and_run_log(self):
        source = self.dir / "page.txt"
        source.write_text("範例商品\n\n可用 9 小時[1]\n" + "說明文字" * 60 + "\n[1] 室溫下測得。\n", encoding="utf-8")
        run = self.dir / "run"
        for _ in range(2):
            code, out, _ = self.cli("capture", URL, "--run", run, "--text", source, "--json")
        self.assertEqual((code, json.loads(out)["diagnostics"]["verdict"]), (0, "ok"))
        snapshot = json.loads((run / "snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual([b["text"] for b in snapshot["blocks"]][:2], ["範例商品", "可用 9 小時"])
        self.assertEqual((snapshot["url"], snapshot["method"]), (URL, "file"))
        self.assertEqual(snapshot["footnotes"], [{"marker": "1", "block_id": "b0004", "scope": None}])
        log = json.loads((run / "run.json").read_text(encoding="utf-8"))
        self.assertEqual([(e["command"], e["status"]) for e in log], [("capture", 0), ("capture", 0)])
        self.assertEqual(log[0]["html_sha256"], snapshot["html_sha256"])

    def test_exit_codes(self):
        thin = self.dir / "thin.html"
        thin.write_text(page("<p>空</p>"), encoding="utf-8")
        code, _, _ = self.cli("capture", URL, "--run", self.dir / "a", "--html", thin)
        self.assertEqual(code, 3)
        self.assertTrue((self.dir / "a" / "snapshot.json").exists())
        code, out, _ = self.cli("capture", "http://127.0.0.1/", "--run", self.dir / "b", "--json")
        self.assertEqual((code, json.loads(out)["ok"]), (2, False))
        self.assertEqual(self.cli("capture", URL, "--run", self.dir, "--html", self.dir / "none.html")[0], 2)
        self.assertEqual(self.cli("blocks", "--run", self.dir / "none")[0], 2)

    def test_blocks_filters(self):
        s = self.snap("<h1>範例</h1><h2>電池</h2><p>可用 9 小時<sup>1</sup></p><h3>充電</h3><p>" + "長" * 150
                      + "</p><h2>外觀</h2><p>霧面</p>")
        capture.write_snapshot(self.dir, s)

        def ids(*argv):
            code, out, _ = self.cli("blocks", "--run", self.dir, "--json", *argv)
            self.assertEqual(code, 0)
            return [b["id"] for b in json.loads(out)["blocks"]]
        self.assertEqual(len(ids()), 7)
        self.assertEqual(ids("--grep", "霧面"), ["b0007"])
        self.assertEqual(ids("--section", "b0002"), ["b0002", "b0003", "b0004", "b0005"])
        self.assertEqual(ids("--numbers"), ["b0003"])
        self.assertEqual(ids("--numbers", "--section", "b0006"), [])
        self.assertEqual(self.cli("blocks", "--run", self.dir, "--section", "b0099")[0], 2)
        short, full = (self.cli("blocks", "--run", self.dir, *extra)[1] for extra in ([], ["--full"]))
        self.assertNotIn("長" * 121, short)
        self.assertIn("長" * 150, full)
        self.assertIn("refs=1", short)


if __name__ == "__main__":
    unittest.main()
