"""交付報告：Markdown、JSON 與單檔離線 HTML。"""
from __future__ import annotations

import html
import re

from . import chunk, common
from . import ledger as ledgers
from .common import GpkError, show_ratio
from .diagnose import CHUNK_LABELS, KIND_LABELS, issue_rows, label, table_lines
from .lint import RATIO_LABELS, lint_draft, mapped_items
from .verify import WITH_NOTES

NOT_RUN = "未執行"
STATUS_LABELS = {"supported": "有明文支持", "conflict": "來源互相矛盾", "unverified": "未證實"}
VERDICTS = {"yes": "是", "no": "否"}


# ---- 收集 ----

def mark_stale(run, item, names, *, verify=False):
    now = common.evidence_hashes(run, names, probes=verify, reader=verify and bool(item.get("reader")))
    then = item.get("evidence_sha256") or {}
    item["changed_files"] = [key for key, digest in now.items() if key not in then or then[key] != digest]
    item["stale"] = bool(item["changed_files"])


def collect(run, final, baseline):
    snapshot, ledger = ledgers.load_snapshot(run), ledgers.load_ledger(run)
    errors, _ = ledgers.check(snapshot, ledger)
    if errors:
        raise GpkError("事實帳本未通過檢查，請先執行 ledger check", common.FAILED, ledgers.reasons(errors))
    names = list(dict.fromkeys(n for n in ("original", baseline, final) if n))
    drafts = {n: common.load_draft(run, n) for n in names}
    diagnosis = common.read_json(run / "diagnosis.json", optional=True)
    if diagnosis:
        mark_stale(run, diagnosis, [])
    lints = {}
    for name in names:
        item = common.read_json(run / "lint" / f"{name}.json", optional=True)
        if item:
            mark_stale(run, item, [name])
        lints[name] = item
    verify = common.read_json(run / "verify" / "summary.json", optional=True)
    if verify:
        mark_stale(run, verify, [name for name in verify["drafts"] if name != WITH_NOTES], verify=True)
    block_paths = {b["id"]: b.get("path", "") for b in snapshot["blocks"]}
    return {
        "schema": "gpk.report/1", "generated_at": common.now(),
        "source": {k: snapshot.get(k) for k in ("url", "final_url", "title", "fetched_at", "method", "html_sha256")},
        "product": ledger.get("product") or {}, "final": final, "baseline": baseline, "drafts": drafts,
        "comparison": compare_facts(run, names, snapshot, ledger, diagnosis),
        "counts": {"blocks": len(snapshot["blocks"]), "footnotes": len(ledgers.footnote_ids(snapshot)),
                   "facts": len(ledger["facts"]),
                   "critical_conditions": sum(bool(c.get("critical")) for f in ledger["facts"] for c in f["conditions"])},
        "changes": load_changes(run, final, drafts, ledger, diagnosis),
        "facts": [{**f, "label": label(f), "path": block_paths.get(f["source"]["block_id"], "")}
                  for f in ledger["facts"]],
        "gaps": ledger.get("gaps") or [], "diagnosis": diagnosis,
        "diagnosis_stale": bool(diagnosis) and diagnosis["stale"],
        "lint": lints, "manual_maps": {n: count_maps(mapped_items(run, n, ledger, drafts[n])) for n in names},
        "verify": verify,
        "retrieval": common.read_json(run / "verify" / "retrieval.json", optional=True) if verify else None,
        "reader": common.read_json(run / "verify" / "reader.json", optional=True)
        if verify and verify.get("reader") else None,
        "probes": (common.read_json(run / "probes.json", optional=True) or {}).get("probes", []),
        "log": common.read_json(run / "run.json", optional=True) or [],
    }


def count_maps(items):
    return {"fact_count": len(items["facts"]), "condition_count": len(items["conditions"]), **items}


def compare_facts(run, names, snapshot, ledger, diagnosis):
    """逐事實對照：每份稿件裡的句子、同句缺哪些關鍵條件。由稿件即時計算，不依賴 lint 檔。"""
    results = {n: {f["id"]: f for f in lint_draft(run, n, snapshot, ledger)[1]["facts"]} for n in names}
    rows = []
    for fact in ledger["facts"]:
        row = {"fact": fact["id"], "label": label(fact), "drafts": {},
               "issues": None if diagnosis is None else [
                   i["id"] for i in diagnosis["issues"] if fact["id"] in (i.get("facts") or [i["fact"]])]}
        for name in names:
            entry = results[name][fact["id"]]
            row["drafts"][name] = {
                "sentence": entry["sentence"], "bound": entry["bound_sentence"],
                "missing": [{"text": c["text"], "position": c["position"]} for c in entry["conditions"]
                            if c["critical"] and c["position"] != "same_sentence"] if entry["present"] else []}
        rows.append(row)
    return rows


def load_changes(run, final, drafts, ledger, diagnosis):
    """讀 drafts/<final>.changes.json 並逐項核對。沒有檔案回傳 None。

    before 空白代表新增句，after 空白代表刪除句，只核對非空的一邊。
    """
    rows = common.read_json(run / "drafts" / f"{final}.changes.json", optional=True)
    if rows is None:
        return None
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise GpkError(f"{final}.changes.json 必須是物件陣列")
    facts = {f["id"] for f in ledger["facts"]}
    issues = {k for i in (diagnosis or {}).get("issues", []) for k in (i["id"], i["kind"])} | set(KIND_LABELS)
    result = []
    for row in rows:
        problems = []
        if row.get("fact") and row["fact"] not in facts:
            problems.append("帳本沒有這筆事實")
        if row.get("issue") and row["issue"] not in issues:
            problems.append("診斷沒有這個問題")
        for field, draft, name in (("before", "original", "原稿"), ("after", final, "交付稿")):
            piece = row.get(field) or ""
            if piece and piece not in drafts[draft]:
                problems.append(f"{field} 不在{name}裡")
        if not row.get("before") and not row.get("after"):
            problems.append("before 與 after 都是空的")
        result.append({**row, "verified": not problems, "problems": problems})
    return result


# ---- 共用表格 ----

def columns(data):
    """對照表的欄位：原稿分成正文與正文加註腳兩欄。"""
    return [n for name in data["drafts"] for n in ((name, WITH_NOTES) if name == "original" else (name,))]


def metrics_of(data, name):
    """某一欄的 lint 指標。正文加註腳可來自 lint --with-notes 或 verify。"""
    if name == WITH_NOTES:
        joined = (data["lint"]["original"] or {}).get("with_notes")
        if joined:
            return joined["metrics"]
        return (data["verify"] or {}).get("drafts", {}).get(WITH_NOTES, {}).get("lint")
    found = data["lint"][name]
    return found["metrics"] if found else None


def lint_rows(data):
    names = columns(data)

    def values(pick):
        return [pick(m) if m else NOT_RUN for m in (metrics_of(data, n) for n in names)]

    rows = [[title, *values(lambda m, k=key: show_ratio(m[k]))] for key, title in RATIO_LABELS.items()]
    rows.append(["查不到來源的數字", *values(lambda m: m["untraced_numbers"]["count"])])
    rows.append(["條件錯配", *values(lambda m: m["mismatch"]["count"])])
    rows.append(["限定詞遺失", *values(lambda m: show_ratio(m["qualifier_dropped"]))])
    rows.append(["稿件長度（字元）", *values(lambda m: m["length_chars"])])
    return ["指標", *(title_of(n, data) for n in names)], rows


def map_rows(data):
    return ["稿件", "指認的事實", "指認的條件", "被指認的編號"], [
        [title_of(n, data), m["fact_count"], m["condition_count"], "、".join(m["facts"] + m["conditions"]) or "無"]
        for n, m in data["manual_maps"].items()]


def limit_text(data):
    """各稿件 lint 使用的字數上限。"""
    def shown(item):
        if not item:
            return NOT_RUN
        return "未設定" if item.get("limit") is None else f"{item['limit']} 字元"

    return "稿件檢查使用的字數上限：" + "、".join(
        f"{title_of(n, data)} {shown(item)}" for n, item in data["lint"].items()) + "。"


def title_of(name, data):
    if name == WITH_NOTES:
        return "原稿（正文加註腳）"
    if name == "original":
        return "原稿（正文）"
    return f"交付稿（{name}）" if name == data["final"] else f"對照稿（{name}）"


def verify_rows(data):
    names = columns(data)
    found = (data["verify"] or {}).get("drafts", {})

    def values(pick):
        return [show_ratio(pick(found[n])) if n in found else NOT_RUN for n in names]

    rows = []
    for m in chunk.METHODS:
        rows.append([f"{CHUNK_LABELS[m]}：單題可答", *values(lambda d, m=m: d["chunks"][m]["probes"])])
        rows.append([f"{CHUNK_LABELS[m]}：成對可答", *values(lambda d, m=m: d["chunks"][m]["pairs"])])
    for m in chunk.METHODS[1:]:
        for k, words in (("top1", "前 1 段"), ("top2", "前 2 段")):
            rows.append([f"BM25 {CHUNK_LABELS[m]}{words}含完整證據", *values(lambda d, m=m, k=k: d["bm25"][m][k]["probes"])])
    return ["切法", *(title_of(n, data) for n in names)], rows


def reader_rows(data):
    scores = data["verify"]["reader"]["scores"]
    rows = [[title_of(n, data), view, show_ratio(c["correct"]), show_ratio(c["yes_correct"]),
             show_ratio(c["no_correct"]), show_ratio(c["pairs_correct"]), show_ratio(c["quote_verbatim"]),
             show_ratio(c["quote_has_value"]), sum(c["failures"].values())]
            for n in data["drafts"] for view, c in scores.get(n, {}).items()]
    return ["稿件", "切法", "判定正確", "答案為是", "答案為否", "成對皆對", "引文逐字存在", "引文含數值", "未計分"], rows


def probe_rows(data):
    """逐題表：每份稿件在單句切法是否可答，加上判讀結果。"""
    names = [n for n in columns(data) if n in ((data["retrieval"] or {}).get("drafts") or {})]
    by_id = {n: {r["id"]: r for r in data["retrieval"]["drafts"][n]} for n in names}
    replies = {(r["draft"], r["view"], r["probe"]): r for r in (data["reader"] or {}).get("rows", [])}
    views = (data["reader"] or {}).get("views", [])
    rows = []
    for probe in data["probes"]:
        row = [probe["id"], probe["question"], VERDICTS.get(probe["gold"], probe["gold"])]
        for n in names:
            item = by_id[n].get(probe["id"])
            fits = [CHUNK_LABELS[m] for m in chunk.METHODS if item and item["chunks"][m]["answerable"]]
            exempt = "干擾題，不計可答" if probe.get("kind") == "distractor" else "頁面沒有這項資料"
            notes = [exempt if item and item["fact"] is None else "可答：" + ("、".join(fits) or "無")]
            for view in views:
                reply = replies.get((n, view, probe["id"]))
                if reply:
                    said = VERDICTS.get(reply.get("verdict"), "未計分")
                    mark = {True: "對", False: "錯"}.get(reply.get("correct"), reply["outcome"])
                    notes.append(f"{view} 判讀 {said}（{mark}）")
            row.append("；".join(notes))
        rows.append(row)
    return ["題號", "問題", "正解", *(title_of(n, data) for n in names)], rows


def fact_rows(data):
    rows = []
    for f in data["facts"]:
        conditions = "；".join(f"{c['text']}{'（關鍵）' if c.get('critical') else ''}［{c['block_id']}：「{c['quote']}」］"
                              for c in f["conditions"])
        rows.append([f["id"], f["label"], conditions or "無", STATUS_LABELS.get(f["status"], f["status"]),
                     f["source"]["block_id"], f"「{f['source']['quote']}」", f["path"]])
    return ["編號", "事實", "條件與出處", "證據狀態", "區塊", "逐字引文", "頁面位置"], rows


def change_rows(data):
    return ["事實", "問題", "修改前", "修改後", "原因", "核對"], [
        [c.get("fact"), KIND_LABELS.get(c.get("issue"), c.get("issue")), 
         c.get("before") or "（新增）", c.get("after") or "（刪除）", c.get("why"),
         "已核對" if c["verified"] else "未能核對：" + "、".join(c["problems"])] for c in data["changes"]]


POSITIONS = {"same_paragraph": "在同段另一句", "elsewhere": "在別段", "absent": "沒有寫"}


def _missing_text(cell):
    if cell["sentence"] is None:
        return "—"
    return "、".join(f"{m['text']}（{POSITIONS[m['position']]}）" for m in cell["missing"]) or "無"


def _bound_text(cell):
    if cell["sentence"] is None:
        return "沒有出現"
    return {True: "同句", False: "未同句", None: "無關鍵條件"}[cell["bound"]]


def comparison_rows(data):
    """逐事實對照表。"""
    final, baseline = data["final"], data["baseline"]
    head = ["事實", "原稿正文的句子", "原稿該句缺的關鍵條件"]
    if baseline:
        head += ["對照稿的句子", "對照稿綁定"]
    rows = []
    for row in data["comparison"]:
        first = row["drafts"]["original"]
        cells = [f"{row['fact']} {row['label']}", first["sentence"] or "正文沒有", _missing_text(first)]
        for name in ([baseline] if baseline else []) + [final]:
            cell = row["drafts"][name]
            cells += [cell["sentence"] or "沒有出現", _bound_text(cell)]
        cells.append(NOT_RUN if row["issues"] is None else "、".join(row["issues"]) or "無")
        rows.append(cells)
    return [*head, "交付稿的句子", "交付稿綁定", "診斷問題"], rows


def summary_parts(data):
    """報告開頭的摘要，只列算得出來的數字。"""
    c = data["counts"]
    diagnosis = data["diagnosis"]
    yield "list", [
        f"擷取到 {c['blocks']} 個區塊，其中註腳 {c['footnotes']} 則。",
        f"帳本有 {c['facts']} 筆事實、{c['critical_conditions']} 個關鍵條件，每一筆的引文都已逐字比對到快照。",
        f"原稿診斷：{len(diagnosis['issues'])} 個問題。" if diagnosis else f"原稿診斷：{NOT_RUN}。"]
    names, found = columns(data), (data["verify"] or {}).get("drafts", {})
    metrics = [metrics_of(data, name) for name in names]
    rows = [[RATIO_LABELS[key], *(show_ratio(m[key]) if m else NOT_RUN for m in metrics)]
            for key in ("fact_retention", "critical_condition_retention", "bound_sentence")]
    rows.extend([title, *(m[key]["count"] if m else NOT_RUN for m in metrics)]
                for key, title in (("untraced_numbers", "查不到來源的數字"), ("mismatch", "條件錯配")))
    rows.extend([f"{CHUNK_LABELS[method]}成對可答",
                 *(show_ratio(found[n]["chunks"][method]["pairs"]) if n in found else NOT_RUN for n in names)]
                for method in ("sentence", "fixed80"))
    reader = (data["verify"] or {}).get("reader") or {}
    scores = reader.get("scores", {})
    rows.extend([f"判讀模型 {view}：判定正確",
                 *(show_ratio(scores[n][view]["correct"]) if n in scores else NOT_RUN for n in names)]
                for view in reader.get("views", []))
    if not scores:
        rows.append(["判讀模型", *(NOT_RUN for _ in names)])
    yield ("table", ["指標", *(title_of(n, data) for n in names)], rows)


def remaining(data):
    """交付稿仍未解決的項目。沒跑 lint 回傳 None。"""
    found = data["lint"][data["final"]]
    if not found:
        return None
    labels = {f["id"]: f["label"] for f in data["facts"]}
    metrics = found["metrics"]
    rows = [f"查不到來源的數字「{i['raw']}」（{i['context']}）" for i in metrics["untraced_numbers"]["items"]]
    rows += [f"{i['fact']} 的條件寫成別的情況：{i['sentence']}" for i in metrics["mismatch"]["items"]]
    rows += [f"{i['fact']}「{labels.get(i['fact'], '')}」少了關鍵條件「{i['text']}」" for i in found["critical_absent"]]
    rows += [f"{i['fact']} 少了限定詞「{i['qualifier']}」" for i in metrics["qualifier_dropped"]["items"]]
    rows += [f"{f['id']}「{labels.get(f['id'], '')}」沒有出現在交付稿" for f in found["facts"] if not f["present"]]
    return rows


def log_rows(data):
    return ["時間（UTC）", "命令", "狀態碼", "輸出"], [
        [e.get("at") or e.get("time") or e.get("started_at"), e.get("command"), e.get("status", e.get("exit_code")),
         "、".join(e["outputs"]) if isinstance(e.get("outputs"), dict) else ""] for e in data["log"]]


def stale_notes(data):
    notes = [f"{title_of(n, data)}的輸入有變動或缺少紀錄。檢查數字已過期，請重跑 lint。"
             for n, item in data["lint"].items() if item and item["stale"]]
    if data["verify"] and data["verify"]["stale"]:
        notes.append("快照、稿件、帳本、人工指認、題庫或結果檔有變動或缺少紀錄。驗證數字已過期，請重跑 verify。")
    if data["diagnosis_stale"]:
        notes.append("快照或帳本有變動或缺少紀錄。問題清單已過期，請重跑 diagnose。")
    return notes


# ---- 章節 ----
# 兩種報告共用同一份章節內容：("p", 文字)、("list", [文字])、("table", 表頭, 列)、("draft", 標題, 稿件)

def sections(data):
    names = list(data["drafts"])
    final = data["final"]
    if notes := stale_notes(data):
        yield "先重跑已過期的檢查", [("list", notes)]
        data = current_results(data)
    yield "本次結果摘要", list(summary_parts(data))
    yield "可直接複製的優化文案", [("draft", title_of(final, data), data["drafts"][final])]

    compare = [("columns", [(title_of(n, data), data["drafts"][n]) for n in names])]
    if not data["baseline"]:
        compare.append(("p", f"對照稿（直接請 AI 改寫的版本）：{NOT_RUN}。"))
    compare += [("p", "逐事實對照："), ("table", *comparison_rows(data))]
    yield "修改前後對照", compare

    if data["changes"] is None:
        yield "逐項修改原因", [("p", f"{NOT_RUN}：沒有提供 drafts/{final}.changes.json。")]
    else:
        yield "逐項修改原因", [("table", *change_rows(data))] if data["changes"] else [("p", "修改清單是空的。")]

    yield "事實與來源證據", [("p", f"來源：{data['source']['final_url'] or data['source']['url'] or '未記錄'}，"
                          f"擷取時間 {data['source']['fetched_at'] or '未記錄'}。"), ("table", *fact_rows(data))]

    issues = [("p", "原稿診斷：")]
    if not data["diagnosis"]:
        issues = [("p", f"原稿診斷：{NOT_RUN}。")]
    elif data["diagnosis"]["issues"]:
        issues.append(("table", *issue_rows(data["diagnosis"])))
    else:
        issues = [("p", "原稿診斷沒有發現問題。")]
    left = remaining(data)
    if left is None:
        issues.append(("p", f"交付稿檢查：{NOT_RUN}。"))
    else:
        issues.append(("p", "交付稿仍待處理的項目：" if left else "交付稿檢查沒有留下待處理項目。"))
        issues += [("list", left)] if left else []
    if data["gaps"]:
        issues += [("p", "頁面資料本身的缺口："), ("list", [g["text"] for g in data["gaps"]])]
    else:
        issues.append(("p", "帳本沒有登記資料缺口。"))
    yield "發現的問題與未解決缺口", issues

    yield "驗證結果", list(_verify_section(data))

    yield "執行紀錄", [("table", *log_rows(data))] if data["log"] else [("p", "沒有執行紀錄。")]


def _verify_section(data):
    notes = stale_notes(data)
    if notes:
        yield "list", notes
    yield "p", "稿件檢查："
    yield ("table", *lint_rows(data))
    yield "p", _notes_caveat(data)
    yield "p", ("人工指認：被指認的項目是由執行者指定對應的片段，不是程式自動比對出來的，稿件文字沒有因此更動。"
                "稿件檢查與切段驗證會把這些項目算成有寫。")
    yield ("table", *map_rows(data))
    yield "p", limit_text(data)
    if not data["verify"]:
        yield "p", f"切段與檢索驗證：{NOT_RUN}。"
        yield "p", f"判讀模型：{NOT_RUN}。"
        return
    yield "p", "切段與檢索（所需事實與條件是否在同一段）："
    yield ("table", *verify_rows(data))
    reader = data["verify"].get("reader")
    if reader:
        yield "p", (f"指定的判讀模型：{reader['reader']}／{reader['model']}（effort {reader['effort']}），"
                    f"{reader['jobs']} 個工作，{reader['unique_prompts']} 個不重複提示。")
        if reader["stopped"]:
            yield "p", f"判讀提前停止：{reader['stopped']['detail']}。未執行的題目不列入計分。"
        yield ("table", *reader_rows(data))
    else:
        yield "p", f"判讀模型：{NOT_RUN}。"
    if data["retrieval"]:
        yield "p", "逐題結果："
        yield ("table", *probe_rows(data))


def _notes_caveat(data):
    """原稿的條件常寫在註腳，只比正文會低估原稿，要在報告裡講清楚。"""
    words = "「原稿（正文）」不含註腳與補充資料。"
    if not data["diagnosis"]:
        return words + f"正文加註腳的條件完整率：{NOT_RUN}。"
    joined = data["diagnosis"]["chunks"]["main_plus_notes"]
    cells = "、".join(f"{CHUNK_LABELS[m]} {show_ratio(joined[m])}" for m in chunk.METHODS)
    return words + f"把註腳接在正文後面時，條件與數值落在同一段的比例為：{cells}。"


# ---- 輸出 ----

def heading(data):
    return data["product"].get("name") or data["source"]["title"] or "商品頁"


def fence(body):
    longest = max((len(m) for m in re.findall(r"~{3,}", body)), default=2)
    mark = "~" * max(3, longest + 1)
    return [f"{mark}markdown", body.rstrip("\n"), mark]


def to_markdown(data):
    lines = [f"# {heading(data)}：文案優化報告", ""]
    for title, parts in sections(data):
        lines += [f"## {title}", ""]
        for part in parts:
            if part[0] == "p":
                lines.append(part[1])
            elif part[0] == "list":
                lines += [f"- {' '.join(str(i).split())}" for i in part[1]]
            elif part[0] == "table":
                lines += table_lines(part[1], part[2])
            elif part[0] == "draft":
                lines += fence(part[2])
            else:
                for name, body in part[1]:
                    lines += [*([] if lines[-1] == "" else [""]), f"### {name}", "", *fence(body)]
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


STYLE = """
:root{color-scheme:light;--ink:#1d2329;--soft:#5b6670;--line:#d9dee3;--bg:#f6f7f8;--accent:#0b6b5d}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.75 system-ui,"Noto Sans TC","Microsoft JhengHei",sans-serif}
main{max-width:1200px;margin:0 auto;padding:32px 20px 64px}
h1{font-size:1.7rem;line-height:1.35;margin:0 0 4px}
h2{font-size:1.25rem;margin:40px 0 12px}
h3{font-size:1rem;margin:0 0 8px}
.meta{color:var(--soft);font-size:.9rem;overflow-wrap:anywhere}
.box{background:#fff;border:1px solid var(--line);border-radius:8px;padding:16px}
.draft{white-space:pre-wrap;overflow-wrap:anywhere;margin:0;font:inherit}
.columns{display:grid;grid-template-columns:repeat(var(--n),minmax(0,1fr));gap:16px;align-items:start}
@media(max-width:860px){.columns{grid-template-columns:minmax(0,1fr)}}
.scroll{overflow-x:auto;background:#fff;border:1px solid var(--line);border-radius:8px;margin:8px 0 16px}
table{border-collapse:collapse;width:100%;font-size:.9rem}
th,td{padding:8px 12px;text-align:left;vertical-align:top;border-bottom:1px solid var(--line);min-width:5em;max-width:24em}
td.long{min-width:15em}
td{overflow-wrap:break-word}
th{background:#eef1f3;white-space:nowrap}
tr:last-child td{border-bottom:0}
button{font:inherit;margin-top:12px;padding:6px 16px;border:1px solid var(--accent);border-radius:6px;background:#fff;color:var(--accent);cursor:pointer}
@media print{button{display:none}body{background:#fff}}
"""
SCRIPT = """
document.querySelectorAll("button[data-copy]").forEach(function(b){b.addEventListener("click",function(){
var t=document.getElementById(b.dataset.copy),r=document.createRange();r.selectNodeContents(t);
var s=getSelection();s.removeAllRanges();s.addRange(r);
b.textContent=document.execCommand("copy")?"已複製":"已選取，請按 Ctrl+C";});});
"""


def _td(value):
    shown = str(value if value not in (None, "") else "—")
    opening = '<td class="long">' if len(shown) > 24 else "<td>"
    return f"{opening}{html.escape(shown)}</td>"


def to_html(data):
    esc = html.escape
    out = [f"<h1>{esc(heading(data))}：文案優化報告</h1>",
           f"<p class=\"meta\">{esc(data['source']['final_url'] or data['source']['url'] or '')}<br>"
           f"產生時間 {esc(data['generated_at'])}</p>"]
    for title, parts in sections(data):
        out.append(f"<section><h2>{esc(title)}</h2>")
        for part in parts:
            if part[0] == "p":
                out.append(f"<p>{esc(part[1])}</p>")
            elif part[0] == "list":
                out.append("<ul>" + "".join(f"<li>{esc(str(i))}</li>" for i in part[1]) + "</ul>")
            elif part[0] == "table":
                head = "".join(f"<th>{esc(str(h))}</th>" for h in part[1])
                body = "".join("<tr>" + "".join(map(_td, row))
                               + "</tr>" for row in part[2])
                out.append(f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')
            elif part[0] == "draft":
                out.append(f'<div class="box"><div class="draft" id="final">{esc(part[2].strip())}</div></div>'
                           '<button type="button" data-copy="final">複製文案</button>')
            else:
                out.append(f'<div class="columns" style="--n:{len(part[1])}">' + "".join(
                    f'<article class="box"><h3>{esc(name)}</h3><div class="draft">{esc(body.strip())}</div></article>'
                    for name, body in part[1]) + "</div>")
        out.append("</section>")
    return ('<!DOCTYPE html>\n<html lang="zh-Hant"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{esc(heading(data))}：文案優化報告</title><style>{STYLE}</style></head>"
            f"<body><main>{''.join(out)}</main><script>{SCRIPT}</script></body></html>\n")


def current_results(data):
    view = dict(data)
    if data["verify"] and data["verify"]["stale"]:
        view.update(verify=None, reader=None, retrieval=None)
    if data["diagnosis_stale"]:
        view.update(diagnosis=None, diagnosis_stale=False)
    view["lint"] = {name: item if item and not item["stale"] else None for name, item in data["lint"].items()}
    return view


def cmd_report(args):
    run = common.run_dir(args)
    data = collect(run, common.safe_name(args.final), args.baseline and common.safe_name(args.baseline))
    data["remaining"] = remaining(current_results(data))
    outputs = [common.write_json(run / "report.json", data), common.write_text(run / "report.md", to_markdown(data)),
               common.write_text(run / "report.html", to_html(data))]
    skipped = [name for name, item in (("diagnose", data["diagnosis"]), ("lint", data["lint"][args.final]),
                                       ("verify", data["verify"]), ("判讀模型", data["reader"]),
                                       ("修改原因", data["changes"] is not None)) if not item]
    unverified = sum(not c["verified"] for c in data["changes"] or [])
    lines = [f"已寫入 {o}" for o in outputs] + ([f"未執行：{'、'.join(skipped)}"] if skipped else [])
    lines += [f"有 {unverified} 項修改原因未能核對"] if unverified else []
    lines += stale_notes(data)
    common.emit(args, {"ok": True, "outputs": [str(o) for o in outputs], "not_run": skipped,
                       "unverified_changes": unverified, "stale": stale_notes(data)}, lines)
    common.record(run, "report", [run / "facts.json", *(run / "drafts" / f"{n}.md" for n in data["drafts"])], outputs,
                  final=args.final, baseline=args.baseline)
    return common.OK


def register(sub, common_args):
    one = sub.add_parser("report", parents=[common_args], help="產生交付報告")
    one.add_argument("--final", required=True, metavar="NAME", help="交付稿名稱")
    one.add_argument("--baseline", metavar="NAME", help="對照稿名稱，通常是直接請 AI 改寫的版本")
    one.set_defaults(func=cmd_report)
