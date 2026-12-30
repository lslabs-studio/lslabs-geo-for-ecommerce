"""成對驗證問題的規則檢查。"""
from __future__ import annotations

from difflib import SequenceMatcher

from . import common
from . import ledger as ledgers
from .common import GpkError
from .text import normalize

SCHEMA = "gpk.probes/1"
KINDS = {"threshold", "mode", "aggregate", "max_claim", "missing", "distractor"}
UNPAIRED_KINDS = {"missing", "distractor"}  # 不必成對，也不進可答率分母
NO_REASONS = {"contradicted", "not_covered"}
PAIR_RULE = "missing 與 distractor 以外的題目必須成對；限定詞題（needs.qualifier 為 true，或 kind 為 max_claim）也一樣"
MIN_SHARE = 0.3


def load(run):
    data = common.read_json(run / "probes.json")
    if not isinstance(data, dict) or not isinstance(data.get("probes"), list):
        raise GpkError("probes.json 缺少 probes 陣列")
    return data


def pairs(probes):
    found = {}
    for probe in probes:
        if (isinstance(probe.get("pair"), str) and probe["pair"]
                and isinstance(probe.get("kind"), str) and probe["kind"] not in UNPAIRED_KINDS):
            found.setdefault(probe["pair"], []).append(probe)
    return found


def check(data, ledger):
    """回傳 (errors, warnings)。"""
    errors, warnings = [], []

    def error(where, field, reason):
        errors.append({"where": where, "field": field, "reason": reason})

    if data.get("schema") != SCHEMA:
        error("probes.json", "schema", f"應為 {SCHEMA}，實際為 {data.get('schema')!r}")
    probes = data.get("probes")
    if not isinstance(probes, list) or not probes or not all(isinstance(p, dict) for p in probes):
        error("probes", "probes", "必須是至少一題的物件陣列")
        return errors, warnings
    facts = {f["id"]: f for f in ledger["facts"]}
    _check_questions(probes, facts, error, warnings)
    _check_pairs(probes, error, warnings)
    for gold in ("yes", "no"):
        count = sum(p.get("gold") == gold for p in probes)
        if count < MIN_SHARE * len(probes):
            error("probes", "gold", f"{gold} 只有 {count}/{len(probes)} 題，低於三成")
    return errors, warnings


def _check_questions(probes, facts, error, warnings):
    ids, questions = set(), {}
    for number, probe in enumerate(probes, 1):
        where = probe["id"] if isinstance(probe.get("id"), str) and probe["id"] else f"第 {number} 題"
        bad = [name for name in ("pair", "kind", "no_reason")
               if probe.get(name) is not None and not isinstance(probe[name], str)]
        if bad:
            for field in bad:
                error(where, field, "必須是文字")
            continue
        if not isinstance(probe.get("id"), str) or not probe["id"]:
            error(where, "id", "沒有 id")
        elif probe["id"] in ids:
            error(where, "id", "id 重複")
        else:
            ids.add(probe["id"])
        question = probe.get("question")
        if not isinstance(question, str) or not question.strip():
            error(where, "question", "沒有題目")
        elif normalize(question) in questions:
            error(where, "question", f"與 {questions[normalize(question)]} 的題目相同")
        else:
            questions[normalize(question)] = where
        if probe.get("gold") not in ("yes", "no"):
            error(where, "gold", f"應為 yes 或 no，實際為 {probe.get('gold')!r}")
        if probe.get("kind") not in KINDS:
            error(where, "kind", f"應為 {'、'.join(sorted(KINDS))} 之一，實際為 {probe.get('kind')!r}")
        _check_needs(error, where, probe, facts)
        _check_kind(error, warnings, where, probe)


def _check_pairs(probes, error, warnings):
    for name, members in pairs(probes).items():
        if len(members) != 2:
            error(name, "pair", f"一對應有 2 題，實際 {len(members)} 題。{PAIR_RULE}")
            continue
        a, b = members
        if a.get("gold") == b.get("gold"):
            error(name, "pair", f"{a.get('id')} 與 {b.get('id')} 的 gold 相同")
        alike = SequenceMatcher(None, str(a.get("question")), str(b.get("question"))).ratio()
        if alike < 0.5:
            warnings.append({"where": name, "field": "question", "reason": "兩題用字差異很大，請確認只改了一個條件"})


def _check_kind(error, warnings, where, probe):
    needs = probe.get("needs")
    has_fact = isinstance(needs, dict) and needs.get("fact") is not None
    if probe.get("kind") == "missing" and has_fact:
        error(where, "needs.fact", "missing 題表示頁面沒有這項資料，needs.fact 必須是 null；"
                                   "題目提到某筆事實的數字但問別的事，請改用 distractor")
    if probe.get("kind") not in UNPAIRED_KINDS:
        if not probe.get("pair"):
            error(where, "pair", PAIR_RULE)
        if isinstance(needs, dict) and not has_fact:
            warnings.append({"where": where, "field": "kind", "reason": "沒有 needs.fact 的題目通常是 missing 或 distractor"})
    reason = probe.get("no_reason")
    if reason is not None and reason not in NO_REASONS:
        error(where, "no_reason", f"應為 {'、'.join(sorted(NO_REASONS))} 之一，實際為 {reason!r}")
    elif reason is None and probe.get("gold") == "no":
        warnings.append({"where": where, "field": "no_reason", "reason": "gold 為 no，建議註明 contradicted 或 not_covered"})
    elif reason and probe.get("gold") == "yes":
        warnings.append({"where": where, "field": "no_reason", "reason": "gold 為 yes 時不需要 no_reason"})


def _check_needs(error, where, probe, facts):
    needs = probe.get("needs")
    if isinstance(needs, dict) and not isinstance(needs.get("qualifier", False), bool):
        error(where, "needs.qualifier", "必須是 true 或 false")
    if not isinstance(needs, dict) or "fact" not in needs:
        error(where, "needs", "必須是含 fact 的物件（頁面沒有這項資料時 fact 為 null）")
        return
    conditions = needs.get("conditions", [])
    if not isinstance(conditions, list):
        error(where, "needs.conditions", "必須是陣列")
        return
    if needs["fact"] is None:
        if probe.get("gold") != "no":
            error(where, "gold", "needs.fact 為 null 的題目 gold 必須是 no")
        if conditions:
            error(where, "needs.conditions", "needs.fact 為 null 時不能指定條件")
        return
    fact = facts.get(needs["fact"]) if isinstance(needs["fact"], str) else None
    if not fact:
        error(where, "needs.fact", f"帳本沒有事實 {needs['fact']!r}")
        return
    if needs.get("qualifier") and not fact.get("qualifier"):
        error(where, "needs.qualifier", f"事實 {fact['id']} 沒有 qualifier 欄位，若限定詞被建成了條件，請改用 needs.conditions")
    known = {c["id"] for c in fact["conditions"]}
    for cid in conditions:
        if not isinstance(cid, str) or cid not in known:
            error(where, "needs.conditions", f"事實 {fact['id']} 沒有條件 {cid!r}")


def load_checked(run, ledger):
    data = load(run)
    errors, _ = check(data, ledger)
    if errors:
        raise GpkError("驗證問題未通過檢查，請先執行 probes check", common.FAILED, ledgers.reasons(errors))
    return data["probes"]


def cmd_check(args):
    run = common.run_dir(args)
    _, ledger = ledgers.load_checked(run)
    data = load(run)
    errors, warnings = check(data, ledger)
    status = common.FAILED if errors else common.OK
    lines = [f"題目 {len(data['probes'])} 題，錯誤 {len(errors)} 項，提醒 {len(warnings)} 項"]
    lines += ["錯誤：" + r for r in ledgers.reasons(errors)] + ["提醒：" + r for r in ledgers.reasons(warnings)]
    common.emit(args, {"ok": not errors, "probes": len(data["probes"]), "errors": errors, "warnings": warnings},
                lines)
    common.record(run, "probes check", [run / "facts.json", run / "probes.json"], status=status)
    return status


def register(sub, common_args):
    group = sub.add_parser("probes", help="成對驗證問題").add_subparsers(dest="action", required=True)
    one = group.add_parser("check", parents=[common_args], help="檢查題目規則")
    one.set_defaults(func=cmd_check)
