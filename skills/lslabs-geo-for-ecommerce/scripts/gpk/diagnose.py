"""原稿診斷。

以「主文中的每一次出現」為單位：讀者或模型看到主文這一句時，條件在不在。主文是
範圍內不是註腳、也沒有列為補充資料（scope.note_block_ids）的區塊。另外計算切段後還剩多少可用證據。
"""
from __future__ import annotations

from typing import NamedTuple

from . import chunk, common, text
from . import ledger as ledgers
from .common import ratio, show_ratio
from .lint import Hit, Locator, missing_qualifier

KIND_LABELS = {
    "split_condition": "關鍵條件不在數值旁",
    "ambiguous_number": "數字有歧義",
    "footnote_only": "只寫在註腳或補充資料",
    "bare_marker": "註腳記號對不到內容",
    "qualifier_risk": "限定詞風險",
    "unresolved_footnote": "註腳對不上",
    "gap": "資料缺口",
}
SUGGESTIONS = {
    "split_condition": "把條件寫回數字所在句",
    "ambiguous_number": "讓每個數字在同一句內帶上能區分的條件或主體",
    "footnote_only": "需要被引用的話，在主文補一句含數值與條件的完整敘述",
    "bare_marker": "找出記號對應的說明並寫回同一句；找不到就登記為缺口",
    "qualifier_risk": "在數字旁保留限定詞，並寫明成立條件",
    "unresolved_footnote": "回原頁確認這個記號的說明，必要時用 ledger init --add-notes 加入，列為補充資料",
    "gap": "原廠資料本身有矛盾或缺依據。交付稿只能照原文保留並在修改紀錄標出，或不寫；不要自行挑選或補充。",
}
SEVERITIES = ("high", "medium", "low")
SEVERITY_LABELS = {"high": "高", "medium": "中", "low": "低"}
PLACE_LABELS = {"same_sentence": "同句", "same_block": "同區塊", "footnote": "只在註腳或補充資料", "other_block": "在別的區塊"}
FOUND_LABELS = {"source": "引文來源", "mention": "mentions", "same_value": "同值比對"}
CHUNK_LABELS = {"whole": "整份", "paragraph": "段落", "sentence": "單句",
                "fixed80": "固定 80 字元", "fixed160": "固定 160 字元"}


def says_any(where, words, span):
    """這一段有沒有寫出任一個說法（限定詞用）。"""
    return any(text.contains(where.draft[span.start:span.end], w, fold=True) for w in words)


def complete_in(where, fid, cids, span, words=()):
    """一段文字內是否同時有這個數值與這些條件（以及限定詞）。

    寫錯對象的數值不算證據；只寫在同組別筆事實句子裡的條件也不算（見
    Locator.borrowed_from）。
    """
    wrong = {m["at"] for m in where.mismatches[fid] if m["kind"] == "wrong_binding"}

    def visible(hits):
        return any(span.start <= h.start and h.end <= span.end for h in hits)

    return (visible([v for v in where.values[fid] if v.start not in wrong])
            and all(visible(where.conditions[fid][c]) for c in cids)
            and (not words or says_any(where, words, span)))


class Occurrence(NamedTuple):
    """某筆事實在主文的一次出現。"""
    fact: str
    block: dict
    where: Locator
    value: Hit
    found_by: str  # source｜mention｜same_value

    @property
    def sentence(self):
        return self.where.sentence_of(self.value).text


def main_blocks(snapshot, ledger):
    notes = ledgers.note_ids(snapshot, ledger)
    return [b for b in ledgers.scope_blocks(snapshot, ledger) if b["id"] not in notes]


def occurrences(snapshot, ledger):
    """事實在主文的所有出現處。

    引文或 mentions 指明屬於某筆事實的數字只算那筆；沒有指明時，同值的每筆事實
    都算候選。
    """
    found = []
    for block in main_blocks(snapshot, ledger):
        where = Locator(block["text"], ledger)
        claims = {}
        for fact in ledger["facts"]:
            entries = [("source", fact["source"]), *(("mention", m) for m in fact.get("mentions") or [])]
            for how, entry in entries:
                if entry["block_id"] != block["id"]:
                    continue
                quoted = ledgers.locate(block["text"], entry["quote"])
                hits = [h for h in where.values[fact["id"]] if ledgers.inside((h.start, h.end), quoted)]
                if not hits and (not fact.get("value") or entry.get("shorthand") is True):
                    hits = [Hit(a, b, "quote") for a, b in quoted]
                if not hits and how == "mention":
                    hits = [Hit(a, b, "mention") for a, b in ledgers.mention_spans(block["text"], fact, entry["quote"])]
                for hit in hits:
                    claims.setdefault((hit.start, hit.end), {}).setdefault(fact["id"], (how, hit))
        for owners in claims.values():
            found += [Occurrence(fid, block, where, hit, how) for fid, (how, hit) in owners.items()]
        for fid, hits in where.values.items():
            found += [Occurrence(fid, block, where, hit, "same_value") for hit in hits
                      if (hit.start, hit.end) not in claims and not _overlaps_claim(hit, claims, fid)]
    order = {b["id"]: i for i, b in enumerate(snapshot["blocks"])}
    return sorted(found, key=lambda o: (order[o.block["id"]], o.value.start, o.fact))


def _overlaps_claim(hit, claims, fid):
    """無數值事實的關鍵詞範圍可能與自己的引文重疊，不要重複計。"""
    return any(fid in owners and hit.start < end and start < hit.end for (start, end), owners in claims.items())


def _place(seen, condition, notes):
    """條件相對於這次出現的位置。"""
    if seen.where.position(seen.fact, condition["id"], seen.value) == "same_sentence":
        return "same_sentence"
    here = condition["block_id"] == seen.block["id"]
    if here and text.contains(seen.sentence, condition["quote"]):
        return "same_sentence"
    if here or seen.where.conditions[seen.fact][condition["id"]]:
        return "same_block"
    return "footnote" if condition["block_id"] in notes else "other_block"


class _Issues:
    def __init__(self):
        self.items, self._seen = [], {}

    def add(self, kind, severity, detail, fact=None, source=(None, ""), **extra):
        """同一筆事實在別的區塊有一模一樣的句子時併成一項。"""
        block, sentence = source
        key = (kind, fact, text.normalize(sentence), detail)
        if sentence and key in self._seen:
            where = self._seen[key]["where"]
            if block != where["block_id"] and block not in where.get("also_in", []):
                where.setdefault("also_in", []).append(block)
            return
        item = {"kind": kind, "fact": fact, "severity": severity, "where": {"block_id": block, "sentence": sentence},
                "detail": detail, "suggestion": SUGGESTIONS[kind], **extra}
        self._seen[key] = item
        self.items.append(item)

    def ranked(self):
        """依嚴重度排序後編號，同級維持頁面順序。"""
        items = sorted(self.items, key=lambda i: SEVERITIES.index(i["severity"]))
        return [{"id": f"i{n:02d}", **item} for n, item in enumerate(items, 1)]


def diagnose(snapshot, ledger):
    notes = ledgers.note_ids(snapshot, ledger)
    facts = {f["id"]: f for f in ledger["facts"]}
    issues, seen, entries = _Issues(), occurrences(snapshot, ledger), []
    for fid, fact in facts.items():
        entry = {"id": fid, "label": label(fact), "source_block": fact["source"]["block_id"], "occurrences": []}
        # 同一句裡同一數值寫兩次（12+12）只算一處
        mine = list({(o.block["id"], o.where.sentence_of(o.value).start): o
                     for o in reversed(seen) if o.fact == fid}.values())[::-1]
        for occurrence in mine:
            places = [{"id": c["id"], "text": c["text"], "critical": bool(c.get("critical")),
                       "block_id": c["block_id"], "place": _place(occurrence, c, notes)} for c in fact["conditions"]]
            entry["occurrences"].append({"block_id": occurrence.block["id"], "sentence": occurrence.sentence,
                                         "found_by": occurrence.found_by, "conditions": places})
            _split(issues, fact, occurrence, places)
            _qualifier(issues, fact, occurrence, places)
        if not mine:
            issues.add("footnote_only", "medium", f"「{label(fact)}」只出現在註腳或補充資料，主文沒有這筆資料；只摘錄主文時它不存在",
                       fid, (fact["source"]["block_id"], fact["source"]["quote"]))
        entries.append(entry)
    missing = {(e["id"], o["block_id"], o["sentence"]): _missing(o["conditions"])
               for e in entries for o in e["occurrences"]}
    _same_number(issues, facts, seen, missing)
    _same_group(issues, facts, seen)
    _markers(issues, snapshot, ledger, facts, seen)
    for gap in ledger.get("gaps") or []:
        issues.add("gap", "low", gap["text"], source=(gap.get("block_id") or None, ""), gap_kind=gap["kind"])
    main, extra = ledgers.original_texts(snapshot, ledger)
    return {"schema": "gpk.diagnosis/1", "facts": entries, "issues": issues.ranked(),
            "chunks": {"main": completeness(main, ledger),
                       "main_plus_notes": completeness(ledgers.join_notes(main, extra), ledger)}}


def label(fact):
    head = " ".join(p.strip() for p in (fact.get("subject") or "", fact.get("attribute") or "") if p.strip())
    figure = f"{fact.get('qualifier') or ''} {fact.get('value') or ''} {fact.get('unit') or ''}".strip()
    return " ".join(p for p in (head, figure) if p) or fact["id"]


def _missing(places):
    """不在這一句的關鍵條件。"""
    return [p for p in places if p["critical"] and p["place"] != "same_sentence"]


def _split(issues, fact, seen, places):
    gone = [p for p in _missing(places) if p["place"] != "same_block"]
    if not gone:
        return
    parts = "；".join(f"「{p['text']}」{PLACE_LABELS[p['place']]}（{p['block_id']}）" for p in gone)
    issues.add("split_condition", "high", f"「{label(fact)}」這一句沒有關鍵條件：{parts}", fact["id"],
               (seen.block["id"], seen.sentence), missing=gone)


def _qualifier(issues, fact, seen, places):
    qualifier = fact.get("qualifier")
    if not qualifier:
        return
    if missing_qualifier(qualifier, seen.sentence, fact.get("qualifier_aliases")):
        issues.add("qualifier_risk", "medium", f"「{label(fact)}」在主文這一句沒有限定詞「{qualifier}」", fact["id"],
                   (seen.block["id"], seen.sentence))
    elif _missing(places):
        issues.add("qualifier_risk", "medium",
                   f"「{label(fact)}」帶有限定詞「{qualifier}」，但成立條件不在同一句，單獨摘走會被當成一般表現",
                   fact["id"], (seen.block["id"], seen.sentence))


def _same_number(issues, facts, seen, missing):
    """主文同一個數字可能是好幾筆事實，而句子分不出是哪一筆。"""
    spots = {}
    for o in seen:
        if facts[o.fact].get("value"):
            spots.setdefault((o.block["id"], o.value.start, o.value.end), []).append(o)
    for (block_id, _, _), owners in spots.items():
        clear = [o for o in owners if any(c.get("critical") for c in facts[o.fact]["conditions"])
                 and not missing[o.fact, block_id, o.sentence]]
        if len(owners) < 2 or len(clear) == 1:
            continue
        names = "、".join(f"{o.fact} {label(facts[o.fact])}" for o in owners)
        issues.add("ambiguous_number", "high", f"這個數字可能是 {len(owners)} 筆事實中的任一筆：{names}", owners[0].fact,
                   (block_id, owners[0].sentence), facts=[o.fact for o in owners])


def _same_group(issues, facts, seen):
    """同群組的不同數值寫在同一句，句中沒有可區分的條件。"""
    lines = {}
    for o in seen:
        if facts[o.fact].get("group"):
            key = (facts[o.fact]["group"], o.block["id"], o.where.sentence_of(o.value).start)
            lines.setdefault(key, {}).setdefault(o.fact, o)
    for (group, block_id, _), mates in lines.items():
        if len({(o.value.start, o.value.end) for o in mates.values()}) < 2:
            continue
        shared = set.intersection(*(ledgers.critical_texts(facts[f]) for f in mates))
        bare = [f for f, o in mates.items() if not any(
            o.where.position(f, c["id"], o.value) == "same_sentence" for c in facts[f]["conditions"]
            if c.get("critical") and text.normalize(c["text"], fold=True) not in shared)]
        if len(bare) > 1:
            issues.add("ambiguous_number", "high", f"群組 {group} 的數值寫在同一句，句中沒有可區分的條件："
                       + "、".join(f"{f} {label(facts[f])}" for f in bare), bare[0],
                       (block_id, mates[bare[0]].sentence), facts=bare)


def _markers(issues, snapshot, ledger, facts, seen):
    """註腳記號對不到唯一內容，每個（區塊、記號）最多報一次。

    區塊內有帳本數值時列 bare_marker，否則列 unresolved_footnote。refs 只記到區塊，
    分不出記號屬於哪一句，所以句子欄列出該區塊所有含數字的句子。
    """
    in_scope = set(ledger["scope"]["block_ids"])
    for block in main_blocks(snapshot, ledger):
        refs = [str(m) for m in block.get("refs") or []]
        mine = list(dict.fromkeys(o.fact for o in seen if o.block["id"] == block["id"] and facts[o.fact].get("value")))
        numbered = [s.text for s in text.sentences(block["text"])
                    if any(n.countable for n in text.numeric_expressions(s.text))]
        for marker in dict.fromkeys(refs + ledgers.loose_symbols(block["text"])):
            found = ledgers.note_candidates(snapshot, block, marker, in_scope)
            if len(found) == 1 or ledgers.explained_inline(block["text"], marker):
                continue
            state = f"有 {len(found)} 個候選（{'、'.join(found)}）" if found else "找不到對應的說明"
            if mine and numbered:
                issues.add("bare_marker", "medium", f"數值旁有註腳記號「{marker}」，{state}", mine[0],
                           (block["id"], " ／ ".join(numbered)), marker=marker, facts=mine)
            else:
                issues.add("unresolved_footnote", "low", f"註腳記號「{marker}」{state}",
                           source=(block["id"], text.normalize(block["text"])[:80]), marker=marker)


def completeness(passage, ledger):
    """各切法下，有關鍵條件的事實有多少能在同一段內湊齊數值與條件。"""
    where = Locator(passage, ledger)
    targets = [f for f in where.facts if where.critical(f)]
    result = {}
    for method in chunk.METHODS:
        pieces = chunk.chunk(passage, method)
        done = [f for f in targets if any(complete_in(where, f, where.critical(f), p) for p in pieces)]
        result[method] = {**ratio(len(done), len(targets)), "incomplete": [f for f in targets if f not in done]}
    return result


def cell(value):
    """Markdown 表格儲存格。"""
    return " ".join(str(value if value is not None else "").split()).replace("|", "\\|") or "—"


def table_lines(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    return lines + ["| " + " | ".join(cell(c) for c in row) + " |" for row in rows]


def issue_rows(result):
    rows = []
    for i in result["issues"]:
        blocks = "、".join(b for b in [i["where"]["block_id"], *i["where"].get("also_in", [])] if b)
        rows.append([i["id"], SEVERITY_LABELS[i["severity"]], KIND_LABELS[i["kind"]], i["fact"], blocks,
                     i["where"]["sentence"], i["detail"], i["suggestion"]])
    return ["編號", "嚴重度", "類型", "事實", "區塊", "句子", "說明", "處理方向"], rows


def to_markdown(result):
    lines = ["# 原稿診斷", "", f"事實 {len(result['facts'])} 筆，發現 {len(result['issues'])} 個問題。", "", "## 問題清單", ""]
    lines += table_lines(*issue_rows(result)) if result["issues"] else ["沒有發現問題。"]
    lines += ["", "## 主文出現處與條件的距離", ""]
    rows = []
    for f in result["facts"]:
        for o in f["occurrences"]:
            places = "；".join(f"{c['text']}{'（關鍵）' if c['critical'] else ''}：{PLACE_LABELS[c['place']]}（{c['block_id']}）"
                              for c in o["conditions"])
            rows.append([f["id"], f["label"], o["block_id"], o["sentence"], FOUND_LABELS[o["found_by"]], places or "無條件"])
        if not f["occurrences"]:
            rows.append([f["id"], f["label"], "主文沒有", "", "", f"來源在 {f['source_block']}"])
    lines += table_lines(["事實", "內容", "主文區塊", "句子", "定位方式", "條件位置"], rows)
    lines += ["", "## 切段後的條件完整率", "", "有關鍵條件的事實中，數值與全部關鍵條件落在同一段的比例。", ""]
    lines += table_lines(["切法", "只看正文", "正文加註腳"],
                         [[CHUNK_LABELS[m], show_ratio(result["chunks"]["main"][m]),
                           show_ratio(result["chunks"]["main_plus_notes"][m])] for m in chunk.METHODS])
    return "\n".join(lines) + "\n"


def cmd_diagnose(args):
    run = common.run_dir(args)
    snapshot, ledger = ledgers.load_checked(run)
    result = diagnose(snapshot, ledger)
    result["facts_sha256"] = common.sha_file(run / "facts.json")
    result["evidence_sha256"] = common.evidence_hashes(run)
    outputs = [common.write_json(run / "diagnosis.json", result),
               common.write_text(run / "diagnosis.md", to_markdown(result))]
    if not (run / "drafts" / "original.md").exists():
        outputs += ledgers.write_original(run, snapshot, ledger)[0]
    counts = {}
    for item in result["issues"]:
        counts[item["kind"]] = counts.get(item["kind"], 0) + 1
    lines = [f"事實 {len(result['facts'])} 筆，問題 {len(result['issues'])} 個"]
    lines += [f"  {KIND_LABELS[k]}：{n}" for k, n in counts.items()]
    lines += [f"  {CHUNK_LABELS[m]}條件完整：{show_ratio(result['chunks']['main'][m])}" for m in chunk.METHODS]
    common.emit(args, result, lines + [f"已寫入 {run / 'diagnosis.md'}"])
    common.record(run, "diagnose", [run / "snapshot.json", run / "facts.json"], outputs)
    return common.OK


def register(sub, common_args):
    one = sub.add_parser("diagnose", parents=[common_args], help="診斷原稿")
    one.set_defaults(func=cmd_diagnose)
