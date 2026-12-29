"""解析 HTML、頁面區域與結構化商品資料。"""
from __future__ import annotations

import json
import re
import urllib.parse
from collections import Counter
from html.parser import HTMLParser

from .capture_markers import _NOTE_TOKEN, numeric_expressions
from .common import CONTENT_ZONES

MAX_DEPTH = 200
MIN_MAIN_CHARS = 150
MAIN_SHARE = 0.2  # main 占 main＋unknown 的比例低於此值，視為辨識不確定
ZONES = (*CONTENT_ZONES, "nav", "footer", "review", "related")


def _bare_host(url: str) -> str:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


# --------------------------------------------------------------------------
# HTML 樹
# --------------------------------------------------------------------------

_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_BLOCK = _HEADINGS | {"address", "article", "aside", "blockquote", "body", "caption", "center", "dd", "details", "dialog", "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form", "header", "hgroup", "hr", "html", "legend", "li", "main", "menu", "nav", "ol", "p", "pre", "search", "section", "summary", "table", "tbody", "td", "tfoot", "th", "thead", "tr", "ul"}
_SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "object", "canvas", "head", "select", "textarea", "datalist", "audio", "video", "math"}
# 開啟左邊的標籤時，先關閉尚未結束的右邊標籤；遇到邊界就停。
_IMPLIED = {
    "li": ({"li"}, {"ul", "ol", "menu"}),
    "dt": ({"dt", "dd"}, {"dl"}), "dd": ({"dt", "dd"}, {"dl"}),
    "tr": ({"tr", "td", "th"}, {"table"}),
    "td": ({"td", "th"}, {"tr", "table"}), "th": ({"td", "th"}, {"tr", "table"}),
    "tbody": ({"thead", "tbody", "tfoot", "tr"}, {"table"}),
    "tfoot": ({"thead", "tbody", "tfoot", "tr"}, {"table"}),
    "option": ({"option"}, {"select"}),
}


class _Node:
    __slots__ = ("tag", "attrs", "children", "parent", "has_block", "chars", "links", "sibling_kinds", "path",
                 "zone")

    def __init__(self, tag, attrs=None, parent=None):
        self.tag, self.attrs, self.parent = tag, attrs or {}, parent
        self.children: list = []
        self.has_block = False
        self.chars = self.links = 0  # 可見字數，以及其中屬於連結或按鈕的字數
        self.zone = "unknown"
        self.sibling_kinds = None
        self.path = tag

    def elements(self):
        return [c for c in self.children if isinstance(c, _Node)]


class _TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root")
        self.stack = [self.root]
        self.scripts: list[str] = []
        self._ld = False

    def _pop_implied(self, tag):
        targets, bounds = _IMPLIED.get(tag, (None, None))
        if targets is None:
            if tag not in _BLOCK:
                return
            targets, bounds = {"p"}, {"td", "th", "li", "div", "section", "table", "button"}
        for index in range(len(self.stack) - 1, 0, -1):
            name = self.stack[index].tag
            if name in bounds:
                return
            if name in targets:
                del self.stack[index:]
                if tag not in ("tr", "tbody", "tfoot"):
                    return

    def handle_starttag(self, tag, attrs):
        attrs = {k: (v or "") for k, v in reversed(attrs)}
        if tag == "html" or tag == "body":
            for node in self.stack:
                if node.tag == tag:
                    return
        self._pop_implied(tag)
        node = _Node(tag, attrs, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag == "script":
            self._ld = "ld+json" in attrs.get("type", "").lower()
            if self._ld:
                self.scripts.append("")
        if tag not in _VOID and len(self.stack) < MAX_DEPTH:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        # HTML 會忽略一般元素的自閉合斜線；只有 SVG 類內容才成立，那些本來就會略過。
        self.handle_starttag(tag, attrs)
        if tag not in _VOID and tag not in _BLOCK and self.stack[-1].tag == tag:
            inside_svg = any(n.tag in ("svg", "math") for n in self.stack[:-1])
            if inside_svg:
                self.stack.pop()

    def handle_endtag(self, tag):
        if tag == "script":
            self._ld = False
        for index in range(len(self.stack) - 1, 0, -1):
            name = self.stack[index].tag
            if name == tag:
                del self.stack[index:]
                return
            if tag not in _BLOCK and name in _BLOCK:
                return

    def handle_data(self, data):
        if self._ld:
            self.scripts[-1] += data
            return
        self.stack[-1].children.append(data)


def _is_hidden(node: _Node) -> bool:
    attrs = node.attrs
    if "hidden" in attrs and attrs["hidden"].lower() != "until-found":
        return True
    if attrs.get("aria-hidden", "").strip().lower() == "true":
        return True
    return bool(re.search(r"display\s*:\s*none", attrs.get("style", ""), re.I))


def _annotate(node: _Node) -> None:
    """自下而上標記是否含區塊元素與可見字數，並算出簡化路徑。"""
    totals = Counter(child.tag for child in node.elements())
    seen: Counter = Counter()
    for child in node.children:
        if isinstance(child, str):
            node.chars += len(re.sub(r"\s+", "", child))
            continue
        seen[child.tag] += 1
        label = child.tag if totals[child.tag] == 1 else f"{child.tag}[{seen[child.tag]}]"
        child.path = label if node.tag == "#root" else f"{node.path}>{label}"
        _annotate(child)
        if child.tag in _SKIP or _is_hidden(child):
            continue
        node.chars += child.chars
        node.links += child.chars if child.tag in ("a", "button") else child.links
        if child.tag in _BLOCK or child.has_block:
            node.has_block = True


# --------------------------------------------------------------------------
# 註腳記號
# --------------------------------------------------------------------------

def _names(node: _Node) -> str:
    raw = " ".join(node.attrs.get(k, "") for k in ("class", "id", "role", "aria-label"))
    return re.sub(r"(?<=[a-z])(?=[A-Z])", "-", raw)


def _is_note_container(node: _Node, total: int) -> bool:
    if node.tag in ("html", "body", "main") or node.chars > max(total * 0.6, 400):
        return False
    names = _names(node)
    if "註腳" in names or "免責" in names:
        return True
    return any(_NOTE_TOKEN.fullmatch(token) for word in names.split()
               for token in [word, re.sub(r"[-_]?\d+$", "", word), *re.split(r"[-_]+", word)])


_ZONE_TOKENS = {
    "review": re.compile(r"reviews?|comments?|ratings?|testimonials?|bazaarvoice|bv|評論|評價", re.I),
    "related": re.compile(r"related|recommend(?:s|ed|ations?)?|recs|upsells?|cross-?sells?|similar|"
                          r"also-?(?:like|bought|viewed)|recently-?viewed|推薦", re.I),
    "nav": re.compile(r"nav|navbar|navigation|menu|megamenu|breadcrumbs?|gnb|masthead", re.I),
}
_ZONE_PHRASES = {
    "related": re.compile(r"also-(?:like|bought|viewed)|recently-viewed|cross-sell|other-products", re.I),
    "nav": re.compile(r"(?:site|global|page|main|top)-header", re.I),
    "footer": re.compile(r"(?:^|\s)(?:(?:site|global|page|main)-)?footer(?=\s|$)", re.I),
}
_CAROUSEL = re.compile(r"carousel|slider|swiper|slick|slideshow", re.I)
_PRODUCT_BOX = re.compile(
    r"(?:^|[\s_-])(?:pdp|product-?(?:details?|info|main|page|content|view|summary|specs?|overview|features?)|"
    r"spec(?:s|ifications?)?|tech-?specs?)(?=$|[\s_-])", re.I)


_TAB = re.compile(r"(?:^|[\s_-])(?:tabs?|tab-?(?:list|panel|pane|content)s?|accordions?|collapse)(?=$|[\s_-])", re.I)
_MODAL = re.compile(r"(?:^|[\s_-])(?:modal|popup|lightbox)(?=$|[\s_-])", re.I)


def _spaced(node: _Node) -> str:
    """各元素的文字以空白隔開，避免相鄰連結的字黏成假的數字表達。"""
    return " ".join(c if isinstance(c, str) else _spaced(c) for c in node.children
                    if isinstance(c, str) or c.tag not in _SKIP and not _is_hidden(c))


def _has_data_table(node: _Node) -> bool:
    """含有真的在列資料的表格；用 dl 排的連結選單不算。"""
    return any(c.tag in ("table", "dl") and not _mostly_links(c, 0.5) and bool(re.search(r"\d", _plain(c)))
               or _has_data_table(c) for c in node.elements() if c.tag not in _SKIP)


def _link_lists_number(node: _Node) -> bool:
    return any(c.tag == "a" and bool(numeric_expressions(_plain(c))) or _link_lists_number(c)
               for c in node.elements())


def _is_content(node: _Node) -> bool:
    """像商品內容：有表格或名稱數值清單，或非連結文字裡有好幾個帶單位的數字。"""
    if node.links >= node.chars * 0.5:
        return False
    return _has_data_table(node) or len(numeric_expressions(_spaced(node))) >= 3


def _mostly_links(node: _Node, share: float) -> bool:
    return node.chars > 0 and node.links >= node.chars * share


def _in_modal(node: _Node | None) -> bool:
    while node is not None:
        if node.tag == "dialog" or node.attrs.get("role", "").lower() in ("dialog", "alertdialog") \
                or _MODAL.search(_names(node)) and not _contains(node, "h1", "footer"):
            return True
        node = node.parent
    return False


def _zone_of(node: _Node, current: str, total: int) -> str:
    """判斷元素所屬區域。雜訊區一旦進入就延續到底，所以證據不足時維持原值。"""
    if current not in CONTENT_ZONES or node.tag in ("html", "body"):
        return current
    role = node.attrs.get("role", "").lower()
    if node.tag in ("main", "article") or role == "main":
        zone = current if _in_modal(node) else "main"
        return _named_zone(node, zone, _names(node), _is_content(node)) if node.tag == "article" else zone
    if _contains(node, "h1"):
        return current
    content = _is_content(node)
    zone = _role_zone(node, role, content, current)
    if zone:
        return zone
    names = _names(node)
    if not names.strip() or node.chars > max(total * 0.6, 200):
        return current
    return _named_zone(node, current, names, content)


def _role_zone(node, role, content, current):
    if (node.tag == "nav" or role == "navigation") and not (content and _has_data_table(node)):
        return "nav"
    if role in ("menu", "menubar") and _mostly_links(node, 0.5):
        return "nav"
    if (node.tag == "header" or role == "banner") and current != "main" and _mostly_links(node, 0.5):
        return "nav"
    if (node.tag == "footer" or role == "contentinfo") and not (content and _has_data_table(node)):
        return "footer"
    if node.tag in ("ul", "ol") and current != "main" and _mostly_links(node, 0.9) \
            and _count(node, "a") >= 5 and not _contains(node, "img") and not _link_lists_number(node):
        return "nav"
    return None


def _named_zone(node, current, names, content):
    dashed = names.replace("_", "-")
    tokens = [t for t in re.split(r"[\s_:-]+", names) if t]

    def named(zone):
        return any(_ZONE_TOKENS[zone].fullmatch(t) for t in tokens)

    def phrased(zone):
        return bool(_ZONE_PHRASES[zone].search(dashed))

    table = _has_data_table(node)
    if named("review") and not table:
        # 只有 rating 一個線索時可能是能源或防護等級，帶單位數字就不算評論
        only_rating = not any(_ZONE_TOKENS["review"].fullmatch(t) and not t.lower().startswith("rating")
                              for t in tokens)
        if not (only_rating and numeric_expressions(_spaced(node))):
            return "review"
    if _is_related(node, table, named("related") or phrased("related")):
        return "related"
    if (named("nav") or phrased("nav")) and not _TAB.search(dashed) and _mostly_links(node, 0.8):
        return "nav"
    if phrased("footer") and current != "main" and not content:
        return "footer"
    if _CAROUSEL.search(names) and not table and len(_card_links(node)) >= 3:
        return "related"
    return current


def _is_related(node, table, named):
    return not table and named and (node.tag in ("aside", "article") or _contains(node, "a")
                                    or _PRICE.search(_spaced(node)))


def _assign_zones(root: _Node) -> None:
    """先依標籤與連結比例分區；主要內容太少時，再找出承載商品內容的容器。"""
    total = max(root.chars, 1)
    loose: dict[int, int] = {}  # 各元素底下尚未歸類的字數
    chrome: dict[int, bool] = {}  # 底下是否含全站選單或頁尾
    main_chars = 0

    def visit(node, current):
        nonlocal main_chars
        node.zone = _zone_of(node, current, total)
        if node.zone == "unknown" and node.tag not in ("html", "body") and not _in_modal(node) \
                and (_PRODUCT_BOX.search(_names(node))
                     or re.search(r"schema\.org/Product$", node.attrs.get("itemtype", ""))):
            node.zone = "main"
        own = sum(len(re.sub(r"\s+", "", c)) for c in node.children if isinstance(c, str))
        main_chars += own if node.zone == "main" else 0
        loose[id(node)] = own if node.zone == "unknown" else 0
        chrome[id(node)] = node.zone == "footer" or node.zone == "nav" and _count(node, "a") >= 10
        for child in node.elements():
            if child.tag in _SKIP or _is_hidden(child):
                continue
            visit(child, node.zone)
            loose[id(node)] += loose[id(child)]
            chrome[id(node)] |= chrome[id(child)]

    visit(root, "unknown")
    unknown = loose[id(root)]
    if not unknown or main_chars >= (main_chars + unknown) * MAIN_SHARE:
        return

    for box in _find_product_boxes(root, loose, chrome, unknown):
        _promote(box)


def _find_product_boxes(root, loose, chrome, unknown):
    def descend(keep):
        """沿著符合條件的子元素往下，回傳第一個不含全站選單與頁尾的容器。"""
        node = root
        while node is not None:
            if node.tag not in ("#root", "html", "body") and not chrome[id(node)]:
                return node
            node = next((c for c in node.elements() if id(c) in loose and keep(c)), None)
        return None

    box = descend(lambda c: c.zone == "unknown" and (c.tag == "h1" or _contains(c, "h1")))
    boxes = [box] if box is not None and loose[id(box)] >= unknown * MAIN_SHARE and not _in_modal(box) else []
    if not boxes:
        boxes = _heading_cluster(root, loose, chrome)
    if sum(loose[id(b)] for b in boxes) < unknown * MAIN_SHARE:  # 沒有可用的主標題，改看文字集中在哪裡
        box = descend(lambda c: loose[id(c)] >= unknown * 0.6)
        boxes = [box] if box is not None and not _in_modal(box) else []
    return boxes


def _heading_cluster(root, loose, chrome):
    """元素並列時，從主標題那段取到頁尾之前。"""
    boxes = []
    node = root
    while node is not None:
        kids = [c for c in node.elements() if id(c) in loose]
        start = next((i for i, c in enumerate(kids) if c.tag == "h1" or _contains(c, "h1")), None)
        if start is None:
            break
        if not chrome[id(kids[start])]:
            for kid in kids[start:]:
                if kid.zone == "footer":
                    break
                if not chrome[id(kid)] and not _mostly_links(kid, 0.5) and not _in_modal(kid):
                    boxes.append(kid)
            break
        node = kids[start]
    return boxes


def _promote(node):
    if node.zone == "unknown":
        node.zone = "main"
    for child in node.elements():
        _promote(child)


def _count(node: _Node, tag: str) -> int:
    return sum((c.tag == tag) + _count(c, tag) for c in node.elements())


def _card_links(node: _Node) -> set[str]:
    """帶圖片且連到別頁的連結，也就是其他商品卡。"""
    out = set()
    for child in node.elements():
        href = child.attrs.get("href", "")
        linked = child.tag == "a" and href and not href.startswith(("#", "javascript:"))
        if linked and _contains(child, "img") and not re.search(r"\.(?:jpe?g|png|webp|gif|avif)(?:$|\?)", href, re.I):
            out.add(href)
        out |= _card_links(child)
    return out


_CELL_TAGS = {"div", "p", "span", "strong", "b", "em", "label", "dt", "dd"}


def _is_leaf(node: _Node) -> bool:
    """沒有區塊子元素，或只是一層層單獨包著一個區塊。"""
    while node.has_block:
        inner = [c for c in node.children if (c.strip() if isinstance(c, str)
                                              else c.chars and c.tag not in _SKIP and not _is_hidden(c))]
        if len(inner) != 1 or isinstance(inner[0], str) or inner[0].tag in _HEADINGS | {"table", "ul", "ol", "dl"}:
            return False
        node = inner[0]
    return True


def _contains(node: _Node, *tags: str) -> bool:
    return any(c.tag in tags or _contains(c, *tags) for c in node.elements())


def _plain(node: _Node) -> str:
    out = []
    for child in node.children:
        if isinstance(child, str):
            out.append(child)
        elif child.tag not in _SKIP and not _is_hidden(child):
            out.append(_plain(child))
    return "".join(out)


# --------------------------------------------------------------------------
# JSON-LD
# --------------------------------------------------------------------------

_LD_TYPES = {"Product", "ProductGroup", "Offer", "AggregateOffer", "FAQPage", "BreadcrumbList"}


def _ld_types(value: dict) -> set[str]:
    raw = value.get("@type", [])
    raw = raw if isinstance(raw, list) else [raw]
    return {re.split(r"[/#:]", t)[-1] for t in raw if isinstance(t, str)}


def _parse_jsonld(scripts: list[str], warnings: list[str]) -> tuple[list[dict], set[str]]:
    kept: list[dict] = []
    seen: set[str] = set()

    def visit(value, depth=0):
        if depth > 6:
            return
        if isinstance(value, list):
            for entry in value:
                visit(entry, depth + 1)
        elif isinstance(value, dict):
            types = _ld_types(value)
            seen.update(types)
            if types & _LD_TYPES:
                kept.append(value)
                return
            for key in ("@graph", "mainEntity", "mainEntityOfPage"):
                if isinstance(value.get(key), (list, dict)):
                    visit(value[key], depth + 1)

    for script in scripts:
        script = re.sub(r"^\s*(?:<!--|//\s*<!\[CDATA\[|<!\[CDATA\[)|(?:-->|//\s*\]\]>|\]\]>)\s*$", "", script)
        if not script.strip():
            continue
        try:
            visit(json.loads(script, strict=False))
        except (ValueError, RecursionError):
            warnings.append("有一段 JSON-LD 不是合法 JSON，已略過")
    return kept, seen


# --------------------------------------------------------------------------
# 判定
# --------------------------------------------------------------------------

_BLOCK_PHRASES = re.compile(
    r"just a moment|attention required|access denied|access to this page has been denied|"
    r"are you (?:a )?(?:human|robot)|verify(?:ing)? (?:that )?you are (?:a )?human|"
    r"checking your browser|pardon our interruption|unusual traffic|security check|captcha|"
    r"驗證(?:您|你)是(?:真人|人類)|(?:您|你)是不是機器人|我不是機器人|異常流量|安全性?驗證|拒絕存取|存取被拒", re.I)
_BLOCK_CODE = re.compile(r"cf-chl|challenge-platform|px-captcha|_Incapsula_Resource|captcha-delivery|"
                         r"awswaf|geetest", re.I)
_PRICE = re.compile(r"(?:NT\$|US\$|HK\$|[$€£¥￥])\s*\d[\d,]*(?:\.\d+)?|\d[\d,]*\s*元")
_ADVICE = "可改用 --render 以瀏覽器載入，或自行另存網頁後用 --html FILE、--text FILE 匯入"


def _card_target(final_url, href):
    try:
        return urllib.parse.urldefrag(urllib.parse.urljoin(final_url, href))[0]
    except ValueError:
        # A malformed product link is local to that card. Continue reading its neighbors.
        return ""


def _page_signals(root: _Node, final_url: str) -> dict:
    host = _bare_host(final_url)
    out = {"h1": 0, "cards": set(), "images": 0, "micro": 0, "og_product": False, "title": "",
           "og_title": "", "lang": ""}

    def visit(node, chrome):
        for child in node.elements():
            tag, attrs = child.tag, child.attrs
            if tag == "html":
                out["lang"] = attrs.get("lang", "")
            elif tag == "title" and not out["title"]:
                out["title"] = re.sub(r"\s+", " ", _plain(child)).strip()
            elif tag == "meta":
                name = (attrs.get("property") or attrs.get("name", "")).lower()
                if name == "og:type":
                    out["og_product"] = "product" in attrs.get("content", "").lower()
                elif name == "og:title":
                    out["og_title"] = attrs.get("content", "").strip()
            if tag in ("script", "style", "svg", "template", "noscript") or _is_hidden(child):
                continue
            inside = chrome or tag in ("nav", "header", "footer")
            if tag == "h1":
                out["h1"] += 1
            elif tag == "img":
                out["images"] += 1
            elif tag == "a" and not inside and _contains(child, "img"):
                target = _card_target(final_url, attrs.get("href", ""))
                if target and _bare_host(target) == host and target != final_url:
                    out["cards"].add(target)
            if re.search(r"schema\.org/Product$", attrs.get("itemtype", "")):
                out["micro"] += 1
            visit(child, inside)

    visit(root, False)
    return out


_LOST_PATH = re.compile(r"(?:^|[/_-])(?:404|errors?|not-?_?found|page-?not-?found)(?:$|[/._-])", re.I)
_LOST_TEXT = re.compile(
    r"^\s*(?:error\s*)?404\s*(?:$|[-–|:：,，。!！]|error|not|page|找|頁)|(?:page|product) (?:was )?not found|"
    r"找不到(?:您|你)?(?:所)?(?:要找的|要求的|要的|此|該|這個)?(?:頁|網頁|商品|產品|網址)|"
    r"(?:頁面|網頁|商品|產品)(?:並)?(?:不存在|找不到|已(?:經)?(?:移除|刪除))|無法找到(?:此|該)?(?:頁|網頁|商品|產品)", re.I)


def _lost_page(snapshot: dict) -> str:
    """HTTP 200 但其實是找不到頁面。"""
    before = urllib.parse.urlsplit(snapshot["url"]).path.rstrip("/")
    after = urllib.parse.urlsplit(snapshot["final_url"]).path
    if after.rstrip("/") != before and _LOST_PATH.search(after):
        return f"網址被轉到錯誤頁 {after}"
    headings = [b["text"] for b in snapshot["blocks"] if b["kind"] == "heading" and b["level"] == 1]
    for text in [snapshot["title"], *headings]:
        if _LOST_TEXT.search(text):
            return f"頁面顯示找不到內容（{text[:40]}）"
    return ""


def _moved_up(snapshot: dict) -> bool:
    """商品網址被轉到較上層的路徑，例如分類頁或首頁。"""
    before, after = ([p for p in urllib.parse.urlsplit(snapshot[k]).path.split("/") if p]
                     for k in ("url", "final_url"))
    if len(after) >= len(before):
        return False
    return not after or after == before[:len(after)] or len(before) - len(after) >= 2


def _looks_like_listing(signals: dict, blocks: list[dict], jsonld: list[dict], ld_seen: set[str],
                        final_url: str) -> bool:
    products = sum(bool(_ld_types(o) & {"Product", "ProductGroup"}) for o in jsonld)
    if products == 1 or signals["micro"] == 1 or signals["og_product"]:
        return False
    cards = len(signals["cards"])
    prices = len({p for b in blocks for p in _PRICE.findall(b["text"])})
    if products >= 4 or signals["micro"] >= 4:
        return True
    if "ItemList" in ld_seen and cards >= 6:
        return True
    if urllib.parse.urlsplit(final_url).path in ("", "/") and (signals["h1"] != 1 or cards >= 6):
        return True
    if signals["h1"] != 1:
        return prices >= 5 or cards >= 12
    return prices >= 12 and cards >= 12
