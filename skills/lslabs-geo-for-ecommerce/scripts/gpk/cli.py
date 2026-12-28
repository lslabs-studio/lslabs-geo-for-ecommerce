"""命令列入口。"""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__, baseline, common, diagnose, ledger, lint, probes, report, verify
from .common import GpkError


def build_parser():
    parser = argparse.ArgumentParser(prog="gpk", description="GEO 商品頁的事實、條件與摘錄檢查工具")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--run", required=True, metavar="DIR", help="本次執行的資料夾")
    shared.add_argument("--json", action="store_true", help="在標準輸出印單一 JSON")
    try:
        from . import capture
    except ImportError:
        capture = None
    if capture:
        capture.register(sub)
    for module in (ledger, diagnose, baseline, probes, lint, verify, report):
        module.register(sub, shared)
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args) or 0
    except GpkError as exc:
        if getattr(args, "json", False):
            common.line(json.dumps({"ok": False, "error": str(exc), "reasons": exc.reasons}, ensure_ascii=False, indent=2))
        else:
            common.line(f"錯誤：{exc}", file=sys.stderr)
            for reason in exc.reasons:
                common.line(f"  - {reason}", file=sys.stderr)
        return exc.code
