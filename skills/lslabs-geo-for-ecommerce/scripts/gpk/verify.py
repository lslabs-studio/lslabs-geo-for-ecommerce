"""對照驗證：固定切段、BM25 檢索，以及選用的判讀模型。

給外部程式的穩定介面，都不讀寫檔案：

    build_prompt(passage, question) -> str
        提示文字固定。收據以它的 SHA-256 為鍵，改一個字就會讓既有收據失效。
    view_passages(draft_text, ledger, probe, views, searched="paragraph", mapping=None) -> dict
        回傳 {切法: 給判讀模型看的那一段}。views 可為清單或逗號分隔字串。
    parse_reply(text) -> dict
        回傳 {"valid", "verdict", "quote", "strict"}。valid 為 False 時 verdict 為 None。
"""
from __future__ import annotations

import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from uuid import uuid4

from . import bm25, chunk, common, text
from . import ledger as ledgers
from . import probes as probing
from .common import GpkError, ratio, show_ratio
from .diagnose import CHUNK_LABELS, complete_in, says_any
from .lint import Locator, lint_draft, lint_with_notes, resolve_map
from .readers import Reader

WITH_NOTES = "original+notes"  # 摘要裡「原稿正文加註腳」的名稱，不進判讀模型
DEFAULT_VIEWS = "whole,sentence,fixed80,bm25_1"
SEARCHED = tuple(m for m in chunk.METHODS if m != "whole")
PROMPT = """以下是某商品頁的一段文字：

<<<
{passage}
>>>

問題：{question}

只根據上面這段文字判斷，不得使用這段文字以外的知識。
yes 表示這段文字有明文支持；no 表示不符合，或這段文字不足以判斷。
只回覆一個 JSON 物件，不要加其他文字：
{{"verdict":"yes|no","quote":"…"}}
quote 必須從上面這段文字逐字摘出作為依據，沒有就填空字串。"""


# ---- 不需要模型的部分 ----

def needs_of(probe, ledger_facts):
    """這題需要的 (事實, 條件, 限定詞說法)。沒寫 conditions 時採該事實的全部關鍵條件。

    missing 與 distractor 題沒有可答與否的問題，事實回傳 None。
    """
    needs = probe["needs"]
    if needs["fact"] is None or probe.get("kind") in probing.UNPAIRED_KINDS:
        return None, [], []
    fact = ledger_facts[needs["fact"]]
    words = [fact["qualifier"], *(fact.get("qualifier_aliases") or [])] if needs.get("qualifier") else []
    if "conditions" in needs:
        return needs["fact"], needs["conditions"], words
    return needs["fact"], [c["id"] for c in fact["conditions"] if c.get("critical")], words


def retrieval(draft, where, probes):
    """回傳逐題結果：各切法是否同段可答，以及 BM25 取回段是否含完整證據。"""
    rows = []
    pieces = {m: chunk.chunk(draft, m) for m in chunk.METHODS}
    for probe in probes:
        fid, cids, words = needs_of(probe, where.facts)
        row = {"id": probe["id"], "pair": probe.get("pair"), "gold": probe["gold"],
               "kind": probe.get("kind"), "fact": fid,
               "chunks": {}, "bm25": {}}
        for method in chunk.METHODS:
            full = [i for i, p in enumerate(pieces[method]) if fid and complete_in(where, fid, cids, p, words)]
            row["chunks"][method] = {"answerable": bool(full) if fid else None, "complete": full}
        for method in SEARCHED:
            order = [i for i, _ in bm25.rank(probe["question"], [p.text for p in pieces[method]])]
            row["bm25"][method] = {"top": order[:2]}
            for k in (1, 2):
                got = [pieces[method][i] for i in order[:k]]
                row["bm25"][method][f"top{k}"] = _covered(where, fid, cids, got, words) if fid else None
        rows.append(row)
    return rows


def _covered(where, fid, cids, spans, words=()):
    """取回的幾段合起來是否含完整證據。"""
    if any(complete_in(where, fid, cids, s, words) for s in spans):
        return True
    if words and not any(says_any(where, words, s) for s in spans):
        return False
    has_value = any(complete_in(where, fid, [], s) for s in spans)
    return has_value and all(any(s.start <= h.start and h.end <= s.end for s in spans
                                 for h in where.conditions[fid][c]) for c in cids)


def summarize_retrieval(rows):
    asked = [r for r in rows if r["fact"]]
    couples = [m for m in probing.pairs(rows).values() if all(r["fact"] for r in m)]

    def pair_ok(members, method):
        first, second = (set(r["chunks"][method]["complete"]) for r in members)
        return bool(first & second)

    result = {"chunks": {}, "bm25": {}}
    for method in chunk.METHODS:
        result["chunks"][method] = {
            "probes": ratio(sum(r["chunks"][method]["answerable"] for r in asked), len(asked)),
            "pairs": ratio(sum(pair_ok(m, method) for m in couples), len(couples))}
    for method in SEARCHED:
        result["bm25"][method] = {}
        for k in ("top1", "top2"):
            result["bm25"][method][k] = {
                "probes": ratio(sum(r["bm25"][method][k] for r in asked), len(asked)),
                "pairs": ratio(sum(all(r["bm25"][method][k] for r in m) for m in couples), len(couples))}
    return result


# ---- 判讀模型 ----

def parse_views(value):
    views = [v.strip() for v in value.split(",") if v.strip()]
    for view in views:
        if view != "bm25_1" and view not in chunk.METHODS and not re.fullmatch(r"fixed[1-9]\d*", view):
            raise GpkError(f"不認得的切法：{view}")
    if not views:
        raise GpkError("--views 不可為空")
    return views


def pick_passage(draft, where, probe, view, searched="paragraph"):
    """決定給判讀模型看哪一段。"""
    pieces = chunk.chunk(draft, searched if view == "bm25_1" else view)
    if not pieces:
        raise GpkError("稿件是空的，無法擷取判讀片段")
    if view != "bm25_1":
        if view == "whole":
            return pieces[0].text
        value = where.best(probe["needs"]["fact"]) if probe["needs"]["fact"] else None
        if value:
            return next(p.text for p in pieces if p.start <= value.start < p.end)
    return pieces[bm25.rank(probe["question"], [p.text for p in pieces])[0][0]].text


@dataclass(frozen=True)
class PassageOptions:
    searched: str = "paragraph"
    mapping: dict | None = None


def view_passages(draft_text, ledger, probe, views, *args, **kwargs):
    """穩定介面，見模組說明。"""
    options = PassageOptions(*args, **kwargs)
    where = Locator(draft_text, ledger, resolve_map(options.mapping, ledger, draft_text))
    names = parse_views(views if isinstance(views, str) else ",".join(views))
    return {view: pick_passage(draft_text, where, probe, view, options.searched) for view in names}


def build_prompt(passage, question):
    return PROMPT.format(passage=passage, question=question)


def parse_reply(reply):
    """穩定介面，見模組說明。答案要是回覆中唯一帶有 verdict 的 JSON 物件。"""
    invalid = {"valid": False, "verdict": None, "quote": "", "strict": False}

    def unique(items):
        if len({k for k, _ in items}) != len(items):
            raise ValueError("重複的鍵")
        return dict(items)

    decoder = json.JSONDecoder(object_pairs_hook=unique)
    found, at = [], 0
    while (at := reply.find("{", at)) >= 0:
        try:
            value, at = decoder.raw_decode(reply, at)
        except ValueError:
            at += 1
            continue
        if "verdict" in value:
            found.append(value)
    if len(found) != 1 or found[0]["verdict"] not in ("yes", "no"):
        return invalid
    answer = found[0]
    quote = answer.get("quote", "")
    if not isinstance(quote, str):
        return invalid
    try:
        whole = json.loads(reply)
    except ValueError:
        whole = None
    return {"valid": True, "verdict": answer["verdict"], "quote": quote,
            "strict": whole == answer and set(answer) == {"verdict", "quote"}}


class Batch:
    """同樣的提示只呼叫一次，收據已存在就不重跑。"""

    def __init__(self, reader, folder, limit, workers, allow_warning=False):
        self.reader, self.folder, self.limit = reader, folder, limit
        self.workers, self.allow_warning = workers, allow_warning
        self.calls, self.stopped = 0, None
        self.failures = {}
        self._lock = threading.Lock()

    def path(self, key):
        return self.folder / f"{key}.json"

    def saved(self, key):
        path = self.path(key)
        if not common.io_path(path).exists():
            return None
        receipt = common.read_json(path)
        expected = {"schema": "gpk.receipt/1", "prompt_sha256": key, "reader": self.reader.name,
                    "requested_model": self.reader.model, "effort": self.reader.effort, "problem": None}
        if not (isinstance(receipt, dict)
                and all(k in receipt and receipt[k] == value for k, value in expected.items())
                and isinstance(receipt.get("prompt"), str) and common.sha_text(receipt["prompt"]) == key
                and "model" in receipt and self.reader.accepts_model(receipt["model"])
                and isinstance(receipt.get("reply"), str)):
            raise GpkError(f"判讀收據與這次要求不符或內容不完整：{path}。請先核對，未自動重跑")
        return receipt

    def run(self, prompts):
        """prompts：{sha: 提示}。"""
        todo = [(k, p) for k, p in prompts.items() if self.saved(k) is None]
        if not todo:
            return
        if self.limit > 0:
            self.reader.preflight()
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            jobs = [pool.submit(self._one, k, p) for k, p in todo]
            try:
                for job in jobs:
                    job.result()
            except BaseException:
                self._stop("error", "執行中斷")
                raise

    def _stop(self, reason, detail):
        with self._lock:
            self.stopped = self.stopped or {"reason": reason, "detail": detail}

    def _take(self):
        with self._lock:
            if self.stopped:
                return False
            if self.calls >= self.limit:
                self.stopped = {"reason": "limit", "detail": f"已達 --limit {self.limit} 次呼叫，其餘未執行"}
                return False
            self.calls += 1
            return True

    def _one(self, key, prompt):
        for attempt in (1, 2):
            if not self._take():
                return
            result = self.reader.ask(prompt)
            receipt = {"schema": "gpk.receipt/1", "prompt_sha256": key, "reader": self.reader.name,
                       "requested_model": self.reader.model, "effort": self.reader.effort, "attempt": attempt,
                       **result, "prompt": prompt}
            if result["stop"]:
                self._stop(result["problem"], result["detail"])
            elif result["warning"] and not self.allow_warning:
                self._stop("quota_warning", f"{result['warning']}。確定要繼續請加 --allow-warning")
            if not result["problem"]:
                common.write_json(self.path(key), receipt)
                with self._lock:
                    self.failures.pop(key, None)
                return
            stamp = re.sub(r"\D", "", result["ended_at"])[:14]
            # Keep the full prompt key in the receipt. Failed retries can share a timestamp.
            common.write_json(self.folder / "failed" / f"{stamp}.{attempt}.{uuid4().hex}.json", receipt)
            with self._lock:
                self.failures[key] = "quota" if result["problem"] == "quota" else "transport"
            if result["stop"] or result["reply"]:
                return


def score(row, receipt, failure, where):
    """逐筆計分。格式失敗、傳輸失敗、額度中止、未執行都不算答錯。"""
    if receipt is None:
        return {**row, "outcome": failure or "not_run"}
    answer = parse_reply(receipt["reply"] or "")
    row = {**row, "reply": receipt["reply"], "strict_format": answer["strict"], "model": receipt["model"]}
    if not answer["valid"]:
        return {**row, "outcome": "format"}
    fact = where.facts.get(row["fact"])
    quote = answer["quote"]
    has_value = None
    if fact and fact.get("value") and row["kind"] not in probing.UNPAIRED_KINDS:
        has_value = ledgers.value_in(quote, fact["value"], fact.get("unit"))
    return {**row, "outcome": "answered", "verdict": answer["verdict"], "quote": quote,
            "correct": answer["verdict"] == row["gold"],
            "quote_verbatim": text.contains(row["passage"], quote) if quote.strip() else None,
            "quote_has_value": has_value}


def summarize_reader(rows):
    result = {}
    for row in rows:
        result.setdefault(row["draft"], {}).setdefault(row["view"], []).append(row)
    return {draft: {view: _reader_cell(items) for view, items in views.items()} for draft, views in result.items()}


def _reader_cell(rows):
    answered = [r for r in rows if r["outcome"] == "answered"]
    yes, no = ([r for r in answered if r["gold"] == g] for g in ("yes", "no"))
    couples = [m for m in probing.pairs(answered).values() if len(m) == 2]
    quoted = [r for r in answered if r["quote_verbatim"] is not None]
    valued = [r for r in answered if r["quote_has_value"] is not None]
    failures = {k: sum(r["outcome"] == k for r in rows) for k in ("format", "transport", "quota", "not_run")}
    return {"jobs": len(rows), "correct": ratio(sum(r["correct"] for r in answered), len(answered)),
            "yes_correct": ratio(sum(r["correct"] for r in yes), len(yes)),
            "no_correct": ratio(sum(r["correct"] for r in no), len(no)),
            "pairs_correct": ratio(sum(all(r["correct"] for r in m) for m in couples), len(couples)),
            "quote_verbatim": ratio(sum(r["quote_verbatim"] for r in quoted), len(quoted)),
            "quote_has_value": ratio(sum(r["quote_has_value"] for r in valued), len(valued)),
            "strict_format": ratio(sum(r["strict_format"] for r in answered), len(answered)),
            "failures": failures}


def run_reader(args, run, drafts, probes):
    """回傳 (逐筆, 摘要, 輸出檔)。"""
    views = parse_views(args.views)
    reader = Reader(args.reader, args.model, args.effort)
    label = re.sub(r"[^\w.\-]", "_", f"{reader.name}-{reader.model}-{reader.effort}")
    batch = Batch(reader, run / "receipts" / label, args.limit, args.workers, args.allow_warning)
    rows, prompts = [], {}
    for name, (draft, where) in drafts.items():
        for view in views:
            for probe in probes:
                passage = pick_passage(draft, where, probe, view, args.bm25_chunk)
                prompt = build_prompt(passage, probe["question"])
                key = common.sha_text(prompt)
                prompts[key] = prompt
                rows.append({"draft": name, "view": view, "probe": probe["id"], "pair": probe.get("pair"),
                             "gold": probe["gold"], "kind": probe.get("kind"),
                             "no_reason": probe.get("no_reason"), "fact": probe["needs"]["fact"], "passage": passage,
                             "question": probe["question"], "prompt_sha256": key})
    batch.run(prompts)
    rows = [score(r, batch.saved(r["prompt_sha256"]), batch.failures.get(r["prompt_sha256"]), drafts[r["draft"]][1])
            for r in rows]
    summary = {"reader": reader.name, "model": reader.model, "effort": reader.effort, "views": views,
               "bm25_chunk": args.bm25_chunk, "jobs": len(rows), "unique_prompts": len(prompts),
               "calls": batch.calls, "stopped": batch.stopped, "scores": summarize_reader(rows)}
    payload = {"schema": "gpk.reader/1", **{k: v for k, v in summary.items() if k != "scores"}, "rows": rows}
    outputs = [common.write_json(run / "verify" / "reader.json", payload),
               common.write_json(run / "verify" / f"reader-{label}.json", payload)]
    return summary, outputs


# ---- 命令 ----

def cmd_verify(args):
    run = common.run_dir(args)
    names = list(dict.fromkeys(n.strip() for n in args.drafts.split(",") if n.strip()))
    if not names:
        raise GpkError("--drafts 不可為空")
    if args.workers < 1 or args.limit < 0:
        raise GpkError("--workers 至少為 1，--limit 不可為負")
    snapshot, ledger = ledgers.load_checked(run)
    probes = probing.load_checked(run, ledger)
    drafts, linted = {}, {}
    for name in names:
        draft, result, where = lint_draft(run, name, snapshot, ledger)
        drafts[name] = (draft, where)
        linted[name] = result
    scored = dict(drafts)
    if "original" in drafts:
        draft, linted[WITH_NOTES], where = lint_with_notes(run, snapshot, ledger)
        scored[WITH_NOTES] = (draft, where)
    rows = {name: retrieval(draft, where, probes) for name, (draft, where) in scored.items()}
    outputs = [common.write_json(run / "verify" / "retrieval.json", {"schema": "gpk.retrieval/1", "drafts": rows})]
    summary = {"schema": "gpk.verify/1", "at": common.now(), "probes": len(probes),
               "facts_sha256": common.sha_file(run / "facts.json"),
               "probes_sha256": common.sha_file(run / "probes.json"),
               "drafts": {name: {"draft_sha256": common.sha_text(scored[name][0]), "lint": linted[name]["metrics"],
                                 "defects": linted[name]["defects"], **summarize_retrieval(rows[name])}
                          for name in scored},
               "reader": None}
    if args.reader != "none":
        summary["reader"], written = run_reader(args, run, drafts, probes)
        outputs += written
    summary["evidence_sha256"] = common.evidence_hashes(run, names, probes=True, reader=bool(summary["reader"]))
    outputs.append(common.write_json(run / "verify" / "summary.json", summary))
    stopped = (summary["reader"] or {}).get("stopped")
    status = common.FAILED if stopped and stopped["reason"] != "limit" else common.OK
    common.emit(args, summary, _lines(summary))
    inputs = [run / "snapshot.json", run / "facts.json", run / "probes.json",
              *(run / "drafts" / f"{n}.md" for n in names), *(run / "maps" / f"{n}.json" for n in names),
              *([run / "drafts" / "original.notes.md"] if "original" in names else [])]
    common.record(run, "verify", inputs, outputs, status, drafts=names, reader=args.reader)
    return status


def _lines(summary):
    lines = [f"題目 {summary['probes']} 題"]
    for name, item in summary["drafts"].items():
        lines.append("原稿正文加註腳" if name == WITH_NOTES else f"稿件 {name}")
        for method in chunk.METHODS:
            cells = item["chunks"][method]
            line = f"  {CHUNK_LABELS[method]}：單題可答 {show_ratio(cells['probes'])}，成對可答 {show_ratio(cells['pairs'])}"
            if method in item["bm25"]:
                line += (f"，BM25 前 1 段 {show_ratio(item['bm25'][method]['top1']['probes'])}"
                         f"、前 2 段 {show_ratio(item['bm25'][method]['top2']['probes'])}")
            lines.append(line)
    reader = summary["reader"]
    if not reader:
        return lines + ["判讀模型：未執行"]
    lines.append(f"指定的判讀模型 {reader['reader']}／{reader['model']}：{reader['jobs']} 個工作、"
                 f"{reader['unique_prompts']} 個不重複提示、本次呼叫 {reader['calls']} 次")
    for name, views in reader["scores"].items():
        for view, item in views.items():
            failed = sum(item["failures"].values())
            lines.append(f"  {name}／{view}：判定正確 {show_ratio(item['correct'])}，成對皆對 "
                         f"{show_ratio(item['pairs_correct'])}" + (f"，未計分 {failed}" if failed else ""))
    if reader["stopped"]:
        lines.append(f"已停止：{reader['stopped']['detail']}")
    return lines


def register(sub, common_args):
    one = sub.add_parser("verify", parents=[common_args], help="對照驗證多份稿件")
    one.add_argument("--drafts", required=True, help="稿件名稱，以逗號分隔")
    one.add_argument("--reader", choices=("none", "claude", "codex"), default="none", help="判讀模型，預設不執行")
    one.add_argument("--model", help="判讀模型名稱（claude 預設 haiku，codex 必填）")
    one.add_argument("--effort", default="low")
    one.add_argument("--views", default=DEFAULT_VIEWS, help=f"判讀用的切法，預設 {DEFAULT_VIEWS}")
    one.add_argument("--bm25-chunk", default="paragraph", choices=SEARCHED, help="bm25_1 從哪種切段裡取")
    one.add_argument("--limit", type=int, default=200, help="本次最多呼叫幾次，預設 200")
    one.add_argument("--workers", type=int, default=3)
    one.add_argument("--allow-warning", action="store_true", help="額度即將用盡的警告出現時仍繼續")
    one.set_defaults(func=cmd_verify)
