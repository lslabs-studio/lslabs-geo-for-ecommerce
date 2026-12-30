"""以訂閱登入的 CLI 當判讀模型。每次呼叫都是獨立上下文，不帶工具。

不使用 API key，也不把 key 傳進子程序。偵測到超額計費、額度用盡或非訂閱登入
就回報 stop，由呼叫端停止整批。

給外部程式的穩定介面：

    ask_claude(prompt, model, effort, timeout=150) -> dict

一次獨立呼叫，不重試、不寫檔。主要欄位：reply（回覆文字或 None）、model（實際
模型）、problem（None 表示可用）、stop（True 時呼叫端必須停止整批）、warning、
detail、usage、rate、started_at、ended_at。整批開始前請先呼叫一次
Reader("claude", model, effort).preflight() 確認是訂閱登入。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from functools import cached_property

from .common import UNAVAILABLE, GpkError, now

TIMEOUT = 150
_ENV = {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR", "APPDATA",
        "LOCALAPPDATA", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "HOME", "USER", "LOGNAME", "LANG",
        "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
        "CODEX_HOME", "CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME"}
_QUOTA = re.compile(r"rate.?limit|usage limit|insufficient.quota|credit balance|out of.{0,20}usage|limit reached"
                    r"|hit your.{0,20}limit|\b429\b", re.I)
_ALIASES = {"sonnet", "opus", "haiku", "fable", "default"}
_CODEX_OFF = ("shell_tool", "unified_exec", "apps", "plugins", "memories", "hooks", "goals", "browser_use",
              "computer_use", "multi_agent", "multi_agent_v2", "image_generation", "skill_search", "tool_suggest")
CODEX_NEAR_LIMIT = 95


def clean_env(source=None):
    source = os.environ if source is None else source
    return {k: v for k, v in source.items() if k.upper() in _ENV}


def find_cli(name):
    path = shutil.which(f"{name}.exe") or shutil.which(name)
    if not path:
        raise GpkError(f"找不到 {name} CLI。請先安裝並以訂閱帳號登入，或略過模型步驟", UNAVAILABLE)
    return path


def _events(stream):
    found = []
    for line in stream.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            found.append(event)
    return found


def _outcome(**fields):
    """統一格式。problem 為 None 表示可用；stop 為 True 表示整批要停。"""
    return {"reply": None, "model": None, "usage": None, "session": None, "problem": None, "stop": False,
            "warning": None, "detail": None, **fields}


# ---- claude ----

def claude_args(model, effort):
    settings = {"disableAllHooks": True, "autoMemoryEnabled": False, "claudeMdExcludes": ["**/CLAUDE.md"]}
    return ["-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--no-session-persistence", "--strict-mcp-config", "--setting-sources", "",
            "--settings", json.dumps(settings), "--tools", "", "--disable-slash-commands",
            "--permission-mode", "dontAsk", "--system-prompt", "", "--model", model, "--effort", effort]


def claude_input(prompt):
    message = {"role": "user", "content": [{"type": "text", "text": prompt}]}
    return json.dumps({"type": "user", "message": message}, ensure_ascii=False) + "\n"


def parse_claude(stdout, exit_code, model):
    events = _events(stdout)
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), None)
    result = next((e for e in reversed(events) if e.get("type") == "result"), None)
    rate = next((e.get("rate_limit_info") or {} for e in reversed(events) if e.get("type") == "rate_limit_event"), {})
    messages = [e.get("message") or {} for e in events if e.get("type") == "assistant"]
    models = sorted({m["model"] for m in messages if m.get("model")})
    tools = [c.get("type") for m in messages for c in m.get("content") or [] if "tool" in str(c.get("type"))]
    reply = (result or {}).get("result")
    reply = reply if isinstance(reply, str) else None
    complete = bool(result) and not result.get("is_error") and result.get("subtype") == "success" and exit_code == 0
    base = {"model": models[0] if len(models) == 1 else None, "usage": (result or {}).get("usage"),
            "session": (result or {}).get("session_id"),
            "isolation": {k: init.get(k) for k in ("tools", "mcp_servers", "skills", "apiKeySource")} if init else None,
            "rate": {k: rate.get(k) for k in ("status", "isUsingOverage", "overageStatus")} if rate else None}

    def stop(problem, detail):
        return _outcome(**base, reply=reply if complete else None, problem=problem, stop=True, detail=detail)

    limit = _billing_stop(init, rate, reply, complete)
    if limit:
        return stop(*limit)
    if not complete:
        return _outcome(**base, problem="transport", detail=(reply or "沒有完整回覆")[:200])
    if not init or any(init.get(k) for k in ("tools", "mcp_servers", "skills")) or tools:
        return stop("isolation", "上下文不是空的（帶有工具、MCP 或 Skill）")
    if len(models) != 1 or (model not in _ALIASES and models[0] != model):
        return stop("model", f"要求 {model}，實際 {models}")
    warning = "額度即將用盡" if rate.get("status") == "allowed_warning" else None
    return _outcome(**base, reply=reply, warning=warning)


def _billing_stop(init, rate, reply, complete):
    if init and init.get("apiKeySource") not in (None, "none"):
        return ("api_key", "CLI 使用 API key，不是訂閱登入")
    if rate.get("isUsingOverage"):
        return ("quota", "已進入超額計費")
    if rate.get("status") and rate["status"] not in ("allowed", "allowed_warning"):
        return ("quota", f"額度狀態 {rate['status']}")
    # 額度訊息都很短；長回覆（例如整份文案）裡出現類似字眼不算，正常完成時也不看單獨的 429
    if reply and "{" not in reply and len(reply) < 300 and _QUOTA.search(reply.replace("429", "") if complete else reply):
        return ("quota", reply[:200])
    return None


def claude_preflight(cli):
    out = _run([cli, "auth", "status", "--json"], "", 30)[0]
    try:
        status = json.loads(out)
    except ValueError:
        raise GpkError("讀不到 claude 的登入狀態，請先執行 claude 登入") from None
    if not status.get("loggedIn") or status.get("authMethod") != "claude.ai" or status.get("apiKeySource"):
        raise GpkError("claude 不是以訂閱帳號登入。本工具不使用 API key 計費")


# ---- codex ----

def codex_args(model, effort):
    off = [part for name in _CODEX_OFF for part in ("--disable", name)]
    return ["-a", "never", "exec", "--ignore-user-config", "--ephemeral", "--no-read-memories", "--no-subagents",
            "--skip-git-repo-check", "--sandbox", "read-only", "--web-search", "disabled",
            "--reasoning-summary", "none", "--model", model, "--effort", effort, "--json", "--color", "never",
            "-c", 'windows.sandbox="unelevated"', "-c", "project_doc_max_bytes=0",
            "-c", "skills.include_instructions=false", "-c", "suppress_unstable_features_warning=true",
            "--enable", "skip_host_skill_discovery", *off, "-"]


def parse_codex(stdout, stderr, exit_code, model):
    events = _events(stdout)
    items = [e.get("item") or {} for e in events if e.get("type") == "item.completed"]
    replies = [i.get("text") for i in items if i.get("type") == "agent_message"]
    actions = [i.get("type") for i in items if i.get("type") not in ("agent_message", "reasoning")]
    done = next((e for e in events if e.get("type") == "turn.completed"), None)
    errors = [e.get("message") or (e.get("error") or {}).get("message") or ""
              for e in events if e.get("type") in ("error", "turn.failed")]
    frames = _codex_frames(stderr)
    models = sorted({f["response"]["model"] for f in frames if (f.get("response") or {}).get("model")})
    offered = [t for f in frames for t in (f.get("response") or {}).get("tools") or []]
    used = [((f.get("rate_limits") or {}).get("primary") or {}).get("used_percent")
            for f in frames if f.get("type") == "codex.rate_limits"]
    used = [u for u in used if isinstance(u, (int, float))]
    base = {"model": models[0] if len(models) == 1 else None, "usage": (done or {}).get("usage"),
            "session": next((e["thread_id"] for e in events if e.get("thread_id")), None),
            "rate": {"used_percent": used[-1]} if used else None}
    if any(re.search(r"limit|quota|429|credit balance", e, re.I) for e in errors):
        return _outcome(**base, problem="quota", stop=True, detail=errors[-1][:200])
    if not done or exit_code != 0 or not replies:
        return _outcome(**base, problem="transport", detail=(errors[-1] if errors else "沒有完整回覆")[:200])
    if actions or offered:
        return _outcome(**base, reply=replies[-1], problem="isolation", stop=True, detail="上下文帶有工具")
    if models and models != [model]:
        return _outcome(**base, reply=replies[-1], problem="model", stop=True, detail=f"要求 {model}，實際 {models}")
    warning = "額度即將用盡" if used and used[-1] >= CODEX_NEAR_LIMIT else None
    return _outcome(**base, reply=replies[-1], warning=warning)


def _codex_frames(stderr):
    marker = "Received message "
    found = []
    for line in (stderr or "").splitlines():
        at = line.find(marker + "{")
        if at >= 0:
            found += _events(line[at + len(marker):])
    return found


def codex_preflight(cli):
    out, err, code = _run([cli, "login", "status"], "", 30)
    if code != 0 or "Logged in using ChatGPT" not in out + err:
        raise GpkError("codex 不是以 ChatGPT 訂閱帳號登入。本工具不使用 API key 計費")


# ---- 共用 ----

def _run(command, stdin, timeout, extra_env=None):
    """在空的暫存目錄執行，回傳 (stdout, stderr, 結束碼)；逾時結束碼為 None。"""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with tempfile.TemporaryDirectory(prefix="gpk-", ignore_cleanup_errors=True) as cwd:
        try:
            done = subprocess.run(command, input=stdin, check=False, capture_output=True, encoding="utf-8", errors="replace",
                                  timeout=timeout, cwd=cwd, env={**clean_env(), **(extra_env or {})},
                                  creationflags=flags)
        except subprocess.TimeoutExpired:
            return "", "", None
        except OSError as exc:
            raise GpkError(f"無法執行 {command[0]}：{exc}") from None
    return done.stdout or "", done.stderr or "", done.returncode


class Reader:
    """呼叫一次就是一個獨立上下文。"""

    def __init__(self, name, model=None, effort="low", timeout=TIMEOUT):
        if name == "codex" and not model:
            raise GpkError("--reader codex 需要指定 --model")
        self.name, self.model, self.effort = name, model or "haiku", effort
        self.timeout = timeout

    @cached_property
    def cli(self):
        # Cached receipts and --limit 0 require no external CLI or login.
        return find_cli(self.name)

    def preflight(self):
        (claude_preflight if self.name == "claude" else codex_preflight)(self.cli)

    def accepts_model(self, actual):
        if actual is None:
            return self.name == "codex"  # Some Codex replies omit the resolved model.
        alias = self.name == "claude" and self.model in _ALIASES
        return isinstance(actual, str) and bool(actual.strip()) and (alias or actual == self.model)

    def ask(self, prompt):
        started = now()
        if self.name == "claude":
            out, _, code = _run([self.cli, *claude_args(self.model, self.effort)], claude_input(prompt), self.timeout)
            result = parse_claude(out, code, self.model)
        else:
            out, err, code = _run([self.cli, *codex_args(self.model, self.effort)], prompt, self.timeout,
                                  {"RUST_LOG": "error,tungstenite::protocol=trace"})
            result = parse_codex(out, err, code, self.model)
        if code is None:
            result["detail"] = f"逾時 {self.timeout} 秒"
        return {**result, "started_at": started, "ended_at": now(), "exit": code}


def ask_claude(prompt, model, effort, timeout=TIMEOUT):
    """穩定介面，見模組說明。"""
    return Reader("claude", model, effort, timeout).ask(prompt)
