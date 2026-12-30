"""事實帳本：骨架產生、讀取與不變條件檢查。"""
from __future__ import annotations

import argparse
import re
from itertools import combinations

from . import common, text
from .common import GpkError
from .measurements import (
    _count_spans,
    _header_match,
    _match_spans,
    _value_problem,
    counter_class,
    locate,
    mention_spans,
    value_in,
    value_spans,
)

SCHEMA = "gpk.ledger/1"
CONDITION_KINDS = {"mode", "threshold", "setup", "scope", "accessory", "exclusion", "test"}
STATUSES = {"supported", "conflict", "unverified"}
GAP_KINDS = {"no_evidence", "unresolved_footnote", "conflict", "ambiguous"}


# ---- 快照 ----

def load_snapshot(run):
    snapshot = common.read_json(run / "snapshot.json")
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("blocks"), list):
        raise GpkError("snapshot.json 缺少 blocks 陣列")
    return snapshot


def block_table(snapshot):
    return {b["id"]: b for b in snapshot["blocks"]}


def footnote_ids(snapshot):
    """所有屬於註腳的區塊 id。"""
    ids = {b["id"] for b in snapshot["blocks"] if b.get("kind") == "footnote"}
    return ids | {f["block_id"] for f in snapshot.get("footnotes") or [] if f.get("block_id")}


def note_ids(snapshot, ledger):
    """註腳與補充資料的區塊 id：註腳，加上 scope.note_block_ids 指定的區塊。

    範圍內不在這個集合的區塊就是主文，所有模組都以此為準。
    """
    return footnote_ids(snapshot) | set(ledger["scope"].get("note_block_ids") or [])



SYMBOLS = re.compile(r"(?<![\d*])(?:\*+|※+|†+|‡+)|(?<=\d)(?:\*+|※+|†+|‡+)(?!\d)")


def note_candidates(snapshot, block, marker, in_scope=()):
    """這個區塊的這個記號指到哪些註腳區塊。只有一個才算對上。

    優先取 scope 等於該區塊 section 的註腳，其次取全頁共用（scope 為 null）的。文字
    相同的註腳視為同一則；候選中已有納入範圍（in_scope）的，就以它為準。
    """
    found = [f for f in snapshot.get("footnotes") or [] if str(f.get("marker")) == str(marker) and f.get("block_id")]
    local = [f["block_id"] for f in found if f.get("scope") and f["scope"] == block.get("section")]
    shared = [f["block_id"] for f in found if not f.get("scope")]
    table, different = block_table(snapshot), {}
    candidates = [i for i in dict.fromkeys(local or shared) if i in table]
    inside_scope = [i for i in candidates if i in in_scope]
    if inside_scope:
        return inside_scope[:1]
    for block_id in candidates:
        different.setdefault(text.normalize(table[block_id]["text"]), block_id)
    return list(different.values())


def explained_inline(passage, marker):
    """記號的說明是否就寫在同一個區塊裡（主文與註腳混在一起）。"""
    if not marker.isalnum():
        one = re.escape(marker[0])
        spots = list(re.finditer(rf"(?<!{one}){re.escape(marker)}(?!{one})", passage))
        return any(re.match(r"\s*[^\s\d，。、；,.;]", passage[m.end():]) and re.search(r"[\s。；;]$", passage[:m.start()])
                   for m in spots[1:])
    return bool(re.search(rf"(?:^|[\s。；;])(?:註|注|※|\[|\(|（)?\s*{re.escape(marker)}\s*[\])）.．、:：]\s*\D", passage))


def loose_symbols(passage):
    """文字中的 *、※、†。開頭的記號是註腳自己的標示，不算引用。"""
    return list(dict.fromkeys(m.group() for m in SYMBOLS.finditer(passage) if passage[:m.start()].strip()))


def resolve_notes(snapshot, block_ids, extra_notes=(), excluded=()):
    """回傳（確定對上的註腳區塊 id，需要人判斷的候選）。

    extra_notes 是另外指定的補充資料區塊；excluded 是使用者移除過、不再自動帶入的區塊。
    """
    chosen, table = set(block_ids), block_table(snapshot)
    notes, resolved, unclear = footnote_ids(snapshot) | set(extra_notes), set(), []
    for block in snapshot["blocks"]:
        if block["id"] not in chosen or block["id"] in notes:
            continue
        refs = [str(r) for r in block.get("refs") or []]
        for marker in refs or loose_symbols(block["text"]):
            if explained_inline(block["text"], marker):
                continue
            found = note_candidates(snapshot, block, marker, chosen)
            if any(i in chosen for i in found):
                continue
            if refs and len(found) == 1 and _in_zone(table[found[0]]):
                resolved.add(found[0])
                continue
            others = found or [f["block_id"] for f in snapshot.get("footnotes") or []
                               if str(f.get("marker")) == marker and f.get("block_id")]
            others += [b["id"] for b in snapshot["blocks"] if b["id"] in notes and not marker.isalnum()
                       and b["text"].lstrip().startswith(marker)]
            targets = dict.fromkeys(others) or [None]
            unclear.extend({"for_block": block["id"], "marker": marker, "block_id": target,
                            "text": table[target]["text"][:80] if target in table else ""}
                           for target in targets if target not in chosen and target not in excluded)
    return [b["id"] for b in snapshot["blocks"] if b["id"] in resolved - set(excluded)], unclear


def scope_blocks(snapshot, ledger, with_refs=True):
    """帳本範圍內的區塊，依頁面順序。"""
    scope = ledger["scope"]
    ids = set(scope["block_ids"])
    if with_refs:
        ids |= set(resolve_notes(snapshot, ids, scope.get("note_block_ids") or [],
                                 scope.get("excluded_block_ids") or [])[0])
    return [b for b in snapshot["blocks"] if b["id"] in ids]


def original_texts(snapshot, ledger):
    """回傳（主文，註腳與補充資料），每區塊一行。"""
    notes = note_ids(snapshot, ledger)
    blocks = scope_blocks(snapshot, ledger)
    def line(b):
        return " ".join(b["text"].split())

    main = [line(b) for b in blocks if b["id"] not in notes]
    rest = [line(b) for b in blocks if b["id"] in notes]
    return "\n".join(main) + "\n", ("\n".join(rest) + "\n" if rest else "")


def join_notes(main, notes):
    """「正文加註腳」的唯一做法：註腳接在正文後面。lint、diagnose、verify 共用。"""
    return main.rstrip("\n") + "\n" + notes if notes.strip() else main


def _in_zone(block):
    return block.get("zone") in common.CONTENT_ZONES


def select_blocks(snapshot, section=None, blocks=None, grep=None, all_zones=False):
    """依條件選區塊；多個條件取聯集，全空則選整頁。能確定對上的註腳自動納入。

    section、grep 與整頁預設只取 zone 為 main 或 unknown 的區塊。
    """
    table = block_table(snapshot)
    chosen = set()
    if blocks:
        wanted = _split_ids(blocks)
        missing = [b for b in wanted if b not in table]
        if missing:
            raise GpkError(f"快照裡沒有這些區塊：{', '.join(missing)}")
        chosen |= set(wanted)
    if section:
        if section not in table:
            raise GpkError(f"快照裡沒有這個區塊：{section}")
        chosen |= {b["id"] for b in snapshot["blocks"] if _under(b, section, table) and (all_zones or _in_zone(b))}
    if grep:
        chosen |= {b["id"] for b in snapshot["blocks"]
                   if (all_zones or _in_zone(b)) and text.contains(b["text"], grep, fold=True)}
    if not (blocks or section or grep):
        chosen = {b["id"] for b in snapshot["blocks"] if all_zones or _in_zone(b)}
    if not chosen:
        raise GpkError("選定範圍沒有任何區塊", common.FAILED)
    chosen |= set(resolve_notes(snapshot, chosen)[0])
    return [b["id"] for b in snapshot["blocks"] if b["id"] in chosen]


def _under(block, section, table):
    seen = set()
    current = block["id"]
    while current and current not in seen:
        if current == section:
            return True
        seen.add(current)
        current = (table.get(current) or {}).get("section")
    return False


# ---- 檢查 ----

def load_ledger(run):
    ledger = common.read_json(run / "facts.json")
    if not isinstance(ledger, dict):
        raise GpkError("facts.json 最外層必須是物件")
    return ledger


class _Report:
    def __init__(self):
        self.errors, self.warnings = [], []

    def error(self, where, field, reason):
        self.errors.append({"where": where, "field": field, "reason": reason})

    def warn(self, where, field, reason):
        self.warnings.append({"where": where, "field": field, "reason": reason})


def check(snapshot, ledger):
    """檢查全部不變條件，回傳 (errors, warnings)。"""
    out = _Report()
    table = block_table(snapshot)
    if ledger.get("schema") != SCHEMA:
        out.error("facts.json", "schema", f"應為 {SCHEMA}，實際為 {ledger.get('schema')!r}")
    scope = ledger.get("scope")
    ids = scope.get("block_ids") if isinstance(scope, dict) else None
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
        scope = scope if isinstance(scope, dict) else {}
        out.error("scope", "block_ids", "沒有指定範圍")
        ids = []
    for block_id in ids:
        if block_id not in table:
            out.error("scope", "block_ids", f"快照裡沒有區塊 {block_id}")

    _check_scope_lists(out, scope, ids)
    facts = ledger.get("facts")
    if not isinstance(facts, list) or not all(isinstance(f, dict) for f in facts):
        out.error("facts", "facts", "必須是物件陣列")
        return out.errors, out.warnings
    if not facts:
        out.error("facts", "facts", "沒有任何事實")
    seen = set()
    for number, fact in enumerate(facts, 1):
        _check_fact(out, table, fact, f"第 {number} 筆事實", seen)
    malformed = {"id", "conditions", "source", "mentions", "block_id", "group", "text", "aliases"}
    if any(e["field"] in malformed or e["field"].endswith(".block_id") for e in out.errors):
        return out.errors, out.warnings  # 結構不完整，後面的檢查沒有意義
    _check_groups(out, facts)
    selected = set(ids)
    _check_ignored(out, table, ledger, selected)
    _check_gaps(out, ledger)
    _check_wording(out, facts)
    for owner, field, block_id in citations(facts):
        if block_id not in selected:
            out.error(owner, field, f"引文所在的區塊 {block_id} 不在範圍內，請核對來源後用 ledger init --add 加入")
    _check_coverage(out, table, ledger, [i for i in ids if i in table])
    return out.errors, out.warnings


def _check_scope_lists(out, scope, ids):
    for field in ("note_block_ids", "excluded_block_ids"):
        listed = scope.get(field) or []
        if not isinstance(listed, list) or not all(isinstance(i, str) for i in listed):
            out.error("scope", field, "必須是區塊 id 的陣列")
            scope[field] = []
    for block_id in scope.get("note_block_ids") or []:
        if block_id not in ids:
            out.error("scope", "note_block_ids", f"區塊 {block_id} 不在 block_ids 裡")


def citations(facts):
    """逐一列出引文指到的區塊：(事實或條件, 欄位, 區塊 id)。"""
    for fact in facts:
        yield fact.get("id"), "source.block_id", (fact.get("source") or {}).get("block_id")
        for index, mention in enumerate(fact.get("mentions") or []):
            yield fact.get("id"), f"mentions[{index}].block_id", mention.get("block_id")
        for condition in fact.get("conditions") or []:
            yield f"{fact.get('id')}.{condition.get('id')}", "block_id", condition.get("block_id")


def wordings(condition):
    """用來定位條件的說法：[(種類, 說法)]。只有一個字的說法會誤中別的詞，不用。"""
    listed = [("text", condition["text"]), *(("alias", a) for a in condition.get("aliases") or []),
              ("quote", condition.get("quote") or "")]
    return [(kind, words) for kind, words in listed if len(text.normalize(words)) > 1]


def _check_wording(out, facts):
    """條件說法的提醒：太短、與自己的引文對不上、同組內互相包含。"""
    groups = {}
    for fact in facts:
        for c in fact["conditions"]:
            spot, said = f"{fact['id']}.{c['id']}", [c["text"], *(c.get("aliases") or [])]
            short = [w for w in said if len(text.normalize(w)) <= 1]
            if short:
                out.warn(spot, "text／aliases", f"「{'、'.join(short)}」只有一個字，容易誤中別的詞，定位時不使用。"
                                                "請改成兩字以上的說法，例如連同欄名或「模式」「段」一起寫")
            if c.get("critical") and not any(text.contains(c["quote"], w, fold=True) for w in said):
                out.warn(spot, "text", "text 與 aliases 都不在自己的 quote 裡，是改寫過的說法；稿件沿用原文時會靠 quote 對上")
            if fact.get("group"):
                groups.setdefault(fact["group"], []).append((fact["id"], spot, said))
    for entries in groups.values():
        for (fact_a, a, said_a), (fact_b, b, said_b) in combinations(entries, 2):
            pairs = {(x, y) if len(x) < len(y) else (y, x) for x in said_a for y in said_b
                     if len(text.normalize(x)) > 1 and len(text.normalize(y)) > 1
                     and text.normalize(x, True) != text.normalize(y, True)
                     and (text.contains(x, y, fold=True) or text.contains(y, x, fold=True))}
            if fact_a != fact_b and pairs:
                detail = "、".join(f"「{x}」包含在「{y}」內" for x, y in sorted(pairs))
                out.warn(f"{a}、{b}", "text／aliases", f"同組條件的說法互相包含：{detail}。只出現在較長說法裡時算較長的那個條件")


def _check_quote(out, table, where, prefix, source):
    """引文必須逐字存在於指定區塊。"""
    block_id, quote = source.get("block_id"), source.get("quote")
    if not isinstance(quote, str) or not quote.strip():
        out.error(where, f"{prefix}quote", "沒有逐字引文")
        return False
    if not isinstance(block_id, str) or block_id not in table:
        out.error(where, f"{prefix}block_id", f"快照裡沒有區塊 {block_id!r}")
        return False
    if not locate(table[block_id]["text"], quote):
        out.error(where, f"{prefix}quote", f"引文不在區塊 {block_id} 內：「{quote}」")
        return False
    return True


def _check_fact(out, table, fact, position, seen):
    fact_id = fact.get("id")
    where = fact_id if isinstance(fact_id, str) and fact_id else position
    if not isinstance(fact_id, str) or not fact_id:
        out.error(position, "id", "沒有 id")
    elif fact_id in seen:
        out.error(where, "id", f"{position}的 id 重複")
    else:
        seen.add(fact_id)
    if fact.get("group") is not None and not isinstance(fact["group"], str):
        out.error(where, "group", "必須是文字")
    for field in ("subject", "attribute"):
        if not fact.get(field):
            out.warn(where, field, "未填")
    if not isinstance(fact.get("status"), str) or fact["status"] not in STATUSES:
        out.error(where, "status", f"應為 {'、'.join(sorted(STATUSES))} 之一，實際為 {fact.get('status')!r}")
    _check_sources(out, table, where, fact)
    _check_conditions(out, table, where, fact)


def _check_sources(out, table, where, fact):
    source = fact.get("source")
    if not isinstance(source, dict):
        out.error(where, "source", "必須是含 block_id 與 quote 的物件")
        return
    if _check_quote(out, table, where, "source.", source):
        _check_value(out, (where, "source.quote"), fact, source, table)
    mentions = fact.get("mentions") or []
    if not isinstance(mentions, list) or not all(isinstance(m, dict) for m in mentions):
        out.error(where, "mentions", "必須是含 block_id 與 quote 的物件陣列")
        return
    for index, mention in enumerate(mentions):
        prefix = f"mentions[{index}]."
        verified = _check_quote(out, table, where, prefix, mention)
        if verified and mention.get("shorthand") is not True and not mention_spans(mention["quote"], fact, mention["quote"]):
            _check_value(out, (where, f"{prefix}quote"), fact, mention, table)


def _check_conditions(out, table, where, fact):
    others = fact.get("qualifier_aliases") or []
    if not isinstance(others, list) or not all(isinstance(a, str) and a.strip() for a in others):
        out.error(where, "qualifier_aliases", "必須是字串陣列")
    conditions = fact.get("conditions")
    if not isinstance(conditions, list) or not all(isinstance(c, dict) for c in conditions):
        out.error(where, "conditions", "必須是物件陣列（沒有條件時用空陣列）")
        return
    known = set()
    for number, condition in enumerate(conditions, 1):
        cid = condition.get("id")
        spot = f"{where}.{cid or f'第 {number} 個條件'}"
        _check_condition(out, table, spot, condition, known)


def _check_condition(out, table, spot, condition, known):
    cid = condition.get("id")
    if not isinstance(cid, str) or not cid:
        out.error(spot, "id", "沒有 id")
    elif cid in known:
        out.error(spot, "id", "同一筆事實內條件 id 重複")
    else:
        known.add(cid)
    if not isinstance(condition.get("text"), str) or not condition["text"].strip():
        out.error(spot, "text", "沒有條件文字")
    if not isinstance(condition.get("kind"), str) or condition["kind"] not in CONDITION_KINDS:
        out.error(spot, "kind", f"應為 {'、'.join(sorted(CONDITION_KINDS))} 之一，實際為 {condition.get('kind')!r}")
    if not isinstance(condition.get("critical"), bool):
        out.error(spot, "critical", "必須是 true 或 false")
    aliases = condition.get("aliases") or []
    if not isinstance(aliases, list) or not all(isinstance(a, str) for a in aliases):
        out.error(spot, "aliases", "必須是字串陣列")
    _check_quote(out, table, spot, "", condition)


def _check_value(out, location, fact, source, table):
    where, field = location
    quote = source["quote"]
    block_text = table[source["block_id"]]["text"]
    value, unit = str(fact.get("value") or ""), str(fact.get("unit") or "")
    if not value:
        if unit:
            out.error(where, "value", "有單位卻沒有數值")
        return
    if _match_spans(quote, value, unit)[0] or _count_spans(quote, value, unit):
        return
    if value_in(quote, value, unit) or _header_match(quote, value, unit, block_text):
        out.warn(where, field, f"單位取自欄名：數值「{value}」旁沒有單位，「{unit}」寫在同一份引文或同一區塊的欄名裡")
    else:
        out.error(where, field, _value_problem(quote, value, unit))


def _check_groups(out, facts):
    groups = {}
    for fact in facts:
        if fact.get("group"):
            groups.setdefault(fact["group"], []).append(fact)
    for name, members in groups.items():
        if len(members) == 1:
            out.warn(members[0]["id"], "group", f"群組 {name} 只有一筆事實")
        for a, b in combinations(members, 2):
            if critical_texts(a) == critical_texts(b):
                out.error(f"{a['id']}、{b['id']}", "group",
                          f"群組 {name} 的這兩筆沒有任何 critical 條件可以區分")


def critical_texts(fact):
    return {text.normalize(c["text"], fold=True) for c in fact["conditions"] if c.get("critical")}


def _check_ignored(out, table, ledger, selected):
    entries = ledger.get("ignored_numbers") or []
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        out.error("ignored_numbers", "ignored_numbers", "必須是物件陣列")
        ledger["ignored_numbers"] = []
        return
    for number, entry in enumerate(entries, 1):
        where = f"ignored_numbers 第 {number} 筆"
        if not str(entry.get("reason") or "").strip():
            out.error(where, "reason", "沒有理由")
        source = {"block_id": entry.get("block_id"), "quote": entry.get("text")}
        if not _check_quote(out, table, where, "", source):
            continue
        if source["block_id"] not in selected:
            out.error(where, "block_id", "忽略的數字不在本次範圍內")
        if not text.numeric_expressions(entry["text"]):
            out.warn(where, "text", "這段文字沒有數字表達")


def _check_gaps(out, ledger):
    for number, gap in enumerate(ledger.get("gaps") or [], 1):
        where = f"gaps 第 {number} 筆"
        if not isinstance(gap, dict) or gap.get("kind") not in GAP_KINDS:
            out.error(where, "kind", f"應為 {'、'.join(sorted(GAP_KINDS))} 之一")
        elif not gap.get("text"):
            out.error(where, "text", "沒有說明")


def product_names(ledger):
    product = ledger.get("product") or {}
    return [v for v in (product.get(k) for k in ("name", "model", "brand")) if v]


def inside(span, spans):
    return any(a <= span[0] and span[1] <= b for a, b in spans)


def name_spans(passage, ledger):
    """商品名稱與型號出現的位置，裡面的數字不當成規格。"""
    return [s for name in product_names(ledger) for s in text.find_all(passage, name, fold=True)]


def coverage(table, ledger, block_ids):
    """逐一檢查範圍內的數字，產生 (區塊 id, 數字, 對到的名目, 是否同值)。

    名目為 None 表示已在引文、mentions 或 ignored_numbers 內；為清單表示是重複
    出現，列出可能屬於哪些事實；空清單表示完全對不上。
    """
    quotes, atoms = {}, {}

    def add(block_id, quote, owner):
        if isinstance(quote, str):
            quotes.setdefault(block_id, []).append(quote)
            for number in text.numeric_expressions(quote):
                if number.countable:
                    for value, unit in number.atoms:
                        atoms.setdefault((value, counter_class(unit)), []).append(owner)

    facts = ledger.get("facts") or []
    for fact in facts:
        for entry in (fact.get("source") or {}, *(fact.get("mentions") or []), *(fact.get("conditions") or [])):
            add(entry.get("block_id"), entry.get("quote"), fact.get("id"))
    for entry in ledger.get("ignored_numbers") or []:
        add(entry.get("block_id"), entry.get("text"), "ignored_numbers")
    for block_id in block_ids:
        passage = table[block_id]["text"]
        covered = name_spans(passage, ledger)
        for quote in quotes.get(block_id, []):
            covered += locate(passage, quote)
        same = [(f.get("id"), value_spans(passage, f["value"], f.get("unit"))) for f in facts if f.get("value")]
        for number in text.numeric_expressions(passage):
            if not number.countable:
                continue
            if inside(number.span, covered):
                yield block_id, number, None, False
                continue
            owners = [fid for fid, spans in same if number.span in spans]
            by_value = bool(owners)
            keys = [(v, counter_class(u)) for v, u in number.atoms]
            if not owners and all(key in atoms for key in keys):
                owners = [o for key in keys for o in atoms[key]]
            yield block_id, number, list(dict.fromkeys(owners)), by_value


def _check_coverage(out, table, ledger, block_ids):
    for block_id, number, owners, by_value in coverage(table, ledger, block_ids):
        around = f"（前後文：{context(table[block_id]['text'], number.span)}）"
        if owners:
            advice = "確認後可寫進該事實的 mentions" if by_value else "數字來自條件、引文或 ignored_numbers，請確認意思相同"
            out.warn(block_id, "scope", f"數字「{number.raw}」視為 {'、'.join(map(str, owners))} 的重複出現，{advice}{around}")
        elif owners is not None and number.kind == "shorthand":
            out.warn(block_id, "scope", f"縮寫「{number.raw}」沒有對應的事實。它若是某筆事實的簡寫，"
                                        f"請寫進該事實的 mentions 並加 shorthand{around}")
        elif owners is not None:
            out.error(block_id, "scope",
                      f"數字「{number.raw}」沒有對應的事實或條件，也沒有列在 ignored_numbers。"
                      f"規格列與免責聲明請用 ledger init --add-notes 列為補充資料，數字仍要建事實或忽略{around}")


def context(passage, span, width=15):
    start, end = max(0, span[0] - width), min(len(passage), span[1] + width)
    return ("…" if start else "") + passage[start:end].replace("\n", " ") + ("…" if end < len(passage) else "")


def reasons(errors):
    return [f"{e['where']} 的 {e['field']}：{e['reason']}" for e in errors]


def load_checked(run):
    """讀快照與帳本；帳本沒通過檢查就不往下做。"""
    snapshot, ledger = load_snapshot(run), load_ledger(run)
    errors, _ = check(snapshot, ledger)
    if errors:
        raise GpkError("事實帳本未通過檢查，請先執行 ledger check", common.FAILED, reasons(errors))
    return snapshot, ledger


# ---- 命令 ----

def cmd_check(args):
    run = common.run_dir(args)
    snapshot, ledger = load_snapshot(run), load_ledger(run)
    errors, warnings = check(snapshot, ledger)
    status = common.FAILED if errors else common.OK
    facts = ledger.get("facts") or []
    lines = [f"事實 {len(facts)} 筆，錯誤 {len(errors)} 項，提醒 {len(warnings)} 項"]
    lines += ["錯誤：" + r for r in reasons(errors)] + ["提醒：" + r for r in reasons(warnings)]
    common.emit(args, {"ok": not errors, "facts": len(facts), "errors": errors, "warnings": warnings}, lines)
    common.record(run, "ledger check", [run / "snapshot.json", run / "facts.json"], status=status)
    return status


def write_original(run, snapshot, ledger, force=False):
    """輸出主文與註腳，回傳 (寫出的檔案, 內容被覆寫的檔案)。

    已存在且內容不同時，沒有 force 就不覆寫。
    """
    files = [(run / "drafts" / name, content)
             for name, content in zip(("original.md", "original.notes.md"), original_texts(snapshot, ledger), strict=True)]
    changed = [path for path, content in files if path.exists() and common.read_text(path) != content]
    if changed and not force:
        raise GpkError(f"{changed[0]} 已存在且內容與目前範圍不同，要覆寫請加 --force")
    return [common.write_text(path, content) for path, content in files], changed


def todo_numbers(snapshot, ledger):
    """範圍內還沒有事實、條件或 ignored_numbers 能對上的數字。"""
    table = block_table(snapshot)
    return [{"block_id": i, "value": n.value, "unit": n.unit, "raw": n.raw, "context": context(table[i]["text"], n.span)}
            for i, n, owners, _ in coverage(table, ledger, ledger["scope"]["block_ids"]) if owners == []]


def _split_ids(value):
    return [b.strip() for b in value.split(",") if b.strip()]


EDITS = ("add", "add_notes", "as_notes", "as_main", "remove")


def edit_scope(snapshot, ledger, action, ids):
    """調整既有帳本的範圍，不動已填的事實。"""
    scope = ledger.get("scope")
    if not isinstance(scope, dict) or not isinstance(scope.get("block_ids"), list):
        raise GpkError("facts.json 的 scope.block_ids 不是陣列")
    current, notes, excluded = (set(scope.get(k) or []) for k in
                                ("block_ids", "note_block_ids", "excluded_block_ids"))
    missing = [i for i in ids if i not in block_table(snapshot)]
    if missing or not ids:
        raise GpkError(f"快照裡沒有這些區塊：{', '.join(missing)}" if missing else "沒有指定區塊")
    outside = [i for i in ids if i not in current]
    if action not in ("add", "add_notes") and outside:
        raise GpkError(f"這些區塊不在範圍內：{', '.join(outside)}")
    if action == "add":
        current |= set(ids)
        excluded -= set(ids)
        current |= set(resolve_notes(snapshot, current, notes, excluded)[0])
    elif action == "add_notes":
        current |= set(ids)
        notes |= set(ids)
    elif action == "as_notes":
        notes |= set(ids)
    elif action == "as_main":
        fixed = [i for i in ids if i in footnote_ids(snapshot)]
        if fixed:
            raise GpkError(f"這些區塊在快照裡就是註腳，不能改列為主文：{', '.join(fixed)}")
        notes -= set(ids)
    else:
        current -= set(ids)
        excluded |= set(ids)
        if not current:
            raise GpkError("移除後範圍會變成空的")
    order = [b["id"] for b in snapshot["blocks"]]
    scope["block_ids"] = [i for i in order if i in current]
    scope["note_block_ids"] = [i for i in order if i in notes & current]
    scope["excluded_block_ids"] = [i for i in order if i in excluded - current]


def _edited(run, snapshot, action, value, force):
    ledger, ids = load_ledger(run), list(dict.fromkeys(_split_ids(value)))
    edit_scope(snapshot, ledger, action, ids)
    if action == "remove":
        cited = [f"{owner} 的 {field} 指向 {block_id}" for owner, field, block_id in citations(ledger.get("facts") or [])
                 if block_id in ids]
        if cited and not force:
            raise GpkError("要移除的區塊仍被引用，沒有寫入。請先改帳本，或加 --force 強制移除", common.FAILED, cited)
    return ledger


def cmd_init(args):
    run = common.run_dir(args)
    snapshot = load_snapshot(run)
    path = run / "facts.json"
    edits = [name for name in EDITS if getattr(args, name) is not None]
    if edits:
        if len(edits) > 1 or args.section or args.blocks or args.grep:
            raise GpkError("--add、--add-notes、--as-notes、--as-main、--remove 一次只能用一個，"
                           "也不能和 --section、--blocks、--grep 一起用")
        ledger = _edited(run, snapshot, edits[0], getattr(args, edits[0]), args.force)
    else:
        if path.exists() and not args.force:
            raise GpkError(f"{path} 已存在，要重建請加 --force，要調整範圍請用 --add、--add-notes 等選項")
        ids = select_blocks(snapshot, args.section, args.blocks, args.grep, args.all_zones)
        chosen = [f"{name}={value}" for name, value in
                  (("section", args.section), ("blocks", args.blocks), ("grep", args.grep)) if value]
        ledger = {"schema": SCHEMA, "product": {"name": "", "brand": "", "model": ""},
                  "scope": {"note": "、".join(chosen) or "整頁", "block_ids": ids, "note_block_ids": [],
                            "excluded_block_ids": []},
                  "facts": [], "ignored_numbers": [], "gaps": []}
    scope = ledger["scope"]
    main, notes = (part.strip() for part in original_texts(snapshot, ledger))
    scope["main_chars"] = len(main)
    todo = todo_numbers(snapshot, ledger)
    unclear = resolve_notes(snapshot, scope["block_ids"], scope["note_block_ids"], scope["excluded_block_ids"])[1]
    ledger["_todo_numbers"] = todo
    ledger["_footnote_candidates"] = unclear
    written, overwritten = write_original(run, snapshot, ledger, args.force or bool(edits))
    common.write_json(path, ledger)
    common.record(run, "ledger init", [run / "snapshot.json"], [path, *written],
                  **({"edit": edits[0], "blocks": getattr(args, edits[0])} if edits else {}))
    dense, verb = len("".join(main.split())), "重寫" if edits else "寫入"
    lines = [f"已寫入 {path}",
             f"範圍 {len(scope['block_ids'])} 個區塊，待處理數字 {len(todo)} 個（見 _todo_numbers）",
             f"已{verb} original.md（主文 {len(main)} 字元，不含空白 {dense} 字元）",
             f"已{verb} original.notes.md（註腳與補充資料 {len(notes)} 字元）"]
    if overwritten:
        lines.append("已依目前範圍重新產生 original.md 與 original.notes.md")
    if not main:
        lines.append("注意：範圍內沒有主文")
    if unclear:
        lines.append("下列註腳記號無法自動對上。請判斷哪些屬於這個範圍，再用 ledger init --add-notes 區塊id "
                     "列為補充資料（或重建時用 --blocks 明確列出）：")
        lines += [f"  {c['for_block']} 的「{c['marker']}」 -> "
                  + (f"{c['block_id']}：{c['text']}" if c["block_id"] else "快照裡找不到候選") for c in unclear]
    common.emit(args, {"ok": True, "facts_file": str(path), "blocks": len(scope["block_ids"]),
                       "main_chars": len(main), "main_chars_no_space": dense, "notes_chars": len(notes),
                       "overwritten": [p.name for p in overwritten], "todo_numbers": todo,
                       "footnote_candidates": unclear}, lines)
    return common.OK


HELP = """常見卡關：
  規格列、頁尾免責聲明不是要改寫的主文，請用 ledger init --add-notes 加入，或用
    --as-notes 把已在範圍內的區塊改列為補充資料。
  範圍值（16-53 dB）可以填整段（value 填 16-53），也可以只填一端（value 填 53）。
  單位寫在欄名（「風量(m3/h) | 強 696」）時，unit 照填，會從同一列的欄名對上並提醒。
  複合單位整個照抄：m³/h、m³/hr、L/min。單位表沒有的單位也能用，只要和數值相距
    12 個字元以內。
  主文用簡寫（10K）時，寫進該事實的 mentions 並加 "shorthand": true。
  probes 的缺資料題（missing）needs.fact 必須是 null；干擾題（distractor）可以指到某筆
    事實，也可以是 null。兩種都不必成對，也不計入可答率。
"""


def register(sub, common_args):
    group = sub.add_parser("ledger", help="事實與條件帳本").add_subparsers(dest="action", required=True)
    one = group.add_parser("check", parents=[common_args], help="檢查帳本的不變條件", epilog=HELP,
                           formatter_class=argparse.RawDescriptionHelpFormatter)
    one.set_defaults(func=cmd_check)
    two = group.add_parser("init", parents=[common_args], help="依選定範圍產生帳本骨架與原稿")
    two.add_argument("--section", help="標題區塊 id，包含其下所有區塊")
    two.add_argument("--blocks", help="區塊 id，以逗號分隔")
    two.add_argument("--grep", help="文字含此字串的區塊")
    two.add_argument("--add", metavar="IDS", help="在既有帳本的範圍追加區塊，不動已填的事實")
    two.add_argument("--add-notes", metavar="IDS", help="追加區塊並列為補充資料，不算主文")
    two.add_argument("--as-notes", metavar="IDS", help="把範圍內的區塊改列為補充資料")
    two.add_argument("--as-main", metavar="IDS", help="把補充資料改回主文")
    two.add_argument("--remove", metavar="IDS", help="從範圍移除區塊；仍被引用時要加 --force")
    two.add_argument("--all-zones", action="store_true", help="連選單、頁尾、評論與推薦區也納入")
    two.add_argument("--force", action="store_true", help="覆寫既有帳本與原稿；搭配 --remove 時強制移除被引用的區塊")
    two.set_defaults(func=cmd_init)
