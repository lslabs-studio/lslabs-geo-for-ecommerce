"""對照稿：用訂閱 CLI 開一個全新的對話，只給原廠文案與一句固定的要求。

這份稿代表「直接請 AI 改寫」的結果，所以提示固定，不透露帳本、診斷或檢查規則。
"""
from __future__ import annotations

import re

from . import common
from .common import GpkError
from .readers import Reader

TIMEOUT = 300
PROMPT = """請把這段商品文案改得清楚、有吸引力，保留重要規格和限制。{limit}只回傳一版可直接替換原廠主文的台灣繁體中文文案，不要解釋。

【原廠主文】
{main}

【原廠註腳與補充資料（會保留在頁面其他位置）】
{notes}"""


def build_prompt(main, notes, limit=None):
    return PROMPT.format(limit=f"總長不超過 {limit} 字元。" if limit else "", main=main.strip(),
                         notes=notes.strip() or "（無）")


def clean_reply(reply):
    """只去掉頭尾空白與包住整份的程式碼圍欄。"""
    body = reply.strip()
    fenced = re.fullmatch(r"(`{3,}|~{3,})[^\n]*\n(.*?)\n?\1", body, re.S)
    return fenced[2].strip() if fenced else body


def _ask(reader, prompt):
    """傳輸失敗且沒有回覆時重試一次。"""
    results = []
    for _ in range(2):
        results.append(reader.ask(prompt))
        if results[-1]["problem"] != "transport" or results[-1]["reply"]:
            break
    return results


def cmd_baseline(args):
    if not args.reader:
        raise GpkError("對照稿會將原文交給外部模型並使用額度。確認後請指定 --reader claude 或 --reader codex")
    if not args.model or not args.model.strip():
        raise GpkError("請用 --model 指定帳戶可用的模型。要重現歷史結果時請指定完整版本")
    run = common.run_dir(args)
    name = common.safe_name(args.name)
    if name.split(".")[0] == "original":
        raise GpkError("--name 不能用 original，那是原廠原稿")
    if args.limit is not None and args.limit < 1:
        raise GpkError("--limit 必須是正整數")
    target = run / "drafts" / f"{name}.md"
    if target.exists() and not args.force:
        raise GpkError(f"{target} 已存在，要覆寫請加 --force")
    main = common.load_draft(run, "original")
    if not main.strip():
        raise GpkError("drafts/original.md 是空的，請先用 ledger init 選定主文範圍")
    notes_path = run / "drafts" / "original.notes.md"
    prompt = build_prompt(main, common.read_text(notes_path) if notes_path.exists() else "", args.limit)
    try:
        reader = Reader(args.reader, args.model.strip(), args.effort, TIMEOUT)
        reader.preflight()
        results = _ask(reader, prompt)
    except GpkError as exc:
        raise GpkError(str(exc), common.UNAVAILABLE) from None

    result = results[-1]
    stamp = re.sub(r"\D", "", result["ended_at"])[:14]
    folder, number = run / "receipts" / "baseline", 1
    while (receipt := folder / f"{name}-{stamp}-{number}.json").exists():  # 不覆寫先前的收據
        number += 1
    text = clean_reply(result["reply"] or "")
    problem = result["problem"] or (None if text else "empty")
    common.write_json(receipt, {
        "schema": "gpk.baseline/1", "draft": name, "reader": reader.name, "requested_model": reader.model,
        "effort": reader.effort, "limit": args.limit, "prompt_sha256": common.sha_text(prompt),
        **result, "problem": problem, "attempts": len(results),
        "draft_sha256": None if problem else common.sha_text(text + "\n"), "prompt": prompt})
    outputs = [receipt]
    status = common.UNAVAILABLE if problem else common.OK
    if not problem:
        outputs.append(common.write_text(target, text + "\n"))
    inputs = [run / "drafts" / "original.md", notes_path]
    common.record(run, "baseline", inputs, outputs, status, draft=name, reader=reader.name,
                  requested_model=reader.model, model=result["model"])
    if problem:
        reason = PROBLEMS.get(problem, "呼叫失敗")
        raise GpkError(f"{reason}：{result['detail'] or '沒有細節'}。沒有寫入稿件，收據在 {receipt}", status)
    length = len(text)
    lines = [f"已寫入 {target}（{length} 字元，實際模型 {result['model'] or '未回報'}）", f"收據：{receipt}"]
    if args.limit and length > args.limit:
        lines.append(f"注意：回覆超過要求的 {args.limit} 字元，已原樣保存")
    if result["warning"]:
        lines.append(f"注意：{result['warning']}")
    common.emit(args, {"ok": True, "draft": str(target), "receipt": str(receipt), "length_chars": length,
                       "over_limit": bool(args.limit and length > args.limit), "model": result["model"],
                       "requested_model": reader.model, "warning": result["warning"]}, lines)
    return status


PROBLEMS = {"quota": "訂閱額度問題，已停止", "api_key": "登入方式不符，已停止", "isolation": "對話沒有隔離乾淨，已停止",
            "model": "實際模型與要求不符，已停止", "transport": "CLI 沒有回傳完整結果", "empty": "模型回覆是空的"}


def register(sub, common_args):
    one = sub.add_parser("baseline", parents=[common_args], help="直接請 AI 改寫一版，當作對照稿")
    one.add_argument("--reader", choices=("claude", "codex"), help="必填，會將原文送到指定模型並使用訂閱額度")
    one.add_argument("--model", help="必填，指定帳戶可用的模型或別名。要固定版本時請填完整型號")
    one.add_argument("--effort", default="medium")
    one.add_argument("--name", default="direct", help="稿件名稱，預設 direct")
    one.add_argument("--limit", type=int, metavar="N", help="在要求中加上字元上限")
    one.add_argument("--force", action="store_true", help="覆寫既有的同名稿件")
    one.set_defaults(func=cmd_baseline)
