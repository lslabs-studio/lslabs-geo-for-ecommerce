"""核對帳本引用、數值與單位對應的原文範圍。"""
from __future__ import annotations

import re

from . import text


def locate(passage, quote):
    """保留詞界與數字邊界。只有歸一時移除的上標註腳可以單獨逐字定位。"""
    found = text.find_all(passage, quote)
    if not found and quote.strip() and all(c in text.SUPERSCRIPTS for c in quote.strip()):
        found = [(m.start(), m.end()) for m in re.finditer(re.escape(quote.strip()), passage)]
    return found

def _header_match(quote, value, unit, block_text):
    """數值沒帶單位，而單位寫在引文任何地方或區塊的欄名裡。"""
    return bool(unit and _bare_spans(quote, value)
                and any(text.mentions_unit(t, unit) for t in (quote, row_header(block_text))))


def row_header(line):
    """規格列的欄名：第一個直線或冒號之前的文字。Markdown 表格開頭的直線不算。"""
    body = line.strip().lstrip("|").strip()
    cut = re.search(r"[|:：]", body)
    return body[:cut.start()] if cut else ""


def _value_problem(quote, value, unit):
    wanted = text.parse_quantity(value, "")
    near = [n for n in text.numeric_expressions(quote)
            if n.kind != "marker" and wanted and set(wanted.values) & {n.value, *n.values}]
    if near and unit:
        n = near[0]
        around = quote[n.span[0]:n.span[1] + 12].strip()
        return (f"數值有找到，單位寫法對不上：帳本寫「{unit}」，引文附近是「{around}」。"
                "複合單位要整個照抄（例如 m³/h），範圍值可以只填其中一端；"
                "單位寫在欄名時，欄名要和數值在同一個區塊")
    return f"引文裡找不到「{value} {unit}」".replace(" 」", "」") + "。範圍值可以填整段（16-53）或其中一端（53）"


def value_in(passage, value, unit):
    """數值與單位是否出現在這段文字。"""
    return bool(value_spans(passage, value, unit))


MAX_UNIT_GAP = 12


def value_spans(passage, value, unit):
    """找數值與單位在文字中的位置。

    依序：數值與單位都相同；數值相同、量詞可互換（150 台與 150 個）；數值沒寫單位、
    單位寫在同一句別處或該列欄名（表格常見）。單位不在單位表時，改看數值與單位字串
    是否相距 12 個字元以內，再看欄名。讀不成數字的值用逐字比對。
    """
    beside, apart = _match_spans(passage, value, unit)
    return beside or apart or _count_spans(passage, value, unit)


def _count_spans(passage, value, unit):
    """數量事實的其他寫法：「兩個」優先，其次是沒帶量詞的「2×」「雙」。"""
    wanted = text.parse_quantity(value, unit)
    if not wanted or wanted.unit not in text.COUNT_UNITS:
        return []
    found = [n for n in text.numeric_expressions(passage) if n.value == wanted.value]
    return ([n.span for n in found if n.unit in text.COUNT_UNITS]
            or [n.span for n in found if n.kind == "count" and not n.unit])


def mention_spans(passage, fact, quote):
    """mention 的引文裡屬於這筆事實的數值。範圍值只寫其中一端也算。"""
    value, unit = str(fact.get("value") or ""), str(fact.get("unit") or "")
    found = value_spans(quote, value, unit)
    wanted = text.parse_quantity(value, unit)
    ends = wanted.values if wanted and len(wanted.values) > 1 else ()
    found = found or [s for end in ends for s in value_spans(quote, end, unit)]
    return [(at + a, at + b) for at, stop in locate(passage, quote) if passage[at:stop] == quote for a, b in found]


def _match_spans(passage, value, unit):
    """回傳（單位緊鄰數值的位置，單位取自同句或欄名的位置）。"""
    value, unit = str(value or ""), str(unit or "")
    if not value:
        return [], []
    wanted = text.parse_quantity(value, unit)
    whole = wanted is not None and wanted.span[1] == len(f"{value} {unit}".strip())
    apart = [span for span in _bare_spans(passage, value) if _unit_nearby(passage, span, unit)] if unit else []
    if unit and not text.known_unit(unit) and not (whole and wanted.unit):
        return _literal_spans(passage, value, unit), apart
    if wanted is None:
        return text.find_all(passage, f"{value} {unit}".strip(), fold=True), []
    found = [n for n in text.numeric_expressions(passage) if n.kind not in ("marker", "model")]

    def same(n, unit_of):
        if unit_of(n.unit) != unit_of(wanted.unit):
            return False
        return n.value == wanted.value or (len(wanted.values) == 1 and (wanted.values[0] in n.values
                                                                        or wanted.atoms[0] in n.atoms))

    exact = [n.span for n in found if same(n, str)]
    exact += [n.span for n in found if not wanted.unit and wanted.atoms[0] in n.atoms and n.span not in exact]
    return sorted(exact) or [n.span for n in found if same(n, counter_class)], apart


def _bare_spans(passage, value):
    """沒帶單位的同值數字；範圍的任一端也算。"""
    wanted = text.parse_quantity(value, "")
    return [n.span for n in text.numeric_expressions(passage)
            if wanted and n.kind in ("bare", "count") and not n.unit
            and (n.value == wanted.value or (len(wanted.values) == 1 and wanted.value in n.values))]


def counter_class(unit):
    """可互換的量詞歸成同一個。"""
    return "個" if unit in text.SAME_COUNTERS else unit


def _literal_spans(passage, value, unit):
    """單位不在單位表：數值與單位字串都出現，且相距不超過 12 個字元。"""
    wanted = text.parse_quantity(value, "")
    spots = [n.span for n in text.numeric_expressions(passage)
             if wanted and n.kind != "marker" and (n.value == wanted.value or wanted.value in n.values)]
    # 「900 萬」會讀成 9000000，帳本可能寫 900 加「萬…」，所以也看數值字串本身
    spots += [(a, b) for a, b in text.find_all(passage, value, fold=True)
              if (a, b) not in spots and not re.search(r"\d[.,]$", passage[:a]) and not re.match(r"[.,]\d", passage[b:])]
    units = text.find_all(passage, unit, fold=True)
    return [s for s in spots if any(max(a - s[1], s[0] - b, 0) <= MAX_UNIT_GAP for a, b in units)]


def _unit_nearby(passage, span, unit):
    """單位是否寫在同一句，或同一列的欄名。"""
    for sentence in text.sentences(passage):
        if sentence.start <= span[0] < sentence.end and text.mentions_unit(sentence.text, unit):
            return True
    start = passage.rfind("\n", 0, span[0]) + 1
    return text.mentions_unit(row_header(passage[start:].split("\n", 1)[0]), unit)
