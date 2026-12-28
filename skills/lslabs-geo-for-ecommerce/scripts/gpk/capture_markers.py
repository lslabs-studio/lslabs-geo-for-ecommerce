"""辨識數字、符號與註腳文字。"""
from __future__ import annotations

import re
import unicodedata

_BREAK, _GAP = "\x1e", "\x1d"  # 換行與空一行；只在切註腳時使用，輸出前還原成空格
_SUPER = "⁰¹²³⁴⁵⁶⁷⁸⁹"
_TO_SUPER = str.maketrans("0123456789-", _SUPER + "⁻")
_FROM_SUPER = str.maketrans(_SUPER, "0123456789")
_NOTE_WORD = r"(?:註腳|註釋|附註|備註|註|注|footnotes?|notes?)"
_NOTE_TOKEN = re.compile(
    r"(?:foot-?notes?|end-?notes?|disclaimers?|disclosures?|legal|notes?|remarks?|annotations?|fine-?print)",
    re.I)
_NOTE_HEADING = re.compile(
    r"^(?:註腳|註釋|附註|備註|註|注意事項|免責聲明|footnotes?|notes?|disclaimers?|legal)\s*[:：]?$", re.I)
_EXPONENT_UNIT = re.compile(r"(?:^|[^A-Za-z])(?:[mcdkμn]?m|ft|in|yd|s|公尺|公分|公里|米|吋|呎)$")
_MARK = re.compile("[\ue000-\uf8ff]")
_SYMBOLS = "†‡◊"
_SHAPE = "[§¶△▲☆★◇◆○●]"


def _parse_markers(text: str, linked: bool) -> list[str]:
    """把 sup 或註腳連結的內容解成記號；不是記號就回傳空清單。"""
    text = unicodedata.normalize("NFKC", text).strip()
    text = re.sub(rf"^{_NOTE_WORD}\s*(?=\d|$)", "", text, flags=re.I)
    text = text.strip("[]()【】 ")
    out: list[str] = []
    for part in re.split(r"[,，、\s]+", text):
        part = re.sub(rf"^{_NOTE_WORD}", "", part, flags=re.I)
        span = re.fullmatch(r"(\d{1,2})[-–~](\d{1,2})", part)
        if span and int(span[1]) < int(span[2]) <= int(span[1]) + 20:
            out += [str(n) for n in range(int(span[1]), int(span[2]) + 1)]
        elif re.fullmatch(r"\d{1,3}", part):
            out.append(str(int(part)))
        elif re.fullmatch(r"\*{1,4}|[※*]\d{0,2}|[†‡◊§¶#△▲☆★◇◆○●]{1,2}", part) or linked and re.fullmatch(r"[A-Za-z]", part):
            out.append(part)
        else:
            return []
    return out


def _dedupe(items) -> list:
    return list(dict.fromkeys(items))


_INLINE_NOTE = re.compile(r"[（(]\s*(\*{1,3}|※)\s*(?=[^\s*※)）]{2})")
_STAR = re.compile(r"\*+")


def _scan_text_markers(text: str, star_numbers: set[str], paren_numbers: set[str]):
    """處理沒有用 sup 標示、直接打在文字裡的記號。

    帶數字的記號會從文字移除，以免和前面的數值相連；單獨的 * 與 ※ 保留原樣。
    回傳 (text, refs, local)，local 是同一區塊內就有說明的記號。
    """
    refs: list[str] = []
    local = [m[1] for m in _INLINE_NOTE.finditer(text)]

    def strip(match):
        refs.append(str(int(match[1].translate(_FROM_SUPER))))
        around = text[max(0, match.start() - 1):match.start()] + text[match.end():match.end() + 1]
        return " " if re.fullmatch(r"\d\d", around) else ""

    def superscript(match):
        if _EXPONENT_UNIT.search(text[:match.start()]) or re.search(r"[×x]\s*10$", text[:match.start()]):
            return match[0]
        return strip(match)

    def numbered(match):
        refs.append(match[1] + match[2])
        return ""

    text = re.sub(rf"(?<=.)([{_SUPER}]+)", superscript, text)
    text = re.sub(r"(?<=.)[\[［【]\s*(?:註|注)?\s*(\d{1,2})\s*[\]］】]", strip, text)
    text = re.sub(r"(?<=.)[（(]\s*(?:註|注)[腳釋]?\s*(\d{1,2})\s*[)）]", strip, text)
    text = re.sub(r"(?<=[^備附關\s])\s*註\s*(\d{1,2})(?=$|[\s，。、；,.;)）])", strip, text)
    text = re.sub(r"(?<=.)(※)\s?(\d{1,2})(?!\d)", numbered, text)
    if paren_numbers:  # 頁面有「(1) …」這種條目時，主文的「(1)」才算記號
        choices = "|".join(sorted(paren_numbers, key=len, reverse=True))
        text = re.sub(rf"(?<=.)[（(]\s*({choices})\s*[)）]", strip, text)
        text = re.sub(r"\s+(?=[，。、；：,;!?！？)）])", "", text)
    if star_numbers:
        choices = "|".join(sorted(star_numbers, key=len, reverse=True))
        text = re.sub(rf"(?<=.)(\*)({choices})(?!\d)", numbered, text)
    if re.search(r".[（(]註[)）]", text):
        refs.append("註")

    for match in _STAR.finditer(text):
        before, after = text[:match.start()].rstrip(), text[match.end():]
        if not before or len(match[0]) > 3 or before[-1] in "（(":
            continue
        if re.match(r"\d", after):  # 「轉接頭*2」是數量
            continue
        if re.match(r"\s*\d", after) and re.search(r"\d\s*(?:mm|cm|m|公分|公釐|吋)?$", before):
            continue  # 「10 * 20 cm」是尺寸
        refs.append(match[0])
    refs.extend(match[0] for match in re.finditer(rf"[{_SYMBOLS}]", text) if match.start())
    for match in re.finditer("※", text):
        before, after = text[:match.start()].rstrip(), text[match.end():]
        if not before or before[-1] in "（(":
            continue
        if re.match(r"\s*[^\s，。、；：,.;:!?！？)）]{4}", after):
            local.append("※")  # 句後直接接說明
        else:
            refs.append("※")
    return re.sub(r"\s+", " ", text).strip(), _dedupe(refs), _dedupe(local)


_DEF_SYMBOL = re.compile(rf"^(?:([※*]\d{{1,2}})(?!\d)|(\*{{1,3}}|※|[{_SYMBOLS}]))\s*(?=[^\s*])")
_DEF_NUMBER = re.compile(
    rf"^(?:[\[［【(（]\s*(?:註|注)?\s*(\d{{1,2}})\s*[\]］】)）]|(?:註|注)[腳釋]?\s*(\d{{1,2}})(?!\d)"
    rf"|(\d{{1,2}})\s*[.、．)）:：](?!\d)|([{_SUPER}]+))")
_DEF_WORD = re.compile(r"^(?:註|備註|附註)\s*[:：]")


_NOTE_START = re.compile(
    rf"[\ue000-\uf8ff]+|[\[［【(（]\s*(?:註|注)?\s*(\d{{1,2}})\s*[\]］】)）]|(?:註|注)[腳釋]?\s*(\d{{1,2}})(?!\d)"
    rf"|※\s*(\d{{1,2}})(?!\d)|(\d{{1,2}})\s*[.、．)）](?!\d)|(\*{{1,3}}|※|[{_SYMBOLS}])(?=\s*[^\s*])")


def _note_key(match, markers: list) -> tuple:
    """記號的寫法與編號。kind 4 是「1.」，最容易和步驟混淆。"""
    if _MARK.match(match[0]):
        name = markers[ord(match[0][0]) - 0xE000][0][0]
        return ("sup", int(name)) if name.isdigit() else ("symbol", name)
    for kind in (1, 2, 3, 4):
        if match[kind]:
            return (kind, int(match[kind]))
    return ("symbol", match[5])


def _note_cuts(text: str, markers: list, noted: bool) -> list[int]:
    """找出一段文字裡各則註腳的起點。

    文字本身以記號開頭，或某一行以記號開頭，才視為註腳；其後的編號必須遞增。
    """
    cited = {name for names, _ in markers for name in names}

    def usable(match):
        kind, value = _note_key(match, markers)
        # 「1. 打開盒蓋」這類步驟不切，除非在註腳區，或同一段就引用了這個編號
        return kind != 4 or noted or str(value) in cited

    cuts = []
    first = _NOTE_START.match(text)
    if not first:  # 前面是主文，註腳從某一行才開始
        for line in re.finditer(f"[{_BREAK}{_GAP}]", text):
            found = _NOTE_START.match(text, line.end())
            if found and len(text) - found.end() >= 4 and usable(found):
                first = found
                cuts.append(found.start())
                break
    if not first or not usable(first):
        return []
    kind, value = _note_key(first, markers)
    for match in _NOTE_START.finditer(text, first.end()):
        before = text[:match.start()]
        new_line = before[-1:] in (_BREAK, _GAP)
        ended = bool(re.search(r"[。；;.!！?？)）」]\s*$", before))
        if not (new_line or ended or before[-1:].isspace()) or len(text) - match.end() < 4:
            continue
        found, following = _note_key(match, markers)
        if kind == "symbol" and found == "symbol":
            if not (ended or new_line) and following == value:
                continue
        elif found != kind or not (following == value + 1 or new_line and following > value):
            continue
        cuts.append(match.start())
        value = following
    if cuts:  # 最後一則之後空一行再寫的內容，不屬於那則註腳
        gap = text.find(_GAP, cuts[-1])
        if 0 < gap < len(text) - 4:
            cuts.append(gap)
    return cuts


def _mixed_hint(text: str, markers: list) -> tuple[bool, list[str]]:
    """主文裡像是夾了註腳但不足以切開：(是否可疑, 需要再確認有無引用的編號)。"""
    if _NOTE_START.match(text):
        return False, []
    stops, lines = [], []
    for match in _NOTE_START.finditer(text):
        before, rest = text[:match.start()], text[match.end():]
        kind, value = _note_key(match, markers)
        if kind == 4:
            if before[-1:] in (_BREAK, _GAP):
                lines.append(str(value))
        elif re.search(r"[。！？；]\s*$", before) and re.match(r"\s*[^\s，。、；)）]{8}", rest):
            if kind == "symbol" and rest[:1].isspace():
                continue  # 「。* 後面接下一句」是引用，不是說明
            stops.append((kind, value))
    symbol = any(kind == "symbol" for kind, _ in stops)
    ordered = any(a[0] == b[0] and a[0] != "symbol" and b[1] == a[1] + 1 for a, b in zip(stops[:-1], stops[1:], strict=True))
    return symbol or ordered, lines


# --------------------------------------------------------------------------
# 數字表達
# --------------------------------------------------------------------------

_UNITS = (
    "小時|分鐘|秒鐘|毫秒|秒|時|分|天|日|週|周|個月|月|年|歲|"
    "公分|公釐|毫米|厘米|公尺|公里|英吋|吋|英寸|呎|坪|米|"
    "公克|公斤|毫克|微克|克|公升|毫升|升|磅|盎司|加侖|大卡|千卡|卡|"
    "瓦|伏特|伏|安培|安|分貝|赫茲|流明|度|"
    "倍|次|段|組|件|個|片|顆|粒|支|枝|台|臺|張|包|盒|瓶|罐|條|層|人份|人|種|款|格|吋|色|級|元|折|萬|億|"
    "hours?|hrs?|h|minutes?|mins?|seconds?|secs?|ms|days?|weeks?|months?|years?|"
    "mAh|Ah|kWh|Wh|kW|mW|W|kV|mV|V|mA|A|GHz|MHz|kHz|Hz|dBA?|"
    "mm|cm|km|nm|μm|µm|um|m|inch(?:es)?|in|ft|"
    "mg|mcg|μg|µg|kg|g|lbs?|oz|mL|ml|L|cc|gal|"
    "TB|GB|MB|KB|Tbps|Gbps|Mbps|Kbps|kbps|fps|ppi|dpi|MP|"
    "kcal|cal|kJ|MPa|kPa|hPa|Pa|bar|psi|rpm|RPM|lm|lux|nits?|ppm|K|N·?m|dtex|denier|D")
_NUM = r"[+-]?\d+(?:,\d{3})*(?:\.\d+)?"
_NUMERIC = re.compile(
    rf"(?:NT\$|US\$|HK\$|[$€£¥￥])\s*{_NUM}"
    rf"|(?<![A-Za-z\d.])(?:{_NUM}\s*[-–~～至到×xX*]\s*)*{_NUM}\s*-?\s*"
    rf"(?:%|％|‰|°\s?[CF]?|℃|℉|\"|″|(?:{_UNITS})[²³]?(?![A-Za-z]))"
    rf"|[（(](?:{_UNITS})[²³]?[)）]\s*[|:：]?\s*{_NUM}"
    r"|[一二兩三四五六七八九十百半]+\s*(?:個)?(?:小時|分鐘|秒|天|週|個月|年|倍)")


def numeric_expressions(text: str) -> list[str]:
    """粗估文字裡帶單位的數字表達。"""
    return [m[0] for m in _NUMERIC.finditer(text)]
