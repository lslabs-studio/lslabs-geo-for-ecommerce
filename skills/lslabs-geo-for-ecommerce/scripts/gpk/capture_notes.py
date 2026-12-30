"""合併重複區塊，配對註腳並產生證據位置。"""
from __future__ import annotations

import re
from collections import Counter

from .capture_extract import _FAQ_HEADING, _is_question
from .capture_markers import (
    _DEF_NUMBER,
    _DEF_SYMBOL,
    _DEF_WORD,
    _FROM_SUPER,
    _NOTE_HEADING,
    _NUMERIC,
    _SHAPE,
    _UNITS,
    _dedupe,
    _scan_text_markers,
)
from .common import CONTENT_ZONES

NO_SECTION = "b0000"
# --------------------------------------------------------------------------
# 區塊後處理：去重、FAQ、註腳、章節
# --------------------------------------------------------------------------

def _collapse_repeats(items: list[dict], anchors: dict) -> tuple[list[dict], dict]:
    """去掉緊接著重複的單一區塊或整組區塊（輪播複製、桌機與手機雙份選單）。"""
    kept: list[dict] = []
    position: list[int] = []
    index = 0
    while index < len(items):
        size = 0
        for length in range(min(20, len(kept), len(items) - index), 0, -1):
            if kept[-1]["text"] != items[index + length - 1]["text"]:
                continue
            if all(kept[len(kept) - length + k]["text"] == items[index + k]["text"] for k in range(length)):
                size = length
                break
        if size:
            base = len(kept) - size
            for k in range(size):
                old, dup = kept[base + k], items[index + k]
                old["refs"] = _dedupe(old["refs"] + dup["refs"])
                old["hrefs"] += dup["hrefs"]
                if dup["zone"] == "main":
                    old["zone"] = "main"
                position.append(base + k)
            index += size
        else:
            position.append(len(kept))
            kept.append(items[index])
            index += 1
    moved = {}
    for name, (start, end) in anchors.items():
        if start < len(position):
            moved[name] = (position[start], position[min(end, len(position)) - 1] + 1)
    return kept, moved


def _mark_faq(items: list[dict]) -> None:
    faq_level = None
    answering = False
    for item in items:
        question = item["question"] or _is_question(item["text"])
        if item["kind"] == "heading" and not (question and (item["faq"] or faq_level is not None)):
            if _FAQ_HEADING.search(item["text"]):
                faq_level = item["level"]
            elif faq_level is not None and item["level"] <= faq_level:
                faq_level = None
            answering = False
            continue
        if not (item["faq"] or faq_level is not None):
            answering = False
        elif question and item["kind"] in ("heading", "text", "list"):
            item["kind"], item["level"], answering = "faq_q", None, True
        elif answering and item["kind"] in ("text", "list"):
            item["kind"] = "faq_a"


def _follows_ref(items: list[dict], index: int, value: str) -> bool:
    """同一個標題底下、往前不遠處就引用了這個編號。"""
    for item in reversed(items[max(0, index - 15):index]):
        if value in item["refs"]:
            return True
        if item["kind"] == "heading":
            return False
    return False


def _mark_notes(items: list[dict]) -> None:
    """找出註腳區塊，並記下每則註腳自己的編號。"""
    note_level = None
    last_ref: dict[str, int] = {}
    for index, item in enumerate(items):
        for ref in item["refs"]:
            last_ref[ref] = index
    for index, item in enumerate(items):
        if item["kind"] == "heading":
            if _NOTE_HEADING.match(item["text"]):
                note_level = item["level"]
            elif note_level is not None and item["level"] <= note_level:
                note_level = None
            continue
        if item["kind"] not in ("text", "list"):
            continue
        _mark_definition(items, index, note_level, last_ref)


def _mark_definition(items, index, note_level, last_ref):
    item = items[index]
    text = item["text"]
    noted = (item["note"] or note_level is not None) and not item["link_only"]
    if item["defs"]:
        noted = True
    symbol = _DEF_SYMBOL.match(text)
    number = _DEF_NUMBER.match(text)
    if symbol and len(text) >= 5:
        item["defs"].append(symbol[1] or symbol[2])
        noted = True
    elif _DEF_WORD.match(text):
        item["defs"].append("註")
        noted = True
    elif number:
        value = str(int(next(g for g in number.groups() if g).translate(_FROM_SUPER)))
        tail = index > last_ref.get(value, len(items)) and index >= len(items) * 0.5 \
            or _follows_ref(items, index, value) \
            or bool(number[1] or number[2]) and last_ref.get(value, index) != index
        if noted or tail:
            item["defs"].append(value)
            noted = True
    elif noted and not item["defs"] and item["ordinal"]:
        item["defs"].append(item["ordinal"])
    elif noted and not item["defs"]:
        plain = re.match(r"(\d{1,2})\s+(?=\D)", text)
        starts = _NUMERIC.match(text)
        if plain and not starts:
            item["defs"].append(str(int(plain[1])))
    if noted:
        item["kind"] = "footnote"


def _lead_format(text: str) -> tuple[str, str] | None:
    """條目開頭記號的寫法與編號，例如 ("(n)", "3")。"""
    for name, pattern in (("(n)", r"[（(]\s*(\d{1,2})\s*[)）]"), ("[n]", r"[\[［【]\s*(?:註|注)?\s*(\d{1,2})\s*[\]］】]"),
                          ("註n", r"(?:註|注)[腳釋]?\s*(\d{1,2})(?!\d)"), ("n.", r"(\d{1,2})\s*[.、．)）](?!\d)")):
        match = re.match(pattern, text)
        if match:
            return name, str(int(match[1]))
    match = re.match(r"([※*])(\d{1,2})(?!\d)", text)
    return (match[1] + "n", match[1] + match[2]) if match else None


def _spread_notes(items: list[dict]) -> None:
    """同一個父元素裡只要有一條是註腳，寫法相同的兄弟條目也都是。"""
    families: dict[tuple, list[tuple[int, str]]] = {}
    run, previous = 0, None
    for index, item in enumerate(items):
        lead = _lead_format(item["text"]) if item["kind"] in ("text", "list", "footnote") else None
        head, li, _ = item["path"].rpartition(">li")
        parent = head if li else item["path"].rpartition(">")[0]
        if not parent and lead != previous and (lead is None or previous is None or lead[0] != previous[0]):
            run += 1  # 純文字沒有父元素，只看連續的行
        previous = lead
        if lead:
            families.setdefault((parent, "" if parent else run, lead[0]), []).append((index, lead[1]))
    for members in families.values():
        if any(items[i]["kind"] == "footnote" for i, _ in members):
            for index, name in members:
                items[index]["kind"] = "footnote"
                if name not in items[index]["defs"]:
                    items[index]["defs"].append(name)


def _note_groups(items: list[dict]) -> dict[int, int]:
    """把註腳區塊分成一區一區；中斷或編號重新開始就算新的一區。"""
    groups: dict[int, int] = {}
    group, last, highest = 0, None, 0
    for index, item in enumerate(items):
        if not item["defs"]:
            continue
        numbers = [int(d) for d in item["defs"] if d.isdigit()]
        gap = last is None or index - last > 3 or any(i["kind"] == "heading" for i in items[last:index])
        if gap or (numbers and min(numbers) <= highest):
            group, highest = group + 1, 0
        highest = max([highest, *numbers])
        groups[index], last = group, index
    return groups


def _index_definitions(items, anchors):
    defined: dict[str, list[int]] = {}
    for index, item in enumerate(items):
        for name in _dedupe(item["defs"]):
            defined.setdefault(name, []).append(index)
    linked: dict[tuple[int, str], list[int]] = {}
    for index, item in enumerate(items):
        for name, href in item["hrefs"]:
            start, end = anchors.get(href, (0, 0))
            if start < end <= len(items) and not start <= index < end:
                linked.setdefault((index, name), []).append(start)
    note_lists = {items[i]["list"] for targets in linked.values() for i in targets if items[i]["list"]}
    for index, item in enumerate(items):  # 被連結的編號清單，其餘條目也是註腳
        if item["list"] in note_lists and item["ordinal"] and not item["defs"] and item["kind"] in ("text", "list"):
            item["kind"] = "footnote"
            item["defs"].append(item["ordinal"])
            defined.setdefault(item["ordinal"], []).append(index)
    return defined, linked


def _mark_endnotes(items, order, defined, linked):
    linked_names = {name for _, name in linked}
    # 頁尾沒有標示的編號清單：項數足以涵蓋所有未對上的數字記號時才採用。
    pending = [int(m) for m in order if m.isdigit() and m not in linked_names and m not in defined]
    if pending:
        last = max(i for i, item in enumerate(items) if item["refs"])
        lists: dict[int, dict[str, int]] = {}
        for index, item in enumerate(items):
            if item["list"] and item["ordinal"] and index > last:
                lists.setdefault(item["list"], {})[item["ordinal"]] = index
        for entries in reversed(list(lists.values())):
            if all(str(n) in entries for n in pending):
                for name, index in entries.items():
                    defined.setdefault(name, []).append(index)
                    items[index]["defs"].append(name)
                    items[index]["kind"] = "footnote"
                break


def _note_selector(items, defined, linked):
    groups = _note_groups(items)

    def choose(holder: int, name: str) -> list[int]:
        if (holder, name) in linked:
            return linked[(holder, name)]
        found = [i for i in defined.get(name, []) if i != holder]
        near = [i for i in found if items[i]["section"] == items[holder]["section"]]
        if len(found) < 2 or not name.isdigit():
            return near or found  # 符號會在各處重複使用，遠近不足以判斷，全部保留
        after = [i for i in near or found if i > holder]
        if not after:
            return near or found
        return [i for i in after if groups.get(i) == groups.get(after[0])]

    return choose


def _attach_references(items, order, choose):
    unresolved, ambiguous, split = [], [], []
    chosen: dict[tuple[str, int], list[str]] = {}
    for index, item in enumerate(items):
        for name in item["local"]:
            chosen.setdefault((name, index), []).append(item["section"])
    inline_sections = {(name, s) for (name, _), sections in chosen.items() for s in sections}
    for name in order:
        picks = set()
        for holder, item in enumerate(items):
            if name not in item["refs"] or (name, item["section"]) in inline_sections:
                continue
            targets = _dedupe(choose(holder, name))
            if item["zone"] in CONTENT_ZONES:
                # Explicitly cited footer notes can qualify a claim. Never promote reviews or other products.
                targets = [i for i in targets if items[i]["zone"] in (*CONTENT_ZONES, "footer")]
            if not targets:
                unresolved.append(name)
            if len(targets) > 1:
                ambiguous.append(name)
            picks.add(tuple(targets))
            for target in targets:
                chosen.setdefault((name, target), []).append(item["section"])
                if items[target]["kind"] in ("text", "list"):
                    items[target]["kind"] = "footnote"
                if item["zone"] in CONTENT_ZONES:
                    items[target]["zone"] = item["zone"]
        if len(picks) > 1:
            split.append(name)
    return chosen, unresolved, ambiguous, split


def _resolve_notes(items: list[dict], anchors: dict) -> tuple[list[dict], dict]:
    """把記號對到註腳區塊。

    先看連結目標，再看同一區段，最後取最近的後續註腳區。分不出來就全部保留。
    scope 是使用這個記號的區段；整頁只有一則時為 None。
    """
    order = _dedupe(ref for item in items for ref in item["refs"])
    defined, linked = _index_definitions(items, anchors)
    _mark_endnotes(items, order, defined, linked)
    choose = _note_selector(items, defined, linked)
    chosen, unresolved, ambiguous, split = _attach_references(items, order, choose)
    # 沒有被引用的註腳也保留，供人工核對。
    for name, indexes in defined.items():
        for index in indexes:
            chosen.setdefault((name, index), [items[index]["section"]])

    totals = Counter(name for name, _ in chosen)
    rank = {name: i for i, name in enumerate(order)}
    footnotes = []
    for (name, index), sections in sorted(chosen.items(), key=lambda e: (rank.get(e[0][0], 999), e[0][1])):
        shared = totals[name] == 1 and name not in items[index]["local"]
        scopes = [None] if shared else _dedupe(sections)
        footnotes.extend({"marker": name, "block_id": items[index]["id"], "scope": scope} for scope in scopes)
    ambiguous = _dedupe(ambiguous)
    return footnotes, {"unresolved": _dedupe(unresolved), "ambiguous": ambiguous,
                       "split": [n for n in split if n not in ambiguous]}


def _assign_sections(items: list[dict]) -> None:
    trail: list[tuple[int, str]] = []
    for item in items:
        if item["kind"] == "heading":
            while trail and trail[-1][0] >= item["level"]:
                trail.pop()
        item["section"] = trail[-1][1] if trail else NO_SECTION
        if item["kind"] == "heading":
            trail.append((item["level"], item["id"]))


_GLUED = re.compile(
    rf"[\u4e00-\u9fff]{{2}}\d(?!\s*(?:{_UNITS}|代|號|入|合|大|層|孔|槽|核|軸|極|段|星|樓|年份)|[\d.,:：/×xX*+~～–\-]*\d"
    r"|[A-Za-z%％°℃\"″+＋/|])")
_GLUED_SKIP = re.compile(r"(?:第|約|達|共|近|僅|至|到|為|是|前|後|每|版本|型號|等級|編號|藍牙|藍芽|系列)\d$")


def _glued_markers(blocks: list[dict]) -> list[str]:
    """找「快速充電3」這種緊接在詞後、又不像數量的單一數字。只提示，不改內容。"""
    out = []
    for block in blocks:
        if block["zone"] in ("nav", "footer"):
            continue
        for match in _GLUED.finditer(block["text"]):
            if not _GLUED_SKIP.search(match[0]):
                start = max(0, match.start() - 4)
                out.append(f"{block['id']}「{block['text'][start:match.end()]}」")
    return out


def _explain_unresolved(notes: dict, hidden: list[str]) -> None:
    """說明在隱藏區看得到就指出來；整份 HTML 都沒有時不猜。"""
    for name in notes["unresolved"]:
        mark = re.escape(name)
        forms = rf"[\[［【(（]\s*(?:註|注)?\s*{mark}\s*[\]］】)）]|(?:註|注)[腳釋]?\s*{mark}(?!\d)" \
            rf"|(?:^|[\s。；])(?:{mark})\s*[.、．)）:：](?!\d)" if name.isdigit() else rf"(?:^|[\s。；])(?:{mark})(?=[^\s*])"
        found = any(re.search(forms, text) for text in hidden)
        if found:
            notes["reasons"][name] = "hidden"


def _finalize(items: list[dict], anchors: dict) -> tuple[list[dict], list[dict], dict]:
    star_numbers = {m[1] for item in items
                    if (m := re.match(r"^\*(\d{1,2})(?!\d)", item["text"]))}
    paren_numbers = {m[1] for item in items if item["kind"] in ("text", "list")
                     and (m := re.match(r"^[（(]\s*(\d{1,2})\s*[)）]\s*\S{2}", item["text"]))}
    for item in items:
        item["text"], refs, item["local"] = _scan_text_markers(item["text"], star_numbers, paren_numbers)
        item["refs"] = _dedupe(item["refs"] + refs)
        item["local"] = _dedupe(item["local"] + item["line_notes"])
    # ☆、△ 這類圖形平常不是記號；頁面有以它開頭的註腳時才算，連續出現的（星等）不算。
    shapes = {d for item in items for d in item["defs"] if re.fullmatch(_SHAPE, d)}
    for item in items:
        found = re.findall(rf"(?<!{_SHAPE})(?<!^){_SHAPE}(?!{_SHAPE})", item["text"])
        item["refs"] = _dedupe(item["refs"] + [m for m in found if m in shapes])
    items, anchors = _collapse_repeats(items, anchors)
    for number, item in enumerate(items, 1):
        item["id"] = f"b{number:04d}"
    _mark_faq(items)
    _mark_notes(items)
    _spread_notes(items)
    _assign_sections(items)
    footnotes, notes = _resolve_notes(items, anchors)
    blocks = []
    for item in items:
        block = {"id": item["id"], "kind": item["kind"]}
        if item["kind"] == "heading":
            block["level"] = item["level"]
        block.update(text=item["text"], path=item["path"], section=item["section"], refs=item["refs"],
                     zone=item["zone"])
        blocks.append(block)
    known = {f["marker"] for f in footnotes}
    notes["reasons"] = {name: "elsewhere" if name in known else "absent" for name in notes["unresolved"]}
    cited = {ref for item in items for ref in item["refs"]}
    notes["mixed"] = [item["id"] for item in items if item["kind"] in ("text", "list")
                      and (item["mixed"] or cited & set(item["mixed_lines"]))]
    notes["count"] = sum(len(item["refs"]) for item in items)
    return blocks, footnotes, notes
