"""由頁面結構擷取可核對的商品文字區塊。"""
from __future__ import annotations

import re
import urllib.parse
from collections import Counter

from .capture_markers import (
    _BREAK,
    _EXPONENT_UNIT,
    _GAP,
    _MARK,
    _NOTE_START,
    _NOTE_TOKEN,
    _SYMBOLS,
    _TO_SUPER,
    _dedupe,
    _mixed_hint,
    _note_cuts,
    _parse_markers,
)
from .capture_tree import (
    _BLOCK,
    _CELL_TAGS,
    _HEADINGS,
    _PRICE,
    _SKIP,
    _contains,
    _is_hidden,
    _is_leaf,
    _is_note_container,
    _names,
    _Node,
    _plain,
)

# --------------------------------------------------------------------------
# HTML → 區塊
# --------------------------------------------------------------------------

_FAQ_TOKEN = re.compile(r"(?:^|[\s_-])(?:faqs?|q-?and-?a|qna|q-?a|questions?)(?:$|[\s_-])", re.I)
_FAQ_HEADING = re.compile(r"常見問(?:題|答)|\bFAQs?\b|Q\s*&\s*A|Frequently Asked", re.I)


def _is_question(text: str) -> bool:
    return len(text) <= 160 and bool(re.search(r"[?？]\s*$", text))




def _squeeze(text: str) -> str:
    def merge(match):
        count = match[0].count(_BREAK)
        return _GAP if count > 1 else _BREAK if count else " "
    return re.sub(r"\s+", merge, text).strip()


class _Run:
    """一段行內內容。記號先用私用區字元佔位，整併空白後再取出。"""

    def __init__(self):
        self.parts: list[str] = []
        self.markers: list[tuple[list[str], str]] = []
        self.link_chars = 0
        self.mixed, self.mixed_lines = False, []

    def line_break(self):
        self.parts.append(_BREAK)

    def text(self, value: str):
        value = _MARK.sub("", value).replace(_BREAK, " ").replace("＊", "*")  # 圖示字型的字元不留
        self.parts.append(re.sub("[\u200b-\u200d\u2060\ufeff\u00ad]", "", value))

    def tail(self) -> str:
        return "".join(self.parts[-6:]).rstrip()

    def marker(self, names: list[str], href: str):
        self.parts.append(chr(0xE000 + min(len(self.markers), 0x18FE)))
        self.markers.append((names, href))

    def finish(self, allow_definition: bool, noted: bool = False):
        """回傳一或多段 (文字, refs, defs, hrefs)。開頭的記號視為註腳本身的編號。"""
        text = _squeeze("".join(self.parts))
        cuts = _note_cuts(text, self.markers, noted) if allow_definition else []
        edges = [0, *cuts, len(text)]
        if allow_definition and not noted:
            self.mixed, self.mixed_lines = _mixed_hint(text[:edges[1]], self.markers)
        return [self._segment(text[a:b].strip(), allow_definition) for a, b in zip(edges[:-1], edges[1:], strict=True)]

    def line_notes(self) -> list[str]:
        """不切開的內容（表格儲存格）裡，另起一行寫的符號說明。"""
        return re.findall(rf"[{_BREAK}{_GAP}](\*{{1,3}}|※|[{_SYMBOLS}])(?=[^\s*]{{2}})", _squeeze("".join(self.parts)))

    def _segment(self, text: str, allow_definition: bool):
        refs, defs, hrefs = [], [], []
        lead = re.match("[\ue000-\uf8ff\\s]+", text)
        lead_end = lead.end() if lead and allow_definition and len(text) > lead.end() + 1 else 0
        for match in _MARK.finditer(text):
            names, href = self.markers[ord(match[0]) - 0xE000]
            if match.start() < lead_end:
                defs += names
            else:
                refs += names
                hrefs += [(name, href) for name in names if href]
        text = re.sub("(?<=\\d)[\ue000-\uf8ff]+(?=\\d)", " ", text)
        text = re.sub("\\s*[\ue000-\uf8ff]+(?=\\s|[，。、；：,.;:!?！？)）]|$)", "", text)
        text = re.sub(r"\s+", " ", _MARK.sub("", text)).strip()
        return text, _dedupe(refs), _dedupe(defs), hrefs


_PLACEHOLDER = re.compile(r"\{\{.*?\}\}|\$\{.*?\}|<%.*?%>")


def _is_placeholder(text: str) -> bool:
    """整段只剩尚未代入的樣板變數。"""
    return bool(_PLACEHOLDER.search(text)) and not re.search(r"\w", _PLACEHOLDER.sub("", text))


def _item(kind: str, text: str, path: str, **extra) -> dict:
    return {"kind": kind, "level": None, "text": text, "path": path, "refs": [], "defs": [], "hrefs": [],
            "note": False, "faq": False, "question": False, "ordinal": None, "list": None,
            "link_only": False, "zone": "unknown", "line_notes": [], "mixed": False,
            "mixed_lines": [], **extra}


class _Extractor:
    def __init__(self, root: _Node):
        self.root = root
        self.total = max(root.chars, 1)
        self.items: list[dict] = []
        self.anchors: dict[str, tuple[int, int]] = {}
        self.hidden_text: list[str] = []
        self.placeholders = 0
        self.lists = 0

    # 行內 ---------------------------------------------------------------
    def inline(self, node: _Node, run: _Run, in_link: bool = False):
        previous = None
        for child in node.children:
            if isinstance(child, str):
                run.text(child)
                if in_link:
                    run.link_chars += len(child.strip())
                previous = child if child else previous
                continue
            if child.tag in ("br", "wbr"):
                if child.tag == "br":
                    run.line_break()
            elif not self.skipped(child):
                self.join(previous, child, run)
                if child.tag in _BLOCK:
                    run.text(" ")
                self.inline_element(child, run, in_link)
                if child.tag in _BLOCK:
                    run.text(" ")
            previous = child

    @staticmethod
    def join(previous, child: _Node, run: _Run):
        """兩個相鄰元素之間沒有空白時，避免把各自的數字或按鈕文字黏起來。"""
        if not isinstance(previous, _Node) or not run.parts or child.tag == "sup":
            return
        buttons = child.tag == previous.tag and child.tag in ("a", "button")
        digits = re.search(r"\d$", "".join(run.parts[-3:])) and re.match(r"\d", _plain(child))
        if buttons or digits or child.tag in _BLOCK or previous.tag in _BLOCK:
            run.text(" ")

    def inline_element(self, node: _Node, run: _Run, in_link: bool):
        self.note_id(node, len(self.items), len(self.items) + 1)
        link = node if node.tag == "a" else next((c for c in node.elements() if c.tag == "a"), None)
        href = link.attrs.get("href", "") if link else ""
        fragment = urllib.parse.unquote(href[1:]) if href.startswith("#") else ""
        noted = bool(_NOTE_TOKEN.search(_names(node))) or "noteref" in _names(node).lower()
        fragment_note = bool(re.search(r"foot|note|^fn|ref|disclaim|legal|註", fragment, re.I))
        if node.tag == "sup" or noted or (node.tag == "a" and fragment_note):
            content = _plain(node).strip()
            if len(content) <= 24:
                markers = _parse_markers(content, bool(fragment))
                bare = node.tag == "sup" and not fragment and not noted
                tail = run.tail()
                if bare and re.fullmatch(r"[-−]?\d+", content):
                    digits = content.replace("−", "-")
                    if (content in ("2", "3") or digits[0] == "-") and _EXPONENT_UNIT.search(tail) \
                            or re.search(r"[×x]\s*10$", tail):
                        run.text(digits.translate(_TO_SUPER))
                        return
                    if len(content) == 2 and re.search(r"[$€£]\s*[\d,]+$", tail):
                        run.text("." + content)  # 價格的小數部分
                        return
                if markers:
                    run.marker(markers, fragment)
                    return
        aside = (node.tag == "small" or noted) and self.starts_with_marker(node)
        if aside:  # 小字說明視同另起一行
            run.line_break()
        self.inline(node, run, in_link or node.tag == "a")
        if aside:
            run.line_break()

    @staticmethod
    def starts_with_marker(node: _Node) -> bool:
        lead = next((c for c in node.children if not isinstance(c, str) or c.strip()), None)
        if isinstance(lead, _Node) and lead.tag == "sup":
            return bool(_parse_markers(_plain(lead), False))
        return bool(_NOTE_START.match(_plain(node).strip().replace("＊", "*")))

    # 區塊 ---------------------------------------------------------------
    def skipped(self, node: _Node) -> bool:
        if node.tag in _SKIP:
            return True
        if _is_hidden(node):
            text = _plain(node).strip()
            if text:
                self.hidden_text.append(text)
            return True
        return False

    def note_id(self, node: _Node, start: int, end: int):
        for key in ("id", "name"):
            value = node.attrs.get(key)
            if value and end > start and (key == "id" or node.tag == "a"):
                self.anchors.setdefault(value, (start, end))

    def emit(self, run: _Run, node: _Node, ctx: dict, kind: str, level: int | None = None):
        segments = run.finish(kind not in ("heading", "table"), ctx.get("note", False))
        for order, (text, refs, defs, hrefs) in enumerate(segments):
            if not re.search(r"\w", text):
                if refs and self.items:  # 記號單獨成一個元素，歸給前一個區塊
                    self.items[-1]["refs"] = _dedupe(self.items[-1]["refs"] + refs)
                    self.items[-1]["hrefs"] += hrefs
                continue
            if _is_placeholder(text):
                self.placeholders += 1
                continue
            self.items.append(_item(
                kind, text, node.path, level=level, refs=refs, defs=defs, hrefs=hrefs,
                link_only=run.link_chars >= len(text.replace(" ", "")) * 0.9,
                mixed=not order and run.mixed, mixed_lines=[] if order else run.mixed_lines,
                **{k: ctx[k] for k in ("note", "faq", "question", "ordinal", "list", "zone") if k in ctx}))

    def flatten(self, node: _Node) -> _Run:
        run = _Run()
        self.inline(node, run)
        return run

    def walk(self, node: _Node, ctx: dict):
        start = len(self.items)
        ctx = dict(ctx)
        ctx["zone"] = node.zone
        if not ctx.get("note") and _is_note_container(node, self.total):
            ctx["note"] = True
        named_faq = _FAQ_TOKEN.search(_names(node)) or "FAQPage" in node.attrs.get("itemtype", "")
        if named_faq and node.tag not in ("html", "body", "main"):
            ctx["faq"] = True
        handler = {"table": self.table, "ol": self.listing, "ul": self.listing,
                   "dl": self.definitions, "details": self.details}.get(node.tag)
        if node.tag in _HEADINGS or node.attrs.get("role") == "heading":
            level = int(node.tag[1]) if node.tag in _HEADINGS else \
                int(re.sub(r"\D", "", node.attrs.get("aria-level", ""))[:1] or 2)
            self.emit(self.flatten(node), node, ctx, "heading", level)
        elif handler:
            handler(node, ctx)
        elif self.is_pair(node, ctx):
            self.pair(node, self.visible(node), ctx)
        elif period := self.row_period(node, ctx):
            cells = self.visible(node)
            for index in range(0, len(cells), period):
                self.pair(cells[index], cells[index:index + period], ctx)
        else:
            self.children(node, ctx)
        self.note_id(node, start, len(self.items))

    def children(self, node: _Node, ctx: dict):
        run, previous = _Run(), None
        kind = "list" if ctx.get("in_list") else "text"
        for child in node.children:
            if isinstance(child, str):
                run.text(child)
                previous = child
                continue
            if child.tag in ("br", "hr"):
                run.line_break()
            elif self.skipped(child):
                pass
            elif child.tag in _BLOCK or child.has_block:
                self.emit(run, node, ctx, kind)
                run = _Run()
                self.walk(child, ctx)
            else:
                self.join(previous, child, run)
                self.inline_element(child, run, child.tag == "a")
            previous = child
        self.emit(run, node, ctx, kind)

    def listing(self, node: _Node, ctx: dict):
        self.lists += 1
        list_id = self.lists
        try:
            number = int(node.attrs.get("start", "1"))
        except ValueError:
            number = 1
        for child in node.children:
            if isinstance(child, str) or self.skipped(child):
                continue
            inner = dict(ctx, in_list=True, ordinal=None, list=None)
            if child.tag == "li":
                if node.tag == "ol":
                    if child.attrs.get("value", "").isdigit():
                        number = int(child.attrs["value"])
                    inner.update(ordinal=str(number), list=list_id)
                    number += 1
                before = len(self.items)
                self.walk(child, inner)
                for item in self.items[before + 1:]:
                    if item["list"] == list_id:
                        item["ordinal"] = None  # 同一項的第二段起不再代表編號
            else:
                self.walk(child, inner)

    @staticmethod
    def take_carried(carried, pending, texts, column):
        while column in carried:
            left, value = carried.pop(column)
            texts.append(value)
            if left > 1:
                pending[column] = (left - 1, value)
            column += 1
        return column

    def table(self, node: _Node, ctx: dict):
        rows: list[_Node] = []

        def collect(parent):
            for child in parent.elements():
                if self.skipped(child):
                    continue
                if child.tag == "tr":
                    rows.append(child)
                elif child.tag in ("thead", "tbody", "tfoot"):
                    collect(child)
                else:
                    self.walk(child, ctx)
        collect(node)
        carried: dict[int, tuple[int, str]] = {}
        for row in rows:
            cells = [c for c in row.elements() if c.tag in ("td", "th") and not self.skipped(c)]
            if any(_contains(cell, "table") for cell in cells):
                for cell in cells:  # 排版用表格
                    self.walk(cell, ctx)
                continue
            merged, texts, column = _Run(), [], 0
            refs, hrefs, line_notes = [], [], []

            pending: dict[int, tuple[int, str]] = {}
            for cell in cells:
                column = self.take_carried(carried, pending, texts, column)
                content = self.flatten(cell)
                text, cell_refs, _, cell_hrefs = content.finish(False)[0]
                line_notes += content.line_notes()
                refs += cell_refs
                hrefs += cell_hrefs
                texts.append(text)
                span = cell.attrs.get("rowspan", "")
                if span.isdigit() and int(span[:4]) > 1 and text:
                    pending[column] = (int(span[:4]) - 1, text)
                width = cell.attrs.get("colspan", "")
                column += max(1, min(int(width[:3]), 50)) if width.isdigit() else 1
            self.take_carried(carried, pending, texts, column)
            carried.update(pending)
            merged.text(" | ".join(texts))
            count = len(self.items)
            self.emit(merged, row, ctx, "table")
            if len(self.items) > count:
                self.items[-1]["refs"] = _dedupe(refs)
                self.items[-1].update(hrefs=hrefs, line_notes=line_notes)
                self.note_id(row, count, count + 1)
                for cell in cells:
                    self.note_id(cell, count, count + 1)

    def definitions(self, node: _Node, ctx: dict):
        entries: list[_Node] = []
        for child in node.elements():
            if self.skipped(child):
                continue
            if child.tag == "div":
                entries += [c for c in child.elements() if not self.skipped(c)]
            else:
                entries.append(child)
        questions = [e for e in entries if e.tag == "dt" and _is_question(_plain(e).strip())]
        faq = ctx.get("faq") or bool(questions)
        index = 0
        while index < len(entries):
            entry = entries[index]
            following = entries[index + 1] if index + 1 < len(entries) else None
            if faq:
                self.walk(entry, dict(ctx, faq=True, question=entry.tag == "dt"))
            elif entry.tag == "dt" and following is not None and following.tag == "dd":
                stop = index + 1
                while stop < len(entries) and entries[stop].tag == "dd":
                    stop += 1
                group = entries[index:stop]
                if all(_is_leaf(e) for e in group) and sum(e.chars for e in group) <= 240:
                    self.pair(entry.parent, group, ctx, following)
                else:
                    for member in group:
                        self.walk(member, ctx)
                index = stop - 1
            else:
                self.walk(entry, ctx)
            index += 1

    def details(self, node: _Node, ctx: dict):
        summary = next((c for c in node.elements() if c.tag == "summary"), None)
        faq = ctx.get("faq") or bool(summary and _is_question(_plain(summary).strip()))
        inner = dict(ctx, faq=faq)
        if summary is None or self.skipped(summary):
            self.children(node, inner)
            return
        if faq:
            self.emit(self.flatten(summary), summary, dict(inner, question=True), "text")
        else:
            self.walk(summary, inner)
        rest = _Node("details", node.attrs, node.parent)
        rest.path, rest.has_block = node.path, node.has_block
        rest.children = [c for c in node.children if c is not summary]
        self.children(rest, inner)

    # 用 div 排成的「名稱／數值」列 ----------------------------------------
    def visible(self, node: _Node) -> list[_Node]:
        return [c for c in node.elements() if c.chars and not self.skipped(c)]

    @staticmethod
    def is_row(cells: list[_Node]) -> bool:
        """第一格像欄名，其餘是簡短的值或單位。"""
        if any(not _is_leaf(c) or _contains(c, "a", "button") or c.tag in ("a", "button") for c in cells):
            return False
        label = _plain(cells[0]).strip()
        if len(label) > 40 or _is_question(label) or not re.search(r"[^\W\d_]{2}", label) \
                or _PRICE.search(label) or re.fullmatch(r"(?:NT|US|HK)\$?", label):
            return False
        if len(cells) == 2:
            if cells[1].tag in _BLOCK:
                return cells[1].chars <= 160
            return cells[1].chars <= 40 or bool(re.match(r"\s*\d", _plain(cells[1])))
        return sum(c.chars for c in cells) <= 80 and bool(re.search(r"\d", _plain(cells[1])))

    def is_pair(self, node: _Node, ctx: dict) -> bool:
        if node.tag not in ("div", "li") or ctx.get("faq") or ctx.get("note") or node.parent is None:
            return False
        if any(isinstance(c, str) and c.strip() for c in node.children):
            return False
        cells = [c for c in node.elements() if c.tag not in _SKIP and not _is_hidden(c) and c.chars]
        if len(cells) not in (2, 3) or any(c.tag not in _CELL_TAGS for c in cells) or not self.is_row(cells):
            return False
        parent = node.parent
        if parent.sibling_kinds is None:
            parent.sibling_kinds = Counter((c.tag, c.attrs.get("class", "")) for c in parent.elements())
        return parent.sibling_kinds[(node.tag, node.attrs.get("class", ""))] >= 2

    def row_period(self, node: _Node, ctx: dict) -> int:
        """欄名、數值（、單位）平鋪在同一層且 class 規律輪替時，回傳一列的格數。"""
        if node.tag not in ("div", "section") or ctx.get("faq") or ctx.get("note"):
            return 0
        if any(isinstance(c, str) and c.strip() for c in node.children):
            return 0
        cells = [c for c in node.elements() if c.tag not in _SKIP and not _is_hidden(c) and c.chars]
        kinds = [(c.tag, c.attrs.get("class", "")) for c in cells]
        for period in (2, 3):
            if len(cells) >= period * 2 and len(cells) % period == 0 and len(set(kinds[:period])) == period \
                    and all(k == kinds[i % period] for i, k in enumerate(kinds)) \
                    and all(c.tag in _CELL_TAGS for c in cells[:period]) \
                    and all(self.is_row(cells[i:i + period]) for i in range(0, len(cells), period)):
                return period
        return 0

    def pair(self, node: _Node, cells: list[_Node], ctx: dict, at: _Node | None = None):
        run = _Run()
        for index, cell in enumerate(c for c in cells if c.chars):
            run.text(("", " | ", " ")[min(index, 2)])
            self.inline(cell, run)
        self.emit(run, at or node, ctx, "text")
