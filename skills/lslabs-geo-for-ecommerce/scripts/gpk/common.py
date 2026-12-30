"""檔案讀寫、雜湊、執行紀錄與錯誤型別。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import __version__

OK, FAILED, USAGE, UNAVAILABLE = 0, 1, 2, 3
CONTENT_ZONES = ("main", "unknown")  # Shared by capture, comparison and ledger selection.


class GpkError(Exception):
    """帶狀態碼的錯誤。reasons 是逐項原因。"""

    def __init__(self, message, code=USAGE, reasons=None):
        super().__init__(message)
        self.code = code
        self.reasons = reasons or []


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def io_path(path):
    """Use an extended Windows path for deep receipt trees without changing stored names."""
    path = Path(path)
    if os.name != "nt":
        return path
    absolute = os.path.abspath(path)
    if absolute.startswith(("\\\\?\\", "\\\\.\\")) or len(absolute.encode("utf-16-le")) < 470:
        return path
    if absolute.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + absolute[2:])
    return Path("\\\\?\\" + absolute)


def sha_file(path):
    return hashlib.sha256(io_path(path).read_bytes()).hexdigest()


def read_text(path):
    path = io_path(path)
    try:
        return path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise GpkError(f"找不到檔案：{path}") from None
    except UnicodeDecodeError:
        raise GpkError(f"檔案不是 UTF-8：{path}") from None


def read_json(path, optional=False):
    path = io_path(path)
    if optional and not path.exists():
        return None
    try:
        return json.loads(read_text(path))
    except json.JSONDecodeError as exc:
        raise GpkError(f"JSON 格式錯誤：{path}（第 {exc.lineno} 行：{exc.msg}）") from None


def write_text(path, text):
    destination = io_path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=destination.parent, encoding="utf-8",
                                         newline="\n", suffix=".tmp", delete=False) as file:
            temporary = Path(file.name)
            file.write(text)
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return Path(path)


def write_json(path, data):
    return write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def run_dir(args):
    path = Path(args.run)
    if not path.is_dir():
        raise GpkError(f"執行資料夾不存在：{path}")
    return path


def safe_name(name):
    if not re.fullmatch(r"[\w][\w.\-]*", name or ""):
        raise GpkError(f"稿件名稱只能用文字、數字、點、底線與連字號：{name!r}")
    return name


def evidence_hashes(run, names=(), *, probes=False, reader=False):
    """Record absent optional files too. Adding a map changes what the checker can see."""
    files = ["snapshot.json", "facts.json"]
    for name in names:
        stem = safe_name(name)
        files.extend([f"drafts/{stem}.md", f"maps/{stem}.json"])
    if probes:
        files.extend(["probes.json", "verify/retrieval.json"])
    if reader:
        files.append("verify/reader.json")
    return {filename: sha_file(run / filename) if io_path(run / filename).is_file() else None
            for filename in files}


def load_draft(run, name):
    return read_text(run / "drafts" / f"{safe_name(name)}.md")


def record(run, command, inputs=(), outputs=(), status=OK, **details):
    """在 run.json 附加一筆執行紀錄。"""
    path = run / "run.json"
    log = read_json(path, optional=True) or []
    if not isinstance(log, list):
        raise GpkError(f"run.json 必須是陣列：{path}")

    def hashes(files):
        found = {}
        for file in files:
            file = Path(file)
            if file.is_file():
                found[file.relative_to(run).as_posix()] = sha_file(file)
        return found

    log.append({"command": command, "at": now(), "version": __version__, "status": status,
                "inputs": hashes(inputs), "outputs": hashes(outputs), **details})
    write_json(path, log)


def line(value, *, file=None):
    stream = sys.stdout if file is None else file
    stream.write(str(value) + "\n")


def emit(args, payload, lines):
    """--json 時印單一 JSON，否則印給人看的文字。"""
    if getattr(args, "json", False):
        line(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        line("\n".join(lines))


def ratio(num, den):
    return {"num": num, "den": den, "value": round(num / den, 4) if den else None}


def show_ratio(item):
    if not item:
        return "未執行"
    if not item["den"]:
        return "無適用項目"
    return f"{item['num']}/{item['den']}（{item['num'] / item['den']:.0%}）"
