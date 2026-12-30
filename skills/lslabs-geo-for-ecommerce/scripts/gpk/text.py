"""文字歸一、句子切分與數字表達抽取。

歸一會改變長度，所以一律保留「歸一後字元 -> 原文位置」的對照，對外回傳的
span 都是原文位置。
"""
from __future__ import annotations

import re
import unicodedata
from fractions import Fraction
from functools import lru_cache
from typing import NamedTuple

DASHES = "-‐‑‒–—―−﹣－⁃"
TILDES = "~～〜∼˜"
QUOTES = "\"“”„‟「」『』＂"
APOSTROPHES = "'‘’‛＇"
DROPPED = "\u200b\u200c\u200d\u2060\ufeff\u00ad`"
SUPERSCRIPTS = "⁰¹²³⁴⁵⁶⁷⁸⁹"


def _is_cjk(ch):
    return "\u2e80" <= ch <= "\u9fff" or "\uf900" <= ch <= "\ufaff" or ch in "，"


def _is_latin(ch):
    return ch.isascii() and ch.isalpha()


def _canonical(ch):
    if ch in DASHES:
        return "-"
    if ch in TILDES:
        return "~"
    if ch in QUOTES:
        return '"'
    if ch in APOSTROPHES:
        return "'"
    if "①" <= ch <= "⓿":  # 圈號是記號，不可變成數字
        return ch
    return unicodedata.normalize("NFKC", ch).replace("\u2044", "/")


def _raw_units(text):
    """逐字產生 (歸一字元, 原文位置)，尚未處理空白。"""
    out = []
    i = 0
    while i < len(text):
        ch = text[i]
        if text[i:i + 2] in ("**", "__"):
            i += 2
            continue
        prev = out[-1][0] if out else ""
        if ch in DROPPED:
            pass
        elif ch in SUPERSCRIPTS:
            # m² 之類的次方保留，其餘上標視為註腳記號
            if ch in "²³" and prev and prev in "m尺分":
                out.append((unicodedata.normalize("NFKC", ch), i))
        elif ch in ",，﹐":
            thousands = ch == "," and prev.isdigit() and text[i + 1:i + 2].isdigit()
            out.append(("," if thousands else "，", i))
        elif ch == "\n":
            out.append(("\n", i))
        else:
            mapped = _canonical(ch)
            if unicodedata.category(ch) == "No" and "/" in mapped and prev.isdigit():
                out.append((" ", i))
            out.extend((c, i) for c in mapped)
        i += 1
    return out


@lru_cache(maxsize=4096)
def norm_map(text, fold=False):
    """回傳 (歸一文字, 位置表)。中文字旁與直線旁的空白會移除，其餘空白整併為一格。"""
    chars, index = [], []
    space_at = None
    for ch, at in _raw_units(text):
        if ch != "\n" and ch.isspace():
            space_at = at if space_at is None else space_at
            continue
        if space_at is not None:
            prev = chars[-1] if chars else "\n"
            if not (prev in "\n|" or ch in "\n|" or _is_cjk(prev) or _is_cjk(ch)):
                chars.append(" ")
                index.append(space_at)
            space_at = None
        for piece in ch.lower() if fold else ch:
            chars.append(piece)
            index.append(at)
    return "".join(chars), tuple(index)


def normalize(text, fold=False):
    return norm_map(text, fold)[0]


def find_all(text, needle, fold=False):
    """歸一後逐字尋找，回傳原文位置清單。"""
    wanted = normalize(re.sub(r"\s+", " ", needle), fold)
    if not wanted:
        return []
    hay, index = norm_map(text, fold)
    spans, at = [], hay.find(wanted)
    while at >= 0:
        end = at + len(wanted)
        # 英數片段要落在詞界上，避免 "5 W" 命中 "15 W"、"AN" 命中 "ANC"
        left = at > 0 and _joined(hay[at - 1], hay[at])
        right = end < len(hay) and _joined(hay[end - 1], hay[end])
        if not left and not right and not _cuts_number(hay, at, end):
            spans.append((index[at], index[end - 1] + 1))
        at = hay.find(wanted, at + 1)
    return spans


def _cuts_number(hay, start, end):
    """A quote may not remove a sign or stop inside a decimal or grouped number."""
    if hay[start].isdigit() and start:
        before = hay[start - 1]
        digit = start > 1 and hay[start - 2].isdigit()
        if (before in ".," and digit) or (before == "-" and not digit):
            return True
    return (hay[end - 1].isdigit() and end + 1 < len(hay)
            and hay[end] in ".," and hay[end + 1].isdigit())


def _joined(a, b):
    return (a.isascii() and b.isascii()
            and ((a.isdigit() and b.isdigit()) or (a.isalpha() and b.isalpha())))


def contains(text, needle, fold=False):
    return bool(find_all(text, needle, fold))


# ---- 句子與段落 ----

class Span(NamedTuple):
    start: int
    end: int
    text: str


_STOPS = "。？！；?!;｡"
_CLOSERS = "」』）)]】\"'”’*"


def _trimmed(text, start, end):
    piece = text[start:end]
    lead = len(piece) - len(piece.lstrip())
    piece = piece.strip()
    return Span(start + lead, start + lead + len(piece), piece) if piece else None


def sentences(text):
    """以句號、問號、驚嘆號、分號、換行切句，逗號與括號不切。"""
    spans, start, i = [], 0, 0
    while i < len(text):
        ch = text[i]
        stop = ch in _STOPS or ch == "\n"
        if ch == ".":
            stop = bool(re.match(r"\.(\s+[A-Z\u3400-\u9fff]|\s*$|\s*\n)", text[i:i + 20])
                        and not re.search(r"(^|\n)\W*\d{1,2}$", text[start:i]))
        if stop:
            i += 1
            while ch != "\n" and i < len(text) and text[i] in _CLOSERS + _STOPS:
                i += 1
            spans.append(_trimmed(text, start, i))
            start = i
        else:
            i += 1
    spans.append(_trimmed(text, start, len(text)))
    return [s for s in spans if s]


def paragraphs(text):
    """每個非空行是一段。原稿一個區塊一行，Markdown 清單一項一行。"""
    spans, start = [], 0
    for line in text.split("\n"):
        spans.append(_trimmed(text, start, start + len(line)))
        start += len(line) + 1
    return [s for s in spans if s]


# ---- 單位表 ----
# 標準寫法 -> 其他寫法。要支援新單位時在這裡加一列即可。

UNITS = {
    # 時間
    "小時": "小时 鐘頭 h hr hrs hour hours", "分鐘": "分钟 min mins minute minutes",
    "秒": "秒鐘 s sec secs second seconds", "毫秒": "ms", "天": "日 day days",
    "週": "周 星期 week weeks", "個月": "个月 month months", "年": "year years",
    "月": "", "點": "", "歲": "",
    # 電與能量
    "W": "瓦 瓦特 watt watts", "kW": "千瓦", "mW": "毫瓦", "MW": "百萬瓦",
    "Wh": "瓦時", "kWh": "度電 千瓦時", "mWh": "", "MWh": "",
    "mAh": "毫安時", "MAh": "", "Ah": "安時", "V": "伏特", "mV": "", "MV": "",
    "A": "安培", "mA": "毫安", "MA": "",
    "Ω": "歐姆 ohm ohms", "J": "焦耳", "kcal": "大卡 千卡", "cal": "", "hp": "馬力 匹", "BTU": "",
    # 長度、面積、體積
    "mm": "公釐 毫米", "mm2": "平方公釐 平方毫米", "mm3": "", "cm3": "立方公分", "km2": "平方公里",
    "cm": "公分 厘米", "m": "公尺 米", "km": "公里", "μm": "um 微米", "nm": "奈米",
    "吋": "英吋 寸 英寸 inch inches ″", "呎": "英尺 ft feet",
    "m2": "平方公尺 平方米", "cm2": "平方公分", "坪": "", "m3": "立方公尺 立方米",
    "L": "l 公升 升 liter liters litre litres", "ml": "毫升 cc c.c.",
    # 重量
    "g": "公克 克 gram grams", "kg": "公斤 千克 kgs", "mg": "毫克", "μg": "ug 微克",
    "lb": "lbs 磅 pound pounds", "oz": "盎司 ounce ounces",
    # 頻率、聲音、光
    "Hz": "赫茲", "kHz": "", "mHz": "", "MHz": "", "GHz": "", "dB": "分貝", "dBA": "dB(A)", "dBm": "",
    "fps": "幀 FPS", "nit": "nits 尼特", "lm": "流明", "lux": "", "K": "",
    # 資料
    "KB": "kB", "MB": "", "GB": "", "TB": "", "kb": "Kb", "Mb": "", "Gb": "", "Tb": "",
    "kbps": "kb/s Kb/s Kbps", "Mbps": "Mb/s", "Gbps": "Gb/s", "Tbps": "Tb/s",
    "KB/s": "KBps kBps kB/s", "MB/s": "MBps", "GB/s": "GBps", "TB/s": "TBps",
    "bit": "bits 位元", "像素": "px 畫素", "MP": "", "dpi": "", "ppi": "",
    # 溫度、壓力、速度
    "°C": "度C 攝氏度", "°F": "度F", "度": "°", "Pa": "帕", "kPa": "", "hPa": "", "bar": "", "psi": "",
    "N": "牛頓", "Nm": "N·m N.m", "km/h": "", "m/s": "", "rpm": "", "轉": "", "ppm": "",
    "ion/cm3": "ions/cm3 個離子/cm3", "mg/m3": "", "μg/m3": "ug/m3",
    # 比例與金額
    "%": "percent 趴", "倍": "x X ×", "折": "", "元": "圓 塊錢 TWD NTD", "美元": "USD", "歐元": "EUR",
    # 量詞
    "次": "times 回", "段": "", "種": "种", "款": "", "部": "", "埠": "", "個": "个", "組": "", "件": "", "片": "",
    "顆": "粒", "台": "臺", "支": "隻 枝", "張": "", "層": "", "色": "", "格": "", "級": "", "代": "",
    "項": "", "位": "", "人": "", "入": "", "包": "", "盒": "", "瓶": "", "罐": "", "條": "", "雙": "",
    "對": "", "頁": "", "字": "", "檔": "", "速": "", "軸": "", "核心": "核", "孔": "", "鍵": "", "卷": "",
    "杯": "", "份": "", "套": "", "步": "", "圈": "", "分": "",
}
# 前面是中文數字時容易誤判的單位（十分、一點、一度），只接受阿拉伯數字
_ARABIC_ONLY = {"分", "度", "點", "月", "折", "字", "代", "速", "對"}
# 「一款、一種、一次」多半是冠詞用法，標為 weak，不進涵蓋與溯源檢查
_COUNTERS = set("次段種款個組件片顆台支張層格代項位人包盒瓶罐條雙對頁檔杯份套步圈部埠孔鍵軸色入") | {"核心"}
# 換著用也不影響意思的量詞，定位事實時視為相同
SAME_COUNTERS = {"台", "個", "部", "支", "款", "組", "入"}
COUNT_UNITS = SAME_COUNTERS | {"埠", "孔"}  # 數量可以寫成 2×、兩個、雙
# 單位字後面接這些字時是別的詞（升級、分享、天線），不是單位。要補詞就加在這裡
_NOT_UNIT_BEFORE = {
    "升": "級降等", "分": "享析類別離散佈", "秒": "殺", "天": "線然氣空花", "次": "世序要", "台": "灣北中南",
    "臺": "灣北中南", "年": "度代輕", "段": "落", "人": "工類體", "入": "門口", "層": "次", "色": "彩", "級": "別",
    "代": "表", "片": "刻", "對": "應比", "元": "件素", "點": "擊", "支": "援持付", "包": "含括裝", "格": "式",
    "條": "件碼", "張": "力", "週": "邊", "周": "邊", "克": "服", "米": "其", "部": "分份門落曲", "組": "合成裝",
    "軸": "承", "速": "度率", "回": "饋收", "度": "假", "件": "數", "位": "置於", "月": "台", "套": "用",
}
# 尺寸與解析度的「A x B」是連乘；其他的「2 x 5 W」是 2 個 5 W
_DIMENSIONS = {"mm", "cm", "m", "km", "μm", "nm", "吋", "呎", "像素"}
_RATE = re.compile(r"/(hr|hour|h|min|sec|s|day|小時|小时|時(?![段間])|分鐘|分钟|分|秒|天|日)(?![A-Za-z])")
_RATE_NAMES = {"hr": "h", "hour": "h", "小時": "h", "小时": "h", "時": "h", "分鐘": "min", "分钟": "min", "分": "min", "sec": "s", "秒": "s",
               "day": "天", "日": "天"}
_HALF_UNITS = {"小時", "分鐘", "秒", "天", "年", "個月", "公尺", "m", "kg", "L", "坪", "倍", "吋"}
# 單一字母大小寫意義不同（5G 不是 5 公克、9H 不是 9 小時）
_CASED = set("hsgmAKxXWwVvLlJN")


def _unit_lookup():
    table = {}
    for name, others in UNITS.items():
        for alias in [name, *others.split()]:
            table.setdefault(normalize(alias), name)
    folded = {}
    for spelling, name in table.items():
        if len(spelling) > 1:
            key = spelling.lower()
            # Case collisions such as mW and MW must never choose a unit by insertion order.
            folded[key] = name if folded.get(key, name) == name else key
    return table, folded


_ALIASES, _ALIASES_FOLDED = _unit_lookup()
_UNIT_RE = re.compile("|".join(re.escape(a) for a in sorted(_ALIASES, key=len, reverse=True)), re.I)
_CJK_UNIT = "|".join(re.escape(a) for a in sorted(_ALIASES, key=len, reverse=True)
                     if _is_cjk(a[0]) and _ALIASES[a] not in _ARABIC_ONLY and a != "日")


def canonical_unit(unit):
    """單位寫法轉成標準寫法，不認得的原樣回傳（已歸一）。"""
    wanted = normalize(unit).strip()
    found = _ALIASES.get(wanted) or _ALIASES_FOLDED.get(wanted.lower())
    rate = _RATE.search(wanted)
    if not found and rate and rate.end() == len(wanted):
        return f"{canonical_unit(wanted[:rate.start()])}/{_RATE_NAMES.get(rate[1], rate[1])}"
    return found or wanted


def known_unit(unit):
    """單位是否在單位表內（含 m3/h 這類每單位時間的寫法）。"""
    base = canonical_unit(unit)
    return base in UNITS or base.rpartition("/")[0] in UNITS


def unit_spellings(unit):
    """這個單位的所有寫法。每單位時間的單位會展開成 m3/h、m3/hr、m3/小時等。"""
    name = canonical_unit(unit)
    listed = [a for a, target in _ALIASES.items() if target == name]
    base, _, per = name.rpartition("/")
    if base in UNITS and per in _RATE_NAMES.values():
        times = [per, *(spelled for spelled, target in _RATE_NAMES.items() if target == per)]
        listed += [f"{a}/{t}" for a in unit_spellings(base) for t in times]
    return listed or [name]


def mentions_unit(text, unit):
    """文字裡有沒有這個單位的任何寫法（表頭寫單位、儲存格只寫數字時用）。"""
    return any(_whole_unit(text, span) for spelling in unit_spellings(unit) for span in find_all(text, spelling))


def _whole_unit(passage, span):
    """這個寫法是不是完整的單位，而不是 m3/小時 裡的 m 或小時。"""
    before, after = normalize(passage[:span[0]]), normalize(passage[span[1]:span[1] + 8])
    latin = _is_latin(passage[span[1] - 1])
    if latin and re.match(r"[²³\d]", passage[span[1]:]):
        return False
    return not _RATE.match(after) and not (_RATE.match("/" + normalize(passage[span[0]:span[1]])) and before.endswith("/"))


# ---- 數字表達 ----

class Num(NamedTuple):
    value: str          # 規範化數值。範圍為 "5-10"
    unit: str           # 標準單位，沒有單位為 ""
    span: tuple         # 原文位置
    raw: str            # 原文片段
    kind: str           # quantity｜bare｜shorthand（10K、5G）｜count（2 x、兩台、雙頻）
    #                     ｜weak（一款、第三代）｜model｜marker
    values: tuple       # 個別數值，範圍有兩個

    @property
    def atoms(self):
        return tuple(atom(v, self.unit) for v in self.values)

    @property
    def countable(self):
        """是否要進涵蓋與溯源檢查。"""
        return self.kind in ("quantity", "bare", "shorthand")


def atom(value, unit):
    """比對用的鍵。沒有單位的純分數（1/2、一半）等同百分比。"""
    if not unit and re.fullmatch(r"0\.\d+|\d+/\d+", value):
        return _format(Fraction(value) * 100), "%"
    return value, unit


def _format(number):
    if number.denominator == 1:
        return str(number.numerator)
    rest = number.denominator
    for prime in (2, 5):
        while rest % prime == 0:
            rest //= prime
    if rest != 1:
        return f"{number.numerator}/{number.denominator}"
    digits = 0
    while (number * 10 ** digits).denominator != 1:
        digits += 1
    whole = abs(number.numerator * 10 ** digits // number.denominator)
    text = str(whole).rjust(digits + 1, "0")
    return ("-" if number < 0 else "") + text[:-digits] + "." + text[-digits:]


_NUM = re.compile(r"(?P<decimal>(?<![\d,])\d+,\d{1,2}(?![\d,]))|(?:\d{1,3}(?:,\d{3})+(?!\d)|\d+)(?:\.\d+)?")
_MIXED = re.compile(r"(?:(\d+) )?(\d+)/(\d+)(?![\d/])")
_DATE = re.compile(r"(\d{4})([/.\-])(\d{1,2})\2(\d{1,2})(?!\d)")
_CODE = re.compile(r"\d+(?:\.\d+){2,}|\d+(?:-\d+){2,}")
_COLON = re.compile(r"\d+(?:\.\d+)?:\d+(?:\.\d+)?(?::\d+)?")
_TOKEN_TAIL = re.compile(r"[A-Za-z0-9]*(?:[-.][A-Za-z0-9]+)*")
_TOKEN_HEAD = re.compile(r"[A-Za-z0-9]+(?:[-.][A-Za-z0-9]+)*[-.]?$")
_MULTIPLIER = {"百": 100, "千": 1000, "萬": 10 ** 4, "万": 10 ** 4, "億": 10 ** 8, "亿": 10 ** 8}
_CURRENCY = re.compile(r"(?:(NT|TW|US)?(\$|€|¥|£) ?|(?<![a-z])(USD|EUR|TWD|NTD) )$", re.I)
_CURRENCY_UNIT = {"€": "歐元", "¥": "¥", "£": "£"}


def _read_unit(s, at):
    """從 at 讀單位，回傳 (標準單位, 結束位置)；讀不到回傳 ("", at)。"""
    start = at
    more = re.compile(r"[+多餘]").match(s, start)
    if more:
        start = more.end()
    if s[start:start + 1] == " ":
        start += 1
    hyphen = s[start:start + 1] == "-" and re.compile(r"-[A-Za-z]").match(s, start)
    if hyphen:
        start += 1
    m = _UNIT_RE.match(s, start)
    while m:
        found, end = m.group(), m.end()
        latin = _is_latin(found[-1])
        blocked = latin and end < len(s) and (_is_latin(s[end]) or (more and s[end].isdigit()))
        name = _ALIASES.get(found) or (_ALIASES_FOLDED.get(found.lower()) if len(found) > 1 else None)
        blocked = blocked or (_is_cjk(found[-1]) and s[end:end + 1] in tuple(_NOT_UNIT_BEFORE.get(found, "")))
        rate = _RATE.match(s, end) if name and not blocked and "/" not in name else None
        if rate and not (len(found) == 1 and latin and found not in _CASED):
            return f"{name}/{_RATE_NAMES.get(rate[1], rate[1])}", rate.end()
        if name and not blocked and not (len(found) == 1 and latin and found not in _CASED):
            if found in "xX×" and re.compile(r" ?[A-Za-z0-9]").match(s, end):
                return "", at
            return name, end
        # 較長的寫法不成立時退一步試較短的（例如 "5m" 之於 "5mx"）
        m = _UNIT_RE.fullmatch(s, start, end - 1) if end - 1 > start else None
    return "", at


def _is_fraction(m):
    """1/2 是分數；50/60 Hz、10/20 W 是並列的兩個值。"""
    top, bottom = int(m.group(2)), int(m.group(3))
    return 0 < top < bottom and (bottom <= 12 or bottom in (100, 1000))


def _read_number(s, at):
    """讀一個數值加單位，回傳 (Fraction, 單位, 結束位置) 或 None。"""
    m = _MIXED.match(s, at)
    if m and _is_fraction(m):
        number = Fraction(int(m.group(2)), int(m.group(3))) + int(m.group(1) or 0)
    else:
        m = _NUM.match(s, at)
        if not m:
            return None
        number = Fraction(m.group().replace(",", "." if m["decimal"] else ""))
    end = m.end()
    if s[end:end + 1] == "成" and s[end + 1:end + 2] not in tuple("為员員分功本長果立熟人不就對套"):
        return number * 10, "%", end + 1
    unit, stop = _read_unit(s, end)
    if not unit and s[end:end + 1] in _MULTIPLIER:
        number *= _MULTIPLIER[s[end]]
        end += 1
        unit, stop = _read_unit(s, end)
    if unit == "天" and s[stop - 1] == "日" and re.search(r"月\d*$", s[:at]):
        unit = "日"
    if unit == "K" and number < 1000:
        return number, "", end
    if unit in _HALF_UNITS and s[stop:stop + 1] == "半" and _is_cjk(s[stop - 1]):
        return number + Fraction(1, 2), unit, stop + 1
    return number, unit, stop if unit else end


def _line_marker(s, at, end):
    head = s[s.rfind("\n", 0, at) + 1:at]
    if re.fullmatch(r"[\s>#\-*+(]*", head) and end - at <= 2 and re.match(r"[.)](?!\d)", s[end:end + 2]):
        return True
    if re.search(r"(?:註|注|※|\*|\[\^?)$", head) and re.match(r"\]|[^\d.]|$", s[end:end + 1]):
        return not head.endswith(("[", "[^")) or s[end:end + 1] == "]"
    return False


def _arabic(s):
    """掃描阿拉伯數字，產生 (數值字串清單, 單位, 起, 迄, 種類)。"""
    at, last_end = 0, -1
    digit = re.compile(r"\d")
    while True:
        m = digit.search(s, at)
        if not m:
            return
        p = m.start()
        plain = re.compile(r"\d+").match(s, p).end()
        glued = p > 0 and p != last_end and (
            _is_latin(s[p - 1])
            or (s[p - 1] in "-." and p > 1 and p - 1 != last_end and _is_latin(s[p - 2])))
        if glued:
            end = _TOKEN_TAIL.match(s, p).end()
            head = _TOKEN_HEAD.search(s, 0, p)
            yield [s[p:plain]], "", head.start() if head else p, end, "model"
            at = end
            continue
        if _line_marker(s, p, plain):
            yield [s[p:plain]], "", p, plain, "marker"
            at = plain
            continue
        m = _DATE.match(s, p)
        if m:
            value = f"{m[1]}-{int(m[3]):02d}-{int(m[4]):02d}"
            yield [value], "date", p, m.end(), "quantity"
            at = last_end = m.end()
            continue
        m = _CODE.match(s, p)
        if m:
            yield [m.group()], "", p, m.end(), "model"
            at = m.end()
            continue
        m = _COLON.match(s, p)
        if m:
            yield [m.group()], "", p, m.end(), "bare"
            at = m.end()
            continue
        items, end = _series(s, p)
        yield from items
        at = last_end = end


_JOINER = re.compile(r" ?[x×X*] ?(?=\d)|(?<=\d) ?/ ?(?=\d)")
_TIMES_WORD = re.compile(r" ?(?:× ?|[xX] |x(?=[A-Z]))(?=[A-Za-z])")  # 1 x WPS 的 x 是數量記號
_SHORTHAND = re.compile(r"[A-Z](?![A-Za-z0-9])")


def _series(s, p):
    """讀單一數值、範圍（5-10 小時）、連乘尺寸（3 x 4 x 5 mm）或並列（50/60 Hz）。"""
    number, unit, end = _read_number(s, p)
    start = p
    money = _CURRENCY.search(s, 0, p)
    if money and not unit:
        start = money.start()
        unit = "美元" if (money[1] or "").upper() == "US" else _CURRENCY_UNIT.get(money[2], "元")
        if money[3]:
            unit = canonical_unit(money[3])
    if not unit and (m := _TIMES_WORD.match(s, end)):
        return [([_format(number)], "", start, end, "count")], m.end()
    first = (number, unit, start, end)
    series = _linked_values(s, first)
    if series:
        return series
    bounds = _numeric_range(s, p, first, money)
    if bounds:
        return bounds
    if _negative(s, p, unit):
        number, start = -number, start - 1
    if not unit and (letter := _SHORTHAND.match(s, end)):
        return [([_format(number)], letter.group(), start, end + 1, "shorthand")], end + 1
    if not unit:
        tail = re.compile(r"-?[A-Za-z]").match(s, end)
        if tail:
            stop = _TOKEN_TAIL.match(s, end).end()
            return [([_format(number)], "", start, max(stop, end), "model")], max(stop, end)
    return [([_format(number)], unit, start, end, "quantity" if unit else "bare")], end


def _linked_values(s, first):
    number, unit, start, end = first
    chain, joints = [(number, unit, start, end)], []
    while m := _JOINER.match(s, chain[-1][3]):
        joints.append(m)
        following = _read_number(s, m.end())
        chain.append((following[0], following[1], m.end(), following[2]))
    if len(chain) > 1:
        shared = chain[-1][1]
        times = [j for j in joints if j.group().strip() != "/"]
        if (len(times) == 1 and times[0] is joints[0] and not unit and shared and shared not in _DIMENSIONS
                and number.denominator == 1):
            return [([_format(number)], "", start, end, "count")], joints[0].end()
        items = [([_format(n)], u or shared, a, b, "quantity" if u or shared else "bare")
                 for n, u, a, b in chain]
        return items, chain[-1][3]
    return None


def _numeric_range(s, p, first, money):
    number, unit, start, end = first
    m = re.compile(r" ?[-~至到] ?(?=[-\d])").match(s, end)
    if m:
        second_at = m.end() + (s[m.end()] == "-")
        second = _read_number(s, second_at) if s[second_at:second_at + 1].isdigit() else None
        if second:
            upper, unit2, end2 = second
            if second_at != m.end():
                upper = -upper
            lower = -number if _negative(s, p, unit2) else number
            loose = end2 < len(s) and _is_latin(s[end2])
            same = unit == unit2 or not unit or (money and not unit2)
            if same and lower < upper and not loose:
                final = unit2 or unit
                start = start - 1 if lower != number else start
                return [([_format(lower), _format(upper)], final, start, end2,
                         "quantity" if final else "bare")], end2
    return None


def _negative(s, p, unit):
    return (unit in ("°C", "°F", "dB", "dBm") and p > 0 and s[p - 1] == "-"
            and not (p > 1 and s[p - 2].isascii() and s[p - 2].isalnum()))


_CN = "零〇一二兩两三四五六七八九十百千萬万億亿"
_CN_DIGIT = {**{c: i for i, c in enumerate("零一二三四五六七八九")}, "〇": 0, "兩": 2, "两": 2}


def chinese_number(text):
    """中文數字轉 Fraction，看不懂回傳 None。"""
    if not text or len(text) > 120 or any(c not in _CN + "點" for c in text):
        return None
    whole, point, decimals = text.partition("點")
    if point:
        base = chinese_number(whole)
        if not decimals or base is None or any(c not in _CN_DIGIT for c in decimals):
            return None
        return base + Fraction(int("".join(str(_CN_DIGIT[c]) for c in decimals)), 10 ** len(decimals))
    if all(c in _CN_DIGIT for c in whole):
        if len(whole) == 1 or len(whole) >= 3:
            return Fraction(int("".join(str(_CN_DIGIT[c]) for c in whole)))
        return None
    return _chinese_sections(whole)


def _chinese_sections(whole):
    previous_scale = 0
    total = section = 0
    digit = None
    for c in whole:
        if c in _CN_DIGIT:
            if digit:
                return None
            digit = _CN_DIGIT[c]
        elif c == "十" or _MULTIPLIER[c] < 10 ** 4:
            if digit is None and c != "十":
                return None
            section += (1 if digit is None else digit) * (10 if c == "十" else _MULTIPLIER[c])
            digit = None
        else:
            scale = _MULTIPLIER[c]
            if previous_scale and scale > previous_scale:
                total *= scale
            total += (section + (digit or 0)) * scale
            section, digit, previous_scale = 0, None, scale
    return Fraction(total + section + (digit or 0)) or None


_CHINESE = re.compile(
    rf"百分之(?P<pct>[{_CN}]+(?:點[{_CN}]+)?)"
    rf"|(?P<den>[{_CN}]+)分之(?P<nume>[{_CN}]+)"
    rf"|(?P<full>百分百)|(?P<halfall>一半)"
    rf"|(?P<ten>[一二兩三四五六七八九])成(?P<five>[一二三四五六七八九])?(?![為员員分功本長果立熟人不就對套])"
    rf"|(?P<onehalf>[{_CN}]+)個半(?P<u1>小時|鐘頭|月)"
    rf"|半(?P<isge>個)?(?P<u2>{_CJK_UNIT}|月)"
    rf"|(?P<lo>[{_CN}]+)[至到](?P<hi>[{_CN}]+)(?P<u3>{_CJK_UNIT})"
    rf"|(?P<n>[{_CN}]+(?:點[{_CN}]+)?)(?P<u4>{_CJK_UNIT})(?P<andhalf>半)?"
    rf"|(?P<pair>雙)(?=[\u4e00-\u9fff])(?!雙方)|(?P<many>[二兩三四五六七八])(?=[頻模鏡麥卡用])")


def _chinese(s):
    at = 0
    while m := _CHINESE.search(s, at):
        g = m.groupdict()
        at = m.start() + 1
        spelled = g["u4"] or g["u3"] or g["u2"]
        following = s[m.end():m.end() + 1]
        if spelled and not g["andhalf"] and following in tuple(_NOT_UNIT_BEFORE.get(spelled, "")):
            continue
        ordinal = m.start() > 0 and s[m.start() - 1] == "第"
        numbers, unit, kind, end = _chinese_values(g, m.end(), ordinal)
        if any(n is None for n in numbers):
            continue
        at = m.end()
        yield [_format(n) for n in numbers], unit, m.start(), end, kind


def _chinese_values(g, end, ordinal):
    kind, unit = "quantity", ""
    half = Fraction(1, 2)
    if g["pct"]:
        numbers, unit = [chinese_number(g["pct"])], "%"
    elif g["den"]:
        top, bottom = chinese_number(g["nume"]), chinese_number(g["den"])
        numbers = [top / bottom if top and bottom else None]
    elif g["full"]:
        numbers, unit = [Fraction(100)], "%"
    elif g["halfall"]:
        numbers = [half]
    elif g["ten"]:
        numbers = [Fraction(_CN_DIGIT[g["ten"]] * 10 + _CN_DIGIT.get(g["five"], 0))]
        unit = "%"
    elif g["onehalf"]:
        base = chinese_number(g["onehalf"])
        numbers = [base + half if base else None]
        unit = "個月" if g["u1"] == "月" else "小時"
    elif g["u2"]:
        unit = "個月" if g["u2"] in ("月", "個月") else _ALIASES[g["u2"]]
        numbers = [half if unit in _HALF_UNITS and (g["isge"] or g["u2"] != "月") else None]
    elif g["pair"] or g["many"]:
        numbers, kind = [Fraction(_CN_DIGIT.get(g["many"], 2))], "count"
    elif g["lo"]:
        numbers, unit = [chinese_number(g["lo"]), chinese_number(g["hi"])], _ALIASES[g["u3"]]
    else:
        return _chinese_measure(g, end, ordinal)
    return numbers, unit, kind, end


def _chinese_measure(g, end, ordinal):
    unit, kind = _ALIASES[g["u4"]], "quantity"
    number = chinese_number(g["n"])
    if number and g["andhalf"]:
        if unit in _HALF_UNITS:
            number += Fraction(1, 2)
        else:
            end -= 1
    if unit in _COUNTERS:
        kind = "count"
    if ordinal or (number == 1 and unit in _COUNTERS):
        kind = "weak"
    return [number], unit, kind, end


@lru_cache(maxsize=4096)
def numeric_expressions(text):
    """抽出數字表達，依位置排序。"""
    s, index = norm_map(text)
    found = list(_arabic(s))
    taken = [(a, b) for _, _, a, b, _ in found]
    found.extend(item for item in _chinese(s) if not any(item[2] < b and a < item[3] for a, b in taken))
    result = []
    for values, unit, start, end, kind in sorted(found, key=lambda x: x[2]):
        span = (index[start], index[end - 1] + 1)
        result.append(Num("-".join(values), unit, span, text[span[0]:span[1]], kind, tuple(values)))
    return tuple(result)


def parse_quantity(value, unit):
    """把帳本的 value 與 unit 讀成單一數字表達；不是數字時回傳 None。"""
    text = f"{value} {unit}".strip()
    found = [n for n in numeric_expressions(text) if n.kind != "marker"]
    if len(found) != 1 or found[0].kind == "model" or found[0].span[0] != 0:
        return None
    return found[0]
