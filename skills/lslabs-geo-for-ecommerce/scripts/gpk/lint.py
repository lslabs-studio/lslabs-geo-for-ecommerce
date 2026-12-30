"""把一份稿件與帳本對照：條件離數值多遠、少了什麼、多了什麼。

`Locator` 找出事實與條件在稿件中的位置，lint、diagnose 與 verify 共用。

給外部程式的穩定介面：

    lint_text(draft_text, ledger, snapshot=None, mapping=None) -> dict

不讀寫檔案。回傳 {"metrics", "facts", "critical_absent", "unrecognized_facts", "defects"}，內容與
lint/<name>.json 相同。沒給 snapshot 時，數字溯源只看帳本。mapping 是
maps/<name>.json 的內容。ledger 應先通過 ledger check。
"""
from __future__ import annotations

import re
from typing import NamedTuple

from . import common, text
from . import ledger as ledgers
from .common import GpkError, ratio

WINDOWS = (60, 120)
POSITIONS = ("same_sentence", "same_paragraph", "elsewhere", "absent")
_CLAUSE = re.compile(r"[，、]|,(?!\d)")
# 同一類限定詞換字不算掉限定詞
_QUALIFIERS = (
    ("最長", "最多", "最高", "最大", "最遠", "最快", "至多", "可達", "長達", "高達", "上限", "不超過", "up to"),
    ("約", "大約", "左右", "大概", "上下", "approximately"),
    ("至少", "最少", "最低", "以上", "不低於", "at least"),
)


class Hit(NamedTuple):
    start: int
    end: int
    method: str  # map｜text｜alias｜quote｜value｜mention｜keywords


def _gap(a, b):
    """兩段之間隔了幾個字，重疊為 0。"""
    return max(0, a.start - b.end, b.start - a.end)


def _within(hit, span):
    return span.start <= hit.start and hit.end <= span.end


def load_map(run, name, ledger, draft):
    data = common.read_json(run / "maps" / f"{common.safe_name(name)}.json", optional=True)
    return resolve_map(data, ledger, draft, f"maps/{name}.json")


def mapped_items(run, name, ledger, draft):
    """maps/<name>.json 指認了哪些事實與條件，依帳本順序。沒有檔案時兩個清單都是空的。"""
    found = load_map(run, name, ledger, draft)
    return {"facts": [f["id"] for f in ledger["facts"] if f["id"] in found],
            "conditions": [key for f in ledger["facts"] for key in (f"{f['id']}.{c['id']}" for c in f["conditions"])
                           if key in found]}


def resolve_map(data, ledger, draft, source="mapping"):
    """把逐字對應換成稿件中的位置，片段不在稿件裡就報錯。

    格式：{"facts": {"f01": {"value": "片段", "conditions": {"c1": "片段"}}}}，
    片段可為字串或字串陣列；也接受扁平寫法 {"f01": "片段", "f01.c1": "片段"}。
    """
    if data is None:
        return {}
    flat = _flat_mapping(data, source)
    known = {f["id"] for f in ledger["facts"]}
    known |= {f"{f['id']}.{c['id']}" for f in ledger["facts"] for c in f["conditions"]}
    problems, found = [], {}
    for key, pieces in flat.items():
        pieces = [pieces] if isinstance(pieces, str) else pieces
        if key not in known:
            problems.append(f"{key}：帳本沒有這個事實或條件")
            continue
        if not isinstance(pieces, list) or not pieces:
            problems.append(f"{key}：片段必須是字串或字串陣列")
            continue
        for piece in pieces:
            spans = text.find_all(draft, piece) if isinstance(piece, str) else []
            if not spans:
                problems.append(f"{key}：稿件裡沒有「{piece}」")
            found.setdefault(key, []).extend(spans)
    if problems:
        raise GpkError(f"{source} 與稿件對不上", common.USAGE, problems)
    return found


def _flat_mapping(data, source):
    if not isinstance(data, dict):
        raise GpkError(f"{source} 最外層必須是物件")
    flat = {}
    if "facts" in data:
        if not isinstance(data["facts"], dict):
            raise GpkError(f"{source} 的 facts 必須是物件")
        for fid, entry in data["facts"].items():
            if not isinstance(entry, dict):
                entry = {"value": entry}
            if entry.get("value"):
                flat[fid] = entry["value"]
            conditions = entry.get("conditions", {})
            if not isinstance(conditions, dict):
                raise GpkError(f"{source} 的 {fid}.conditions 必須是物件")
            for cid, piece in conditions.items():
                flat[f"{fid}.{cid}"] = piece
    else:
        flat = {k: v for k, v in data.items() if k != "schema" and not k.startswith("_")}
    return flat


_NEGATION = re.compile(
    r"(?:未曾?|不是|並非|非|不曾?|沒有|没有|無法|无法|尚未|"
    r"\b(?:not|never|no|without|isn['’]t|doesn['’]t|wasn['’]t|hasn['’]t|cannot)\b)"
    r"[\t *_'’“”\"「」]*$", re.IGNORECASE,
)


def negated(draft, start):
    """Only check an immediate prefix. A separate sentence is not a negation."""
    return bool(_NEGATION.search(draft[max(0, start - 48):start]))


class Locator:
    def __init__(self, draft, ledger, mapping=None):
        self.draft = draft
        self.facts = {f["id"]: f for f in ledger["facts"]}
        self.sentences = text.sentences(draft)
        self.paragraphs = text.paragraphs(draft)
        mapping = mapping or {}
        self.values = {fid: self._value_hits(f, mapping.get(fid, [])) for fid, f in self.facts.items()}
        raw = {fid: {c["id"]: self._condition_hits(c, mapping.get(f"{fid}.{c['id']}", []))
                     for c in f["conditions"]} for fid, f in self.facts.items()}
        self.stated = {fid: self._drop_nested(fid, raw) for fid in self.facts}
        self.conditions = {fid: {cid: [h for h in hits if h.method == "map" or not self.borrowed_from(fid, h)]
                                 for cid, hits in found.items()} for fid, found in self.stated.items()}
        self.mismatches = {fid: self._mismatches(fid) for fid in self.facts}

    # ---- 位置 ----

    def _value_hits(self, fact, mapped):
        if mapped:
            return [Hit(a, b, "map") for a, b in mapped]
        if fact.get("value"):
            exact = ledgers.value_spans(self.draft, fact["value"], fact.get("unit"))
            if exact:
                return [Hit(a, b, "value") for a, b in exact]
            return [Hit(a, b, "mention") for m in fact.get("mentions") or [] if m.get("shorthand") is True
                    for a, b in text.find_all(self.draft, m["quote"], fold=True)]
        quote = fact["source"]["quote"]
        whole = text.find_all(self.draft, quote, fold=True)
        if whole:
            return [Hit(a, b, "quote") for a, b in whole]
        return self._keyword_hits(quote)

    def _keyword_hits(self, quote):
        """無數值事實：英數詞全部出現，且中文二元組出現六成以上的句子。"""
        plain = text.normalize(quote, fold=True)
        words = set(re.findall(r"[a-z0-9][a-z0-9.\-]*", plain))
        grams = {run[i:i + 2] for run in re.findall(r"[\u3400-\u9fff]{2,}", plain) for i in range(len(run) - 1)}
        hits = []
        for sentence in self.sentences if words or grams else ():
            spans = {k: text.find_all(sentence.text, k, fold=True) for k in words | grams}
            matched = sum(bool(spans[g]) for g in grams)
            if all(spans[w] for w in words) and matched >= 0.6 * len(grams):
                flat = [s for found in spans.values() for s in found]
                hits.append(Hit(sentence.start + min(a for a, _ in flat),
                                sentence.start + max(b for _, b in flat), "keywords"))
        return hits

    def _condition_hits(self, condition, mapped):
        hits = [Hit(a, b, "map") for a, b in mapped]
        for kind, words in ledgers.wordings(condition):
            hits += [Hit(a, b, kind) for a, b in text.find_all(self.draft, words, fold=True)]
        return [hit for hit in hits if not negated(self.draft, hit.start)]

    def _peers(self, fid):
        group = self.facts[fid].get("group")
        return [p for p, f in self.facts.items() if group and p != fid and f.get("group") == group]

    def _drop_nested(self, fid, raw):
        """「降噪」落在同群組「關閉降噪」裡面時，不算找到「降噪」。"""
        rivals = [h for p in self._peers(fid) for hits in raw[p].values() for h in hits if h.method != "quote"]

        def nested(hit):
            return any(r.start <= hit.start and hit.end <= r.end and r.end - r.start > hit.end - hit.start
                       for r in rivals)

        return {cid: [h for h in hits if h.method in ("map", "quote") or not nested(h)]
                for cid, hits in raw[fid].items()}

    def values_in(self, sentence):
        """哪些事實的數值寫在這一句。"""
        return [f for f, hits in self.values.items() if self.facts[f].get("value")
                and any(sentence.start <= h.start < sentence.end for h in hits)]

    def borrowed_from(self, fid, hit):
        """條件說法落在同組其他事實的數值句、句中又沒有本事實的數值時，回傳那些事實。"""
        peers = self._peers(fid)
        owners = self.values_in(self.sentence_of(hit)) if peers else []
        return [] if fid in owners else [f for f in owners if f in peers]

    def sentence_of(self, hit):
        return self._holder(self.sentences, hit)

    def paragraph_of(self, hit):
        return self._holder(self.paragraphs, hit)

    @staticmethod
    def _holder(spans, hit):
        return next((s for s in spans if s.start <= hit.start < s.end), None)

    def critical(self, fid):
        return [c["id"] for c in self.facts[fid]["conditions"] if c.get("critical")]

    def bound(self, fid, value, window=None):
        """這個數值的同句（或前後 window 字）內是否有全部關鍵條件。"""
        if window is None:
            area = self.sentence_of(value)
        else:
            area = text.Span(value.start - window, value.end + window, "")
        return all(any(_within(h, area) for h in self.conditions[fid][c]) for c in self.critical(fid))

    def best(self, fid):
        """同一數值出現多次時，選條件命中最多的那一處。"""
        values = self.values[fid]
        if not values:
            return None
        wrong = {m["at"] for m in self.mismatches[fid]}

        def score(value):
            places = {c["id"]: self.position(fid, c["id"], value) for c in self.facts[fid]["conditions"]}
            critical = [places[c] for c in self.critical(fid)]
            every = list(places.values())
            return (critical.count("same_sentence"), every.count("same_sentence"),
                    critical.count("same_paragraph"), value.start not in wrong, -value.start)

        return max(values, key=score)

    def position(self, fid, cid, value):
        hits = self.conditions[fid][cid]
        if not hits:
            return "absent"
        sentence, paragraph = self.sentence_of(value), self.paragraph_of(value)
        if any(_within(h, sentence) for h in hits):
            return "same_sentence"
        if any(_within(h, paragraph) for h in hits):
            return "same_paragraph"
        return "elsewhere"

    # ---- 錯配 ----

    def _mismatches(self, fid):
        """數值旁只有同群組其他成員的條件。

        peer_only：整句只有別人的條件（契約定義）。
        wrong_binding：句中兩邊條件都有，但離這個數值最近的分句寫的是別人的條件。
        """
        peers = self._peers(fid)
        if not peers:
            return []
        own_texts = ledgers.critical_texts(self.facts[fid])
        own = [h for hits in self.stated[fid].values() for h in hits]
        distinct = any(own_texts - ledgers.critical_texts(self.facts[p]) for p in peers)
        found = []
        for value in self.values[fid]:
            sentence = self.sentence_of(value)
            rivals = self._rivals(fid, peers, own_texts, own, sentence)
            if not rivals:
                continue
            here = [h for h in own if _within(h, sentence)]
            kind = None
            if self._wrong_clause((fid, *peers), value, here, rivals, distinct):
                kind = "wrong_binding"
            elif distinct and not here:
                kind = "peer_only"
            if kind:
                found.append({"fact": fid, "kind": kind, "at": value.start, "sentence": sentence.text,
                              "peer_conditions": sorted({self.draft[h.start:h.end] for h in rivals})})
        return found

    def _rivals(self, fid, peers, own_texts, own, sentence):
        """句子裡只屬於其他成員的關鍵條件。數值相同的成員不列入，因為分不出數值是誰的。"""
        me = self.facts[fid]
        rivals = []
        for peer in peers:
            other = self.facts[peer]
            if (text.parse_quantity(other.get("value"), other.get("unit"))
                    == text.parse_quantity(me.get("value"), me.get("unit"))):
                continue
            for condition in other["conditions"]:
                if condition.get("critical") and text.normalize(condition["text"], fold=True) not in own_texts:
                    rivals += [h for h in self.stated[peer][condition["id"]]
                               if h.method != "quote" and _within(h, sentence) and not any(_gap(h, o) == 0 and h.start < o.end and
                                                                   o.start < h.end for o in own)]
        return rivals

    def _wrong_clause(self, group, value, own, rivals, distinct):
        """依序看數值所在分句、前一個數值之後、下一個數值的分句之前，先出現誰的條件就算誰的。"""
        sentence = self.sentence_of(value)
        cuts = [sentence.start + m.end() for m in _CLAUSE.finditer(sentence.text)]

        def clause_start(at):
            return max([c for c in cuts if c <= at], default=sentence.start)

        clause = text.Span(clause_start(value.start),
                           min([c for c in cuts if c >= value.end], default=sentence.end), "")
        others = [h for f in group for h in self.values[f]
                  if _within(h, sentence) and (h.start, h.end) != (value.start, value.end)]
        before = text.Span(max([h.end for h in others if h.end <= value.start], default=sentence.start),
                           value.start, "")
        after = text.Span(value.end,
                          min([clause_start(h.start) for h in others if h.start >= value.end],
                              default=sentence.end), "")
        # 自己沒有可區分的條件時，數值後面才出現的條件多半在講別的情況，不判錯配
        for area in (clause, before, after) if distinct else (clause, before):
            if any(_within(h, area) for h in own):
                return False
            if any(_within(h, area) for h in rivals):
                return True
        return False


def missing_qualifier(qualifier, sentence, aliases=()):
    """限定詞、別名或同類說法都不在句子裡。"""
    if any(text.contains(sentence, a, fold=True) for a in aliases or ()):
        return False
    if not qualifier or text.contains(sentence, qualifier, fold=True):
        return False
    classes = [words for words in _QUALIFIERS if any(w in qualifier for w in words)]
    if not classes:
        return True
    return not all(any(text.contains(sentence, w, fold=True) for w in words) for words in classes)


# ---- 數字溯源 ----

class Sources:
    """帳本與快照範圍內出現過的數字。"""

    def __init__(self, snapshot, ledger):
        self.atoms, self.bare = set(), []
        passages = [b["text"] for b in ledgers.scope_blocks(snapshot, ledger)] if snapshot else []
        for fact in ledger["facts"]:
            passages += [m["quote"] for m in fact.get("mentions") or []]
            passages += [fact["source"]["quote"], f"{fact.get('value') or ''} {fact.get('unit') or ''}"]
            passages += [c[k] for c in fact["conditions"] for k in ("quote", "text")]
        passages += [e["text"] for e in ledger.get("ignored_numbers") or []]
        for passage in passages:
            for number in text.numeric_expressions(passage):
                if number.kind == "marker":
                    continue
                self.atoms.update((v, ledgers.counter_class(u)) for v, u in number.atoms)
                if number.kind == "bare":
                    self.bare += [(value, passage) for value in number.values]
        self.values = {value for value, _ in self.atoms}

    def traced(self, number):
        if number.kind == "bare":
            return all(v in self.values or a in self.atoms for v, a in zip(number.values, number.atoms, strict=True))
        return all((a[0], ledgers.counter_class(a[1])) in self.atoms or self._unit_apart(*a) for a in number.atoms)

    def _unit_apart(self, value, unit):
        return any(value == v and text.mentions_unit(passage, unit) for v, passage in self.bare)


def untraced(draft, sources, ledger):
    names = ledgers.name_spans(draft, ledger)
    return [{"raw": n.raw, "value": n.value, "unit": n.unit, "context": ledgers.context(draft, n.span)}
            for n in text.numeric_expressions(draft)
            if n.countable and not ledgers.inside(n.span, names) and not sources.traced(n)]


# ---- 整份稿件 ----

def analyze(draft, snapshot, ledger, mapping=None):
    """回傳 (結果, Locator)。"""
    where = Locator(draft, ledger, mapping)
    facts, mismatches, dropped = [], [], []
    for fid, fact in where.facts.items():
        value = where.best(fid)
        entry = {"id": fid, "present": bool(value), "sentence": None, "method": None, "conditions": []}
        if value:
            sentence = where.sentence_of(value)
            entry.update(sentence=sentence.text, method=value.method, matched=draft[value.start:value.end])
            if missing_qualifier(fact.get("qualifier"), sentence.text, fact.get("qualifier_aliases")):
                dropped.append({"fact": fid, "qualifier": fact["qualifier"], "sentence": sentence.text})
            mismatches += [{k: v for k, v in m.items() if k != "at"} for m in where.mismatches[fid]]
        for condition in fact["conditions"]:
            entry["conditions"].append(_condition_entry(where, fid, condition, value))
        entry["bound_sentence"] = _bound(where, fid)
        for size in WINDOWS:
            entry[f"bound_window_{size}"] = _bound(where, fid, size)
        facts.append(entry)

    present = [f for f in facts if f["present"]]
    critical = [c for f in present for c in f["conditions"] if c["critical"]]
    conditional = [f for f in present if any(c["critical"] for c in f["conditions"])]
    loose = untraced(draft, Sources(snapshot, ledger), ledger)
    qualified = [f for f in present if where.facts[f["id"]].get("qualifier")]
    metrics = {
        "fact_retention": ratio(len(present), len(facts)),
        "critical_condition_retention": ratio(sum(c["position"] != "absent" for c in critical), len(critical)),
        "bound_sentence": ratio(sum(f["bound_sentence"] for f in conditional), len(conditional)),
        **{f"bound_window_{n}": ratio(sum(f[f"bound_window_{n}"] for f in conditional), len(conditional))
           for n in WINDOWS},
        "untraced_numbers": {"count": len(loose), "items": loose},
        "mismatch": {"count": len(mismatches), "items": mismatches},
        "qualifier_dropped": {**ratio(len(dropped), len(qualified)), "items": dropped},
        "length_chars": len(draft.strip()),
    }
    result = {"metrics": metrics, "facts": facts}
    result["critical_absent"] = absent_critical(result)
    result["unrecognized_facts"] = [
        {"id": f["id"], **{k: where.facts[f["id"]].get(k) or "" for k in ("subject", "attribute", "value", "unit")},
         "has_value": bool(where.facts[f["id"]].get("value"))} for f in facts if not f["present"]]
    counts = {"untraced_numbers": len(loose), "mismatch": len(mismatches),
              "critical_absent": len(result["critical_absent"]), "qualifier_dropped": len(dropped)}
    result["defects"] = {**counts, "total": sum(counts.values())}
    return result, where


def lint_text(draft_text, ledger, snapshot=None, mapping=None):
    """穩定介面，見模組說明。"""
    return analyze(draft_text, snapshot, ledger, resolve_map(mapping, ledger, draft_text))[0]


def _condition_entry(where, fid, condition, value):
    entry = {"id": condition["id"], "text": condition["text"], "critical": bool(condition.get("critical")),
             "position": "absent", "distance": None, "method": None, "matched": None,
             "matched_sentence": None, "values_in_sentence": [], "borrowed_from": []}
    hits = where.conditions[fid][condition["id"]]
    if not hits:
        # 說法有出現，但寫在同組別筆事實的句子裡，不算本事實的條件
        entry["borrowed_from"] = sorted({f for h in where.stated[fid][condition["id"]]
                                         for f in where.borrowed_from(fid, h)})
        return entry
    if not value:
        found = where.sentence_of(hits[0])
        entry.update(position="elsewhere", matched_sentence=found.text, values_in_sentence=where.values_in(found))
        return entry
    # 同句優先；距離相同時依 map、text、alias 的順序
    sentence = where.sentence_of(value)
    hit = min(hits, key=lambda h: (not _within(h, sentence), _gap(h, value),
                                   ("map", "text", "alias", "quote").index(h.method)))
    entry.update(position=where.position(fid, condition["id"], value), distance=_gap(hit, value),
                 method=hit.method, matched=where.draft[hit.start:hit.end],
                 matched_sentence=where.sentence_of(hit).text,
                 values_in_sentence=where.values_in(where.sentence_of(hit)))
    return entry


def _bound(where, fid, window=None):
    """沒有關鍵條件或數值不在稿件時為 None。"""
    if not where.critical(fid) or not where.values[fid]:
        return None
    return any(where.bound(fid, v, window) for v in where.values[fid])


def absent_critical(result):
    return [{"fact": f["id"], "condition": c["id"], "text": c["text"], "borrowed_from": c["borrowed_from"]}
            for f in result["facts"] if f["present"] for c in f["conditions"]
            if c["critical"] and c["position"] == "absent"]


def lint_draft(run, name, snapshot, ledger):
    draft = common.load_draft(run, name)
    if not draft.strip():
        raise GpkError(f"稿件是空的：drafts/{name}.md")
    return draft, *analyze(draft, snapshot, ledger, load_map(run, name, ledger, draft))


def lint_with_notes(run, snapshot, ledger):
    """原稿正文加註腳。沒有註腳檔時等同正文。"""
    notes = run / "drafts" / "original.notes.md"
    draft = ledgers.join_notes(common.load_draft(run, "original"), common.read_text(notes) if notes.exists() else "")
    return draft, *analyze(draft, snapshot, ledger, load_map(run, "original", ledger, draft))


def strict_failures(result, limit=None):
    """--strict 不通過的原因，逐條列出。"""
    metrics, found = result["metrics"], []

    def fail(kind, message, **extra):
        found.append({"kind": kind, "message": message, **extra})

    for i in metrics["untraced_numbers"]["items"]:
        fail("untraced_number", f"數字「{i['raw']}」查不到來源（{i['context']}）")
    for i in metrics["mismatch"]["items"]:
        fail("mismatch", f"{i['fact']} 的數值旁寫的是別筆事實的條件「{'、'.join(i['peer_conditions'])}」：{i['sentence']}",
             fact=i["fact"])
    for f in result["facts"]:
        for c in f["conditions"] if f["present"] else ():
            if not c["critical"] or c["position"] == "same_sentence":
                continue
            name = f"{f['id']} 的關鍵條件 {c['id']}「{c['text']}」"
            if c["position"] == "absent":
                fail("critical_absent", name + "沒有寫進稿件" + _borrowed(c), fact=f["id"], condition=c["id"])
            else:
                fail("critical_not_bound", f"{name}不在數值那一句，目前{POSITION_LABELS[c['position']]}：「{c['matched_sentence']}」；"
                     f"數值所在句：「{f['sentence']}」。分號與句號都算句界", fact=f["id"], condition=c["id"],
                     position=c["position"])
    for i in metrics["qualifier_dropped"]["items"]:
        fail("qualifier_dropped", f"{i['fact']} 的限定詞「{i['qualifier']}」不在數值那一句：{i['sentence']}", fact=i["fact"])
    if limit is not None and metrics["length_chars"] > limit:
        fail("too_long", f"稿件 {metrics['length_chars']} 字元，超過上限 {limit}")
    return found


POSITION_LABELS = {"same_sentence": "同句", "same_paragraph": "在同段另一句", "elsewhere": "在別段", "absent": "沒有寫"}


def _borrowed(entry):
    return f"（只寫在 {'、'.join(entry['borrowed_from'])} 的句子）" if entry["borrowed_from"] else ""


def cmd_lint(args):
    run = common.run_dir(args)
    if args.limit is not None and args.limit < 1:
        raise GpkError("--limit 必須是正整數")
    if args.with_notes and args.draft != "original":
        raise GpkError("--with-notes 只用於 --draft original")
    snapshot, ledger = ledgers.load_checked(run)
    draft, result, _ = lint_draft(run, args.draft, snapshot, ledger)
    failures = strict_failures(result, args.limit)
    payload = {"schema": "gpk.lint/1", "draft": args.draft, "draft_sha256": common.sha_text(draft),
               "facts_sha256": common.sha_file(run / "facts.json"), "strict_ok": not failures,
               "evidence_sha256": common.evidence_hashes(run, [args.draft]),
               "strict_failures": failures, "limit": args.limit, **result}
    lines = _lines(f"稿件 {args.draft}", result, args.draft)
    if args.explain:
        lines += _explain(result)
    if args.with_notes:
        payload["with_notes"] = lint_with_notes(run, snapshot, ledger)[1]
        lines += _lines("原稿正文加註腳", payload["with_notes"])
    path = common.write_json(run / "lint" / f"{args.draft}.json", payload)
    status = common.FAILED if args.strict and failures else common.OK
    if args.strict:
        lines += [f"  未通過：{f['message']}" for f in failures]
        unseen = sum(not f["has_value"] for f in result["unrecognized_facts"])
        lines.append(f"--strict {'未通過，' + str(len(failures)) + ' 項' if failures else '通過'}"
                     + (f"；有 {unseen} 筆無數值事實未被認出，其條件未檢查" if unseen else ""))
    common.emit(args, payload, [*lines, f"已寫入 {path}"])
    inputs = [run / "snapshot.json", run / "facts.json", run / "drafts" / f"{args.draft}.md",
              run / "maps" / f"{args.draft}.json"]
    if args.with_notes:
        inputs.append(run / "drafts" / "original.notes.md")
    common.record(run, "lint", inputs, [path], status, draft=args.draft, strict=args.strict)
    return status


def _explain(result):
    lines = ["  逐筆說明："]
    for f in result["facts"]:
        lines.append(f"    {f['id']}：" + (f"「{f['sentence']}」（以「{f['matched']}」認出）" if f["present"] else "沒有出現"))
        for c in f["conditions"]:
            where = POSITION_LABELS[c["position"]] + _borrowed(c)
            if c["matched"]:
                where += f"，以「{c['matched']}」認出，距離 {c['distance']} 字元"
                if c["position"] != "same_sentence":
                    where += f"，在「{c['matched_sentence']}」"
            lines.append(f"      {c['id']}{'（關鍵）' if c['critical'] else ''}「{c['text']}」：{where}")
    return lines


def _unrecognized(result, name):
    lines = []
    for has_value, note in ((True, "有數值、稿件沒有出現（多半是沒寫，屬正常取捨）"),
                            (False, f"沒有數值、程式沒認出（只能靠關鍵詞比對；稿件若有寫，請在 maps/{name}.json 的 "
                                    "facts.<id>.value 逐字指認，否則它的條件不會被檢查）")):
        rows = [f for f in result["unrecognized_facts"] if f["has_value"] == has_value]
        if rows:
            lines.append(f"    {note}：")
            lines += ["      - " + " ".join(p for p in (f["id"], f["subject"], f["attribute"], str(f["value"]), f["unit"]) if p)
                      for f in rows]
    return lines


def _lines(title, result, name="original"):
    metrics = result["metrics"]
    lines = [f"{title}（{metrics['length_chars']} 字元）"]
    for key, label in RATIO_LABELS.items():
        lines.append(f"  {label}：{common.show_ratio(metrics[key])}")
        if key == "fact_retention":
            lines += _unrecognized(result, name)
    lines.append(f"  查不到來源的數字：{metrics['untraced_numbers']['count']}")
    lines += [f"    - {i['raw']}（{i['context']}）" for i in metrics["untraced_numbers"]["items"]]
    lines.append(f"  條件錯配：{metrics['mismatch']['count']}")
    lines += [f"    - {i['fact']}：{i['sentence']}" for i in metrics["mismatch"]["items"]]
    lines += [f"  關鍵條件缺失：{a['fact']}.{a['condition']}「{a['text']}」"
              + _borrowed(a) for a in result["critical_absent"]]
    lines += [f"  限定詞遺失：{i['fact']}「{i['qualifier']}」" for i in metrics["qualifier_dropped"]["items"]]
    return [*lines, f"  缺陷：{result['defects']['total']}"]


RATIO_LABELS = {
    "fact_retention": "事實保留", "critical_condition_retention": "關鍵條件保留",
    "bound_sentence": "條件與數值同句", "bound_window_60": "條件在前後 60 字元內",
    "bound_window_120": "條件在前後 120 字元內",
}


def register(sub, common_args):
    one = sub.add_parser("lint", parents=[common_args], help="檢查一份稿件")
    one.add_argument("--draft", required=True, metavar="NAME", help="drafts/ 底下的稿件名稱")
    one.add_argument("--strict", action="store_true", 
                     help="有未溯源數字、錯配、關鍵條件缺失或不在數值同一句、限定詞遺失、超過 --limit 時狀態碼 1")
    one.add_argument("--limit", type=int, metavar="N", help="字元上限，搭配 --strict；定義同 length_chars")
    one.add_argument("--explain", action="store_true", help="逐筆印出事實所在句子與條件的命中位置")
    one.add_argument("--with-notes", action="store_true", help="原稿另外計算正文加註腳的數字")
    one.set_defaults(func=cmd_lint)
