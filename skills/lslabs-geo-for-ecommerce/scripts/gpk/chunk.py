"""固定切段。同一份文字永遠切出同樣的結果。"""
from __future__ import annotations

import re

from . import text
from .common import GpkError

METHODS = ("whole", "paragraph", "sentence", "fixed80", "fixed160")


def chunk(passage, method):
    """回傳 text.Span 清單，位置對應原文。空白段不算。"""
    if method == "whole":
        body = passage.strip()
        start = passage.find(body) if body else 0
        return [text.Span(start, start + len(body), body)] if body else []
    if method == "paragraph":
        return text.paragraphs(passage)
    if method == "sentence":
        return text.sentences(passage)
    fixed = re.fullmatch(r"fixed([1-9]\d*)", method)
    if not fixed:
        raise GpkError(f"不認得的切法：{method}")
    size = int(fixed[1])
    pieces = (text.Span(at, min(at + size, len(passage)), passage[at:at + size])
              for at in range(0, len(passage), size))
    return [p for p in pieces if p.text.strip()]
