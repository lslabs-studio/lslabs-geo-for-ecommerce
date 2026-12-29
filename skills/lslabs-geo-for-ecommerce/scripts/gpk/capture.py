"""網址擷取：把一個公開商品頁轉成可核對的 snapshot.json。

只用標準函式庫。`--render` 才會延遲載入 Playwright。
頁面內容一律當資料處理；遇到阻擋就如實回報，不偽裝也不重試。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import http.client
import ipaddress
import json
import os
import pathlib
import re
import socket
import ssl
import sys
import time
import urllib.parse
import zlib

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    __package__ = "gpk"

from . import __version__, common
from .capture_extract import _Extractor, _is_placeholder, _item, _Run
from .capture_markers import numeric_expressions
from .capture_notes import NO_SECTION, _explain_unresolved, _finalize, _glued_markers
from .capture_tree import (
    _ADVICE,
    _BLOCK_CODE,
    _BLOCK_PHRASES,
    MAIN_SHARE,
    MIN_MAIN_CHARS,
    ZONES,
    _annotate,
    _assign_zones,
    _bare_host,
    _looks_like_listing,
    _lost_page,
    _moved_up,
    _page_signals,
    _parse_jsonld,
    _TreeBuilder,
)

SCHEMA = "gpk.snapshot/1"
USER_AGENT = f"Mozilla/5.0 (compatible; lslabs-geo-for-ecommerce/{__version__})"
MAX_BYTES = 8 * 1024 * 1024
MAX_REDIRECTS = 5
EXIT_OK, EXIT_USAGE, EXIT_CAPTURE = 0, 2, 3


class UrlRejected(ValueError):
    """網址不符合安全規則，未發出請求。"""


class InputError(ValueError):
    """輸入檔案或參數有問題。"""


class RenderUnavailable(RuntimeError):
    """未安裝 Playwright 或瀏覽器。"""


class FetchError(RuntimeError):
    """連線、轉址或回應內容有問題。"""


# --------------------------------------------------------------------------
# 網址安全檢查與下載
# --------------------------------------------------------------------------

def _check_url_syntax(url: str) -> urllib.parse.SplitResult:
    if not url or re.search(r"[\x00-\x20\x7f\\]", url):
        raise UrlRejected("網址是空的，或含有空白、控制字元、反斜線")
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise UrlRejected(f"網址格式錯誤：{exc}") from None
    if parts.scheme.lower() not in ("http", "https"):
        raise UrlRejected("只接受 http 與 https 網址")
    if "@" in parts.netloc:
        raise UrlRejected("拒絕帶有帳號或密碼的網址")
    if not parts.hostname or port == 0:
        raise UrlRejected("網址缺少有效的主機名稱")
    return parts


def _ip_is_public(text: str) -> bool:
    ip = ipaddress.ip_address(text.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address):
        embedded = ip.ipv4_mapped or ip.sixtofour
        if embedded is None and ip in ipaddress.ip_network("64:ff9b::/96"):
            embedded = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if embedded is not None:
            return _ip_is_public(str(embedded))
    return ip.is_global and not (
        ip.is_private or ip.is_loopback or ip.is_link_local
        or ip.is_reserved or ip.is_multicast or ip.is_unspecified
    )


def _ascii_host(host: str) -> str:
    try:
        return host.encode("ascii").decode("ascii")
    except UnicodeEncodeError:
        try:
            return host.encode("idna").decode("ascii")
        except UnicodeError:
            raise UrlRejected("主機名稱無法編碼") from None


def _resolve_public(parts: urllib.parse.SplitResult, allow_private: bool) -> list[str]:
    """解析主機並確認每個位址都是公開位址，回傳可連線的 IP。"""
    host = _ascii_host(parts.hostname)
    port = parts.port or (443 if parts.scheme.lower() == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise FetchError(f"無法解析主機 {host}：{exc}") from None
    addresses = list(dict.fromkeys(info[4][0] for info in infos))
    if not addresses:
        raise FetchError(f"無法解析主機 {host}")
    if not allow_private:
        for address in addresses:
            if not _ip_is_public(address):
                raise UrlRejected(f"主機 {host} 指向非公開位址 {address}，拒絕連線")
    return addresses


def _open_connection(parts, addresses, timeout):
    """直接連到檢查過的 IP，避免檢查後 DNS 又換成別的位址。"""
    host = _ascii_host(parts.hostname)
    secure = parts.scheme.lower() == "https"
    port = parts.port or (443 if secure else 80)
    last: Exception | None = None
    for address in addresses:
        try:
            sock = socket.create_connection((address, port), timeout=timeout)
        except OSError as exc:
            last = exc
            continue
        try:
            if secure:
                sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
        except (OSError, ValueError) as exc:
            sock.close()
            raise FetchError(f"TLS 連線失敗：{exc}") from None
        conn = http.client.HTTPConnection(host, port, timeout=timeout)
        conn.sock = sock
        default = 443 if secure else 80
        shown = f"[{host}]" if ":" in host else host
        return conn, shown if port == default else f"{shown}:{port}"
    raise FetchError(f"連線失敗：{last}")


def _read_limited(response, deadline: float) -> bytes:
    chunks, size = [], 0
    while True:
        if time.monotonic() > deadline:
            raise FetchError("下載逾時")
        chunk = response.read1(65536)
        if not chunk:
            break
        size += len(chunk)
        if size > MAX_BYTES:
            raise FetchError("回應超過 8 MB 上限")
        chunks.append(chunk)
    return b"".join(chunks)


def _decompress(data: bytes, encoding: str) -> bytes:
    encoding = encoding.strip().lower()
    if encoding in ("", "identity"):
        return data
    if encoding not in ("gzip", "x-gzip", "deflate"):
        raise FetchError(f"不支援的壓縮格式 {encoding}")
    modes = (31,) if "gzip" in encoding else (15, -15)
    for wbits in modes:
        try:
            decoder = zlib.decompressobj(wbits)
            out = decoder.decompress(data, MAX_BYTES + 1)
        except zlib.error:
            continue
        if len(out) > MAX_BYTES:
            raise FetchError("解壓後超過 8 MB 上限")
        return out
    raise FetchError("回應內容無法解壓縮")


def _fetch(url: str, timeout: float, allow_private: bool, warnings: list[str]) -> dict:
    current = url
    for hop in range(MAX_REDIRECTS + 1):
        try:
            parts = _check_url_syntax(current)
            addresses = _resolve_public(parts, allow_private)
        except UrlRejected as exc:
            if hop == 0:
                raise
            raise FetchError(f"轉址目的地被拒絕：{exc}") from None
        conn, host_header = _open_connection(parts, addresses, timeout)
        target = urllib.parse.quote(parts.path or "/", safe="/%:@!$&'()*+,;=~-._")
        if parts.query:
            target += "?" + urllib.parse.quote(parts.query, safe="/%:@!$&'()*+,;=~-._?")
        try:
            conn.request("GET", target, headers={
                "Host": host_header,
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,text/plain;q=0.8,*/*;q=0.1",
                "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.5",
                "Accept-Encoding": "gzip",
                "Connection": "close",
            })
            with conn.getresponse() as response:
                location = response.getheader("Location")
                if response.status in (301, 302, 303, 307, 308) and location:
                    following = urllib.parse.urljoin(current, location.strip())
                    following = urllib.parse.quote(following, safe="/%:@!$&'()*+,;=~-._?#[]")
                    if _bare_host(following) != _bare_host(current):
                        warnings.append(
                            f"跨網域轉址：{_bare_host(current)} → {_bare_host(following)}，請確認仍是同一個商品頁")
                    current = following
                    continue
                body = _read_limited(response, time.monotonic() + timeout * 2)
                body = _decompress(body, response.getheader("Content-Encoding") or "")
                return {"final_url": urllib.parse.urldefrag(current)[0], "status": response.status,
                        "content_type": response.getheader("Content-Type") or "", "body": body}
        except (OSError, http.client.HTTPException) as exc:
            raise FetchError(f"讀取失敗：{exc or type(exc).__name__}") from None
        finally:
            conn.close()
    raise FetchError(f"轉址超過 {MAX_REDIRECTS} 次")


def _render_routes(allow_private):
    verdicts: dict[str, bool] = {}

    def allowed(target: str) -> bool:
        parts = urllib.parse.urlsplit(target)
        if parts.scheme in ("data", "blob", "about"):
            return True
        if parts.netloc not in verdicts:
            try:
                _resolve_public(_check_url_syntax(target), allow_private)
                verdicts[parts.netloc] = True
            except (UrlRejected, FetchError):
                verdicts[parts.netloc] = False
        return verdicts[parts.netloc]

    def guard(route):
        if allowed(route.request.url):
            route.continue_()
        else:
            route.abort()
    return allowed, guard


def _render(url: str, timeout: float, allow_private: bool, warnings: list[str]) -> dict:
    _resolve_public(_check_url_syntax(url), allow_private)
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise RenderUnavailable(
            "--render 需要 Playwright。請執行 `pip install playwright` 與 "
            "`playwright install chromium`，或自行另存網頁後改用 --html FILE") from None

    allowed, guard = _render_routes(allow_private)

    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=True)
        except PlaywrightError as exc:
            if "playwright install" in str(exc) or "Executable doesn't exist" in str(exc):
                raise RenderUnavailable(
                    "Playwright 已安裝但缺少瀏覽器，請執行 `playwright install chromium`") from None
            raise FetchError(f"瀏覽器啟動失敗：{str(exc).splitlines()[0]}") from None
        try:
            context = browser.new_context(user_agent=USER_AGENT, locale="zh-TW",
                                          accept_downloads=False, service_workers="block")
            context.route("**/*", guard)
            page = context.new_page()
            response = page.goto(url, wait_until="domcontentloaded", timeout=timeout * 1000)
            try:
                page.wait_for_load_state("networkidle", timeout=min(timeout, 10) * 1000)
            except PlaywrightError:
                warnings.append("頁面在時限內仍有網路活動，內容可能尚未載入完整")
            request = response.request if response else None
            while request is not None:
                if not allowed(request.url):
                    raise FetchError("轉址經過非公開位址，已放棄")
                request = request.redirected_from
            final_url = page.url
            if not allowed(final_url):
                raise FetchError("轉址目的地被拒絕")
            html = page.content()
            status = response.status if response else 200
        except PlaywrightError as exc:
            raise FetchError(f"瀏覽器載入失敗：{str(exc).splitlines()[0]}") from None
        finally:
            browser.close()
    body = html.encode("utf-8", "replace")
    if len(body) > MAX_BYTES:
        raise FetchError("渲染後內容超過 8 MB 上限")
    if _bare_host(final_url) != _bare_host(url):
        warnings.append(
            f"跨網域轉址：{_bare_host(url)} → {_bare_host(final_url)}，請確認仍是同一個商品頁")
    return {"final_url": urllib.parse.urldefrag(final_url)[0], "status": status,
            "content_type": "text/html; charset=utf-8", "body": body}


_CODEC_ALIASES = {"big5": "cp950", "gb2312": "gb18030", "gbk": "gb18030",
                  "iso-8859-1": "cp1252", "latin-1": "cp1252", "ascii": "cp1252"}


def _decode_if_valid(body, codec):
    try:
        return body.decode(codec)
    except (LookupError, UnicodeDecodeError):
        return None


def _decode(body: bytes, content_type: str, warnings: list[str]) -> str:
    for bom, codec in ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")):
        if body.startswith(bom):
            return body.decode(codec, "replace")
    declared = []
    match = re.search(r"charset=[\"']?([\w.:-]+)", content_type, re.I)
    if match:
        declared.append(match.group(1).lower())
    match = re.search(rb"<meta[^>]{0,300}?charset\s*=\s*[\"']?([\w.:-]+)", body[:4096], re.I)
    if match:
        name = match.group(1).decode("ascii", "ignore").lower()
        declared.append("utf-8" if name.startswith("utf-16") else name)
    candidates = [_CODEC_ALIASES.get(name, name) for name in declared] + ["utf-8", "cp950"]
    for codec in dict.fromkeys(candidates):
        if (text := _decode_if_valid(body, codec)) is not None:
            return text
    try:
        text = body.decode(candidates[0], "replace")
    except LookupError:
        text = body.decode("utf-8", "replace")
    warnings.append("部分字元無法依宣告的編碼解讀，已用替代字元表示")
    return text


# --------------------------------------------------------------------------
# 對外介面
# --------------------------------------------------------------------------

def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def _empty(url: str, method: str) -> dict:
    return {
        "schema": SCHEMA, "url": url, "final_url": url, "status": None, "fetched_at": _now(),
        "method": method, "html_sha256": "", "lang": "", "title": "", "blocks": [], "footnotes": [],
        "jsonld": [],
        "diagnostics": {"text_chars": 0, "blocks": 0, "numeric_expressions": 0, "footnote_markers": 0,
                        "unresolved_markers": [], "unresolved_reasons": {}, "main_text_chars": 0, "main_numeric_expressions": 0,
                        "zone_confidence": None,
                        "zones": {}, "warnings": [], "verdict": "error"},
    }


def _parse_html(html: str, final_url: str, warnings: list[str]) -> dict:
    builder = _TreeBuilder()
    builder.feed(html)
    builder.close()
    root = builder.root
    _annotate(root)
    _assign_zones(root)
    extractor = _Extractor(root)
    extractor.walk(root, {})
    blocks, footnotes, notes = _finalize(extractor.items, extractor.anchors)
    jsonld, ld_seen = _parse_jsonld(builder.scripts, warnings)
    hidden = [t for t in extractor.hidden_text if numeric_expressions(t)]
    if hidden:
        warnings.append(f"略過 {len(hidden)} 處帶有數字的隱藏內容（例如收合的規格或頁籤），"
                        "若有缺漏請展開後另存網頁，再用 --html FILE 匯入")
    if extractor.placeholders:
        warnings.append(f"丟棄 {extractor.placeholders} 個只含樣板變數的區塊（例如 {{{{…}}}}），"
                        f"這些內容要由瀏覽器載入才有。{_ADVICE}")
    _explain_unresolved(notes, extractor.hidden_text)
    return {"blocks": blocks, "footnotes": footnotes, "notes": notes, "jsonld": jsonld,
            "ld_seen": ld_seen, "signals": _page_signals(root, final_url)}


def _parse_text(text: str) -> dict:
    items = []
    for number, line in enumerate(text.splitlines(), 1):
        run = _Run()
        run.text(line)
        items += [_item("text", value, f"line[{number}]") for value, *_ in run.finish(True)
                  if value and not _is_placeholder(value)]
    blocks, footnotes, notes = _finalize(items, {})
    return {"blocks": blocks, "footnotes": footnotes, "notes": notes, "jsonld": [], "ld_seen": set(),
            "signals": None}


def _availability(snapshot, signals, html):
    diag, status = snapshot["diagnostics"], snapshot["status"]
    warnings = diag["warnings"]
    visible = snapshot["title"] + " " + " ".join(b["text"] for b in snapshot["blocks"])
    chars = diag["text_chars"]
    challenged = signals is not None and (
        (chars < 1500 and bool(_BLOCK_PHRASES.search(visible)))
        or (chars < 500 and bool(_BLOCK_CODE.search(html))))
    if status in (403, 429) or challenged:
        detail = f"HTTP {status}" if status not in (None, 200) else "頁面內容是驗證或阻擋畫面"
        warnings.append(f"網站阻擋了擷取（{detail}）。請在瀏覽器自行開啟並另存網頁，再用 --html FILE 匯入")
        return "blocked"
    if status not in (None, 200):
        warnings.append(f"HTTP 狀態碼 {status}，請確認網址是否正確")
        return "error"
    if signals:
        lost = _lost_page(snapshot)
        if lost:
            warnings.append(f"{lost}，雖然 HTTP 回應正常，但不是商品頁，請確認網址")
            return "error"
        if _moved_up(snapshot):
            warnings.append(f"網址被轉到較上層的頁面 {snapshot['final_url']}，商品可能已下架，請確認內容")
    return None


def _judge(snapshot: dict, parsed: dict, html: str) -> str:
    diag, signals = snapshot["diagnostics"], parsed["signals"]
    warnings = diag["warnings"]
    if reason := _availability(snapshot, signals, html):
        return reason
    content = [diag["zones"][z] for z in common.CONTENT_ZONES if z in diag["zones"]]
    main_chars = sum(z["text_chars"] for z in content)
    if main_chars < MIN_MAIN_CHARS:
        images = f"，頁面有 {signals['images']} 張圖片" if signals and signals["images"] else ""
        warnings.append(f"主要內容只有 {main_chars} 字{images}，可能由瀏覽器動態載入或文字放在圖片裡。{_ADVICE}")
        return "thin"
    if not any(z["numeric_expressions"] for z in content):
        warnings.append(f"主要內容沒有任何帶單位的數字，可能尚未載入規格。{_ADVICE}")
        return "thin"
    if signals and _looks_like_listing(signals, snapshot["blocks"], snapshot["jsonld"],
                                       parsed["ld_seen"], snapshot["final_url"]):
        warnings.append("看起來是列表頁或首頁，不是單一商品頁，請改用該商品自己的網址")
        return "not_product"
    return "ok"


def _read_file(path) -> bytes:
    try:
        size = os.path.getsize(path)
        if size > MAX_BYTES:
            raise InputError(f"檔案超過 8 MB 上限：{path}")
        return pathlib.Path(path).read_bytes()
    except OSError as exc:
        raise InputError(f"無法讀取檔案 {path}：{exc.strerror or exc}") from None


def capture_url(url, *, render=False, html_file=None, text_file=None, timeout=30,
                _allow_private=False) -> dict:
    """擷取網址並回傳 gpk.snapshot/1。

    網址本身不合規則時拋出 UrlRejected，匯入檔有問題拋出 InputError，
    缺少 Playwright 拋出 RenderUnavailable；其他失敗都寫在 diagnostics.verdict。
    `_allow_private` 只供測試連到本機伺服器。
    """
    url = (url or "").strip()
    _check_url_syntax(url)
    if sum(map(bool, (render, html_file, text_file))) > 1:
        raise InputError("--render、--html、--text 只能擇一使用")
    method = "file" if html_file or text_file else "rendered" if render else "static"
    snapshot = _empty(url, method)
    diag = snapshot["diagnostics"]
    warnings = diag["warnings"]

    if method == "file":
        fetched = {"final_url": url, "status": None, "body": _read_file(html_file or text_file),
                   "content_type": "text/html" if html_file else "text/plain"}
    else:
        try:
            fetched = (_render if render else _fetch)(url, timeout, _allow_private, warnings)
        except FetchError as exc:
            warnings.append(f"{exc}。{_ADVICE}")
            return snapshot

    snapshot.update(final_url=fetched["final_url"], status=fetched["status"],
                    html_sha256=hashlib.sha256(fetched["body"]).hexdigest())
    media = fetched["content_type"].split(";")[0].strip().lower()
    if media and media not in ("text/html", "application/xhtml+xml", "text/plain"):
        if fetched["status"] in (403, 429):
            warnings.append(f"網站阻擋了擷取（HTTP {fetched['status']}）")
            diag["verdict"] = "blocked"
        else:
            warnings.append(f"回應不是網頁（{media}），無法擷取")
        return snapshot

    text = _decode(fetched["body"], fetched["content_type"], warnings)
    if media == "text/plain":
        parsed = _parse_text(text)
    else:
        parsed = _parse_html(text, fetched["final_url"], warnings)
        snapshot["title"] = parsed["signals"]["title"] or parsed["signals"]["og_title"]
        snapshot["lang"] = parsed["signals"]["lang"]
    snapshot.update(blocks=parsed["blocks"], footnotes=parsed["footnotes"], jsonld=parsed["jsonld"])
    _summarize_zones(diag, parsed)
    _note_warnings(diag, parsed)
    diag["verdict"] = _judge(snapshot, parsed, text)
    return snapshot


def _summarize_zones(diag, parsed):
    warnings = diag["warnings"]
    notes = parsed["notes"]
    diag.update(text_chars=sum(len(b["text"]) for b in parsed["blocks"]), blocks=len(parsed["blocks"]),
                numeric_expressions=sum(len(numeric_expressions(b["text"])) for b in parsed["blocks"]),
                footnote_markers=notes["count"], unresolved_markers=notes["unresolved"])
    for zone in ZONES:
        texts = [b["text"] for b in parsed["blocks"] if b["zone"] == zone]
        if texts:
            diag["zones"][zone] = {"blocks": len(texts), "text_chars": sum(map(len, texts)),
                                   "numeric_expressions": sum(len(numeric_expressions(t)) for t in texts)}
    main = diag["zones"].get("main", {})
    diag["main_text_chars"] = main.get("text_chars", 0)
    diag["main_numeric_expressions"] = main.get("numeric_expressions", 0)
    unsure = main.get("text_chars", 0) + diag["zones"].get("unknown", {}).get("text_chars", 0)
    if parsed["signals"] and unsure:  # 純文字匯入沒有版面可判斷
        diag["zone_confidence"] = round(diag["main_text_chars"] / unsure, 3)
        if diag["zone_confidence"] < MAIN_SHARE:
            warnings.append("主要內容區辨識不確定，請用 `blocks --all` 檢視")


def _note_warnings(diag, parsed):
    notes = parsed["notes"]
    warnings = diag["warnings"]
    if notes["mixed"]:
        warnings.append(f"疑似主文與註腳混排 {len(notes['mixed'])} 塊，未切開，請人工判斷："
                        + "、".join(notes["mixed"][:10]))
    diag["unresolved_reasons"] = notes["reasons"]
    for reason, advice in (
            ("hidden", "說明可能在收合區或頁籤的隱藏內容裡，請展開後另存網頁，再用 --html FILE 匯入"),
            ("elsewhere", "只有別的區段用同一個記號寫了說明，內容未必相關，因此沒有配對"),
            ("absent", "擷取到的 HTML（含隱藏區）裡沒有對應說明，可能在圖片中、由瀏覽器載入，或原頁沒有提供")):
        names = [n for n in notes["unresolved"] if notes["reasons"][n] == reason]
        if names:
            warnings.append(f"有 {len(names)} 種註腳記號找不到對應說明：" + "、".join(names) + f"。{advice}")
    for name in notes["ambiguous"]:
        count = len({f["block_id"] for f in parsed["footnotes"] if f["marker"] == name})
        warnings.append(f"記號「{name}」對到 {count} 則註腳，原頁沒有區分，請依內容判斷各自適用哪一則")
    if notes["split"]:
        warnings.append("記號 " + "、".join(notes["split"]) + " 在不同區段各有說明，已依區段配對（見 footnotes 的 scope），請核對")
    glued = _glued_markers(parsed["blocks"])
    if glued:
        warnings.append(f"疑似黏附的註腳記號 {len(glued)} 處，未自動處理，請人工判斷：" + "、".join(glued[:10]))


def write_snapshot(run_dir, snapshot) -> pathlib.Path:
    """寫出 DIR/snapshot.json，回傳路徑。"""
    folder = pathlib.Path(run_dir)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "snapshot.json"
    common.write_json(path, snapshot)
    return path


def _append_run(run_dir, entry: dict) -> None:
    path = pathlib.Path(run_dir) / "run.json"
    records = []
    if path.exists():
        try:
            records = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            records = None
        if not isinstance(records, list):
            raise InputError(f"{path} 不是 JSON 陣列，未附加紀錄")
    records.append(entry)
    common.write_json(path, records)


# --------------------------------------------------------------------------
# 命令
# --------------------------------------------------------------------------

def _fail(args, message: str, code: int) -> int:
    if args.json:
        common.line(json.dumps({"ok": False, "error": message, "exit_code": code}, ensure_ascii=False))
    else:
        common.line(message, file=sys.stderr)
    return code


def cmd_capture(args) -> int:
    try:
        snapshot = capture_url(args.url, render=args.render, html_file=args.html,
                               text_file=args.text, timeout=args.timeout)
        path = write_snapshot(args.run, snapshot)
        diag = snapshot["diagnostics"]
        code = EXIT_OK if diag["verdict"] in ("ok", "not_product") else EXIT_CAPTURE
        _append_run(args.run, {
            "command": "capture", "at": snapshot["fetched_at"], "status": code, "url": snapshot["url"],
            "final_url": snapshot["final_url"], "method": snapshot["method"],
            "html_sha256": snapshot["html_sha256"], "verdict": diag["verdict"],
            "outputs": {"snapshot.json": hashlib.sha256(path.read_bytes()).hexdigest()}})
    except (UrlRejected, InputError) as exc:
        return _fail(args, str(exc), EXIT_USAGE)
    except RenderUnavailable as exc:
        return _fail(args, str(exc), EXIT_CAPTURE)
    except OSError as exc:
        return _fail(args, f"無法寫入 {args.run}：{exc}", EXIT_USAGE)
    if args.json:
        common.line(json.dumps({"ok": code == EXIT_OK, "exit_code": code, "snapshot": str(path),
                          **{k: snapshot[k] for k in ("url", "final_url", "status", "method", "title")},
                          "footnotes": len(snapshot["footnotes"]), "jsonld": len(snapshot["jsonld"]),
                          "diagnostics": diag}, ensure_ascii=False, indent=2))
        return code
    common.line(f"判定：{diag['verdict']}（HTTP {snapshot['status'] or '無'}，{snapshot['method']}）")
    common.line(f"標題：{snapshot['title']}")
    common.line("區域：" + "、".join(f"{z} {v['blocks']} 塊／{v['text_chars']} 字／數字 {v['numeric_expressions']}"
                            for z, v in diag["zones"].items()))
    common.line(f"區塊 {diag['blocks']}，文字 {diag['text_chars']} 字，數字表達 {diag['numeric_expressions']}，"
          f"註腳記號 {diag['footnote_markers']}，未對上 {len(diag['unresolved_markers'])} 種")
    for warning in diag["warnings"]:
        common.line(f"注意：{warning}")
    common.line(f"已寫入 {path}")
    return code


def _section_members(blocks: list[dict], section: str) -> list[dict]:
    """標題本身加上它底下的所有內容，包含子標題。"""
    if section == NO_SECTION:
        return [b for b in blocks if b["section"] == NO_SECTION]
    members = {section}
    out = []
    for block in blocks:
        if block["id"] == section or block["section"] in members:
            out.append(block)
            if block["kind"] == "heading":
                members.add(block["id"])
    return out


def cmd_blocks(args) -> int:
    path = pathlib.Path(args.run) / "snapshot.json"
    try:
        blocks = json.loads(path.read_text(encoding="utf-8"))["blocks"]
    except OSError:
        return _fail(args, f"找不到 {path}，請先執行 capture", EXIT_USAGE)
    except (ValueError, KeyError, TypeError):
        return _fail(args, f"{path} 不是有效的快照", EXIT_USAGE)
    total = len(blocks)
    if args.section:
        if args.section != NO_SECTION and all(b["id"] != args.section for b in blocks):
            return _fail(args, f"沒有區塊 {args.section}", EXIT_USAGE)
        blocks = _section_members(blocks, args.section)
    if args.grep:
        needle = args.grep.casefold()
        blocks = [b for b in blocks if needle in b["text"].casefold()]
    if args.numbers:
        blocks = [b for b in blocks if numeric_expressions(b["text"])]
    matched = len(blocks)
    zones = [z.strip() for z in args.zone.split(",") if z.strip()] if args.zone else common.CONTENT_ZONES
    wrong = [z for z in zones if z not in ZONES]
    if wrong or not zones:
        return _fail(args, f"--zone 只接受 {','.join(ZONES)}", EXIT_USAGE)
    if not args.all:
        blocks = [b for b in blocks if b.get("zone") in zones]
    omitted = matched - len(blocks)

    def shown(text):
        return text if args.full or len(text) <= 120 else text[:120] + "…"
    if args.json:
        rows = [{**{k: b[k] for k in ("id", "kind", "section", "refs")},
                 "zone": b.get("zone", "unknown"), "text": shown(b["text"])}
                for b in blocks]
        common.line(json.dumps({"total": total, "matched": len(rows), "omitted": omitted, "blocks": rows},
                         ensure_ascii=False, indent=2))
        return EXIT_OK
    for block in blocks:
        kind = block["kind"] + (str(block.get("level") or "") if block["kind"] == "heading" else "")
        refs = f" refs={','.join(block['refs'])}" if block["refs"] else ""
        common.line(f"{block['id']} [{kind}] {block.get('zone', 'unknown')} section={block['section']}{refs}  {shown(block['text'])}")
    hint = f"，另有 {omitted} 個在其他區域，加 --all 可列出" if omitted else ""
    common.line(f"共 {total} 個區塊，列出 {len(blocks)} 個{hint}")
    return EXIT_OK


def register(subparsers) -> None:
    """註冊 capture 與 blocks 兩個子命令。"""
    cap = subparsers.add_parser("capture", help="擷取商品頁並寫出 snapshot.json")
    cap.add_argument("url", help="公開的 http 或 https 商品網址")
    cap.add_argument("--run", required=True, metavar="DIR", help="本次執行的資料夾")
    source = cap.add_mutually_exclusive_group()
    source.add_argument("--render", action="store_true", help="用 Playwright 開啟頁面後再擷取")
    source.add_argument("--html", metavar="FILE", help="改讀已另存的網頁")
    source.add_argument("--text", metavar="FILE", help="改讀純文字檔，每行一個區塊")
    cap.add_argument("--timeout", type=float, default=30, metavar="秒", help="連線逾時，預設 30")
    cap.add_argument("--json", action="store_true", help="以 JSON 輸出結果")
    cap.set_defaults(func=cmd_capture)

    blk = subparsers.add_parser("blocks", help="列出快照的區塊")
    blk.add_argument("--run", required=True, metavar="DIR", help="本次執行的資料夾")
    blk.add_argument("--grep", metavar="字串", help="只列出含有這段文字的區塊")
    blk.add_argument("--section", metavar="ID", help="只列出這個標題底下的區塊")
    blk.add_argument("--numbers", action="store_true", help="只列出含帶單位數字的區塊")
    area = blk.add_mutually_exclusive_group()
    area.add_argument("--zone", metavar="區域", help=f"逗號分隔，可用 {','.join(ZONES)}；預設 main,unknown")
    area.add_argument("--all", action="store_true", help="列出所有區域")
    blk.add_argument("--full", action="store_true", help="不截斷文字")
    blk.add_argument("--json", action="store_true", help="以 JSON 輸出結果")
    blk.set_defaults(func=cmd_blocks)


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="capture.py", description="商品頁擷取")
    subparsers = parser.add_subparsers(dest="command", required=True)
    register(subparsers)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
