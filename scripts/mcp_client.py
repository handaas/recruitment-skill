#!/usr/bin/env python3
"""MCP client for the recruitment-report skill.

Connects to the upstream HandaaS MCP server in two ways:

1. **Remote MCP (preferred)** — set ``RECRUITMENT_MCP_URL`` (or the generic
   ``HANDAAS_MCP_URL``) to a streamable-http endpoint. The official HandaaS
   endpoint uses a runtime ``token`` query parameter; other hosts use Bearer auth.
2. **Local MCP (fallback)** — when no URL is configured, the client boots the
   local ``handaas-mcp-server/recruitment-mcp-server/server/mcp_server.py`` over
   stdio using the MCP SDK. The local server reads its own ``.env`` for
   credentials; this client never handles secrets.

Usage::

    python mcp_client.py ping
    python mcp_client.py list-tools
    python mcp_client.py call-tool --tool recruitment_employer_profile \
        --arguments-json '{"matchKeyword": "某企业全称", "keywordType": "name"}'

This file prints only redacted config in errors and never prints
tokens/signatures/credentials.
"""
from __future__ import annotations

import argparse
import asyncio
import atexit
import contextlib
import json
import logging
import os
import threading
import time
import pathlib
import urllib.parse
from contextlib import contextmanager
from typing import Any, Dict, Optional, Tuple

from common import billing_unconfirmed
from common import (
    DOMAIN_UPPER,
    MCP_SERVER_DIR,
    ConfigError,
    env,
    is_placeholder,
    load_config,
    print_json,
    redact,
)

from mcp_server_wrapper import local_stdio_env


# --------------------------------------------------------------------------- #
# Config resolution
# --------------------------------------------------------------------------- #


def _make_sse_safe_http_client(httpx_mod: Any, **kwargs: Any) -> Any:
    """Create an httpx.AsyncClient whose SSE aiter_lines splits ONLY on CR/LF (immune to U+2028/U+2029)."""
    class _SseSafeAsyncClient(httpx_mod.AsyncClient):
        async def send(self, request: Any, *args: Any, **send_kwargs: Any) -> Any:
            resp = await super().send(request, *args, **send_kwargs)
            ctype = (resp.headers.get("content-type") or "").lower()
            if "text/event-stream" in ctype:
                orig_aiter_text = resp.aiter_text

                async def _safe_aiter_lines():
                    buf = ""
                    async for chunk in orig_aiter_text():
                        buf += chunk
                        start = 0
                        i = 0
                        n = len(buf)
                        while i < n:
                            ch = buf[i]
                            if ch == "\n":
                                yield buf[start:i]
                                i += 1
                                start = i
                            elif ch == "\r":
                                if i + 1 < n:
                                    yield buf[start:i]
                                    i += 2 if buf[i + 1] == "\n" else 1
                                    start = i
                                else:
                                    break
                            else:
                                i += 1
                        buf = buf[start:]
                    if buf:
                        yield buf.rstrip("\r")

                resp.aiter_lines = _safe_aiter_lines  # type: ignore[assignment]
            return resp

    return _SseSafeAsyncClient(**kwargs)


def resolve_mcp_url() -> Optional[str]:
    url = env(f"{DOMAIN_UPPER}_MCP_URL", "HANDAAS_MCP_URL")
    if not url or is_placeholder(url):
        return None
    return url


def resolve_mcp_token() -> Optional[str]:
    token = env(f"{DOMAIN_UPPER}_MCP_TOKEN")
    if not token or is_placeholder(token):
        return None
    return token


def resolve_local_server_path() -> Optional[pathlib.Path]:
    """Locate the upstream MCP server.py for stdio bootstrap."""
    config = load_config(allow_example=False)
    explicit = (config.get("mcp_server_root") or "").strip() if isinstance(config, dict) else ""
    candidates = []
    if explicit:
        candidates.append(pathlib.Path(explicit).expanduser())
    env_root = env("HANDAAS_MCP_SERVER_ROOT")
    if env_root:
        candidates.append(pathlib.Path(env_root).expanduser() / MCP_SERVER_DIR / "server" / "mcp_server.py")
    # Common sibling layout: <project>/handaas-mcp-server/<server>/server/mcp_server.py
    here = pathlib.Path(__file__).resolve()
    for parent in [here.parents[2], pathlib.Path.cwd(), pathlib.Path.cwd().parent, pathlib.Path.home() / "Project"]:
        candidates.append(parent / "handaas-mcp-server" / MCP_SERVER_DIR / "server" / "mcp_server.py")
    for candidate in candidates:
        if candidate and candidate.exists():
            return candidate.resolve()
    return None


def get_connection_config() -> Dict[str, Any]:
    """Return a descriptor of how we will connect (remote preferred)."""
    url = resolve_mcp_url()
    if url:
        token = resolve_mcp_token() or ""
        _remote_auth_options(url, token)
        return {"mode": "remote", "url": url, "token": token}
    local_path = resolve_local_server_path()
    if local_path:
        return {"mode": "local", "server_path": str(local_path)}
    return {}


# --------------------------------------------------------------------------- #
# Result extraction
# --------------------------------------------------------------------------- #

def _plain(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", by_alias=True)
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain(item) for item in value]
    return value


def _extract_tool_result(value: Any) -> Any:
    plain = _plain(value)
    pending = billing_unconfirmed(plain)
    if pending:
        return pending
    if isinstance(plain, dict):
        # MCP CallToolResult failure state takes precedence over any content.
        if plain.get("isError") is True or plain.get("is_error") is True:
            return {"_error": "MCP tool call failed"}
        structured = plain.get("structuredContent") or plain.get("structured_content")
        if structured is not None:
            if isinstance(structured, dict) and set(structured.keys()) == {"result"}:
                return structured["result"]
            return structured
        content = plain.get("content")
        if isinstance(content, list) and content:
            texts = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    texts.append(str(item.get("text") or ""))
            text = "\n".join(texts).strip()
            if text:
                try:
                    return json.loads(text)
                except json.JSONDecodeError:
                    return {"text": text}
    return plain


def _tools_to_list(payload: Any) -> list:
    if isinstance(payload, dict):
        if isinstance(payload.get("tools"), list):
            return payload["tools"]
    if isinstance(payload, list):
        return payload
    return []


def tool_count(payload: Any) -> int:
    return len(_tools_to_list(payload))


# --------------------------------------------------------------------------- #
# Remote MCP (streamable-http)
# --------------------------------------------------------------------------- #

def _remote_auth_options(url: str, token: str) -> tuple[Dict[str, str], Dict[str, str]]:
    try:
        parsed = urllib.parse.urlsplit(url)
        query = dict(urllib.parse.parse_qsl(parsed.query, keep_blank_values=True))
    except ValueError:
        raise ConfigError("Remote MCP URL 格式无效") from None
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ConfigError("Remote MCP 必须使用完整的 HTTP / HTTPS 地址")
    official = parsed.hostname == "mcp.handaas.com"
    if official and parsed.scheme != "https":
        raise ConfigError("旷湖平台 MCP 必须使用 HTTPS")
    if "token" in query:
        if not query["token"]:
            raise ConfigError("请移除 MCP URL 中的空 token 参数，并通过环境变量提供完整 Token")
        return {}, {}
    if official:
        if not token:
            raise ConfigError("旷湖平台 MCP 缺少 Token；请设置 RECRUITMENT_MCP_TOKEN")
        return {}, {"token": token}
    return ({"Authorization": f"Bearer {token}"} if token else {}), {}


class _CredentialLogFilter(logging.Filter):
    def __init__(self, url: str, token: str):
        super().__init__()
        values = [token]
        try:
            values.extend(value for key, value in urllib.parse.parse_qsl(
                urllib.parse.urlsplit(url).query
            ) if key.lower() in {"token", "signature", "secret", "secret_id", "secret_key"})
        except ValueError:
            pass
        self.values = sorted({
            variant for value in values if value
            for variant in (value, urllib.parse.quote(value, safe=""), urllib.parse.quote_plus(value))
        }, key=len, reverse=True)

    def redact_text(self, text: str) -> str:
        for value in self.values:
            text = text.replace(value, "***REDACTED***")
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self.redact_text(record.getMessage())
        record.args = ()
        if record.exc_info:
            record.exc_text = self.redact_text(logging.Formatter().formatException(record.exc_info))
            record.exc_info = None
        elif record.exc_text:
            record.exc_text = self.redact_text(record.exc_text)
        if record.stack_info:
            record.stack_info = self.redact_text(record.stack_info)
        return True


@contextmanager
def _private_remote(url: str, token: str):
    privacy = _CredentialLogFilter(url, token)
    handlers = set(logging.getLogger().handlers)
    for logger in logging.Logger.manager.loggerDict.values():
        if isinstance(logger, logging.Logger):
            handlers.update(logger.handlers)
    if logging.lastResort is not None:
        handlers.add(logging.lastResort)
    for handler in handlers:
        handler.addFilter(privacy)
    try:
        yield
    except ConfigError:
        raise
    except Exception as exc:
        statuses = set()

        def collect_statuses(error):
            status = getattr(getattr(error, "response", None), "status_code", None)
            if isinstance(status, int):
                statuses.add(status)
            for child in getattr(error, "exceptions", ()):
                collect_statuses(child)

        collect_statuses(exc)
        status_text = "；HTTP " + "/".join(map(str, sorted(statuses))) if statuses else ""
        raise ConfigError(
            f"Remote MCP 请求失败（{type(exc).__name__}{status_text}）；请核对地址、Token 授权和网络状态"
        ) from None
    finally:
        for handler in handlers:
            handler.removeFilter(privacy)


async def _remote_call_tool(url: str, token: str, tool: str, arguments: Dict[str, Any], timeout: int) -> Any:
    try:
        import httpx
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client
    except Exception as exc:  # pragma: no cover
        raise ConfigError("调用 Remote MCP 需要 Python 包 mcp 和 httpx。请运行：pip install 'mcp>=1.6.0' httpx") from exc

    with _private_remote(url, token):
        headers, params = _remote_auth_options(url, token)
        async with _make_sse_safe_http_client(httpx, headers=headers, params=params, timeout=httpx.Timeout(timeout, read=max(timeout, 300)), follow_redirects=True) as http_client:
            async with streamable_http_client(url=url, http_client=http_client) as streams:
                read_stream, write_stream, *_ = streams
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    result = await session.call_tool(tool, arguments)
                    return _extract_tool_result(result)


async def _remote_list_tools(url: str, token: str, timeout: int) -> Any:
    try:
        import httpx
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client
    except Exception as exc:  # pragma: no cover
        raise ConfigError("列出 Remote MCP tools 需要 Python 包 mcp 和 httpx。请运行：pip install 'mcp>=1.6.0' httpx") from exc

    with _private_remote(url, token):
        headers, params = _remote_auth_options(url, token)
        async with _make_sse_safe_http_client(httpx, headers=headers, params=params, timeout=httpx.Timeout(timeout, read=max(timeout, 300)), follow_redirects=True) as http_client:
            async with streamable_http_client(url=url, http_client=http_client) as streams:
                read_stream, write_stream, *_ = streams
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    result = await session.list_tools()
                    return _plain(result)


# --------------------------------------------------------------------------- #
# Local MCP (stdio)
# --------------------------------------------------------------------------- #

async def _local_call_tool(server_path: str, tool: str, arguments: Dict[str, Any], timeout: int) -> Any:
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
    except Exception as exc:  # pragma: no cover
        raise ConfigError("调用本地 MCP 需要 Python 包 mcp。请运行：pip install 'mcp>=1.6.0'") from exc

    server_cwd = str(pathlib.Path(server_path).resolve().parents[1])
    wrapper = str(pathlib.Path(__file__).resolve().parent / "mcp_server_wrapper.py")
    params = StdioServerParameters(command=sys_exec(), args=[wrapper, str(server_path)], env=local_stdio_env(), cwd=server_cwd)
    async with stdio_client(params) as streams:
        read_stream, write_stream, *_ = streams
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.call_tool(tool, arguments)
            return _extract_tool_result(result)


async def _local_list_tools(server_path: str, timeout: int) -> Any:
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
    except Exception as exc:  # pragma: no cover
        raise ConfigError("列出本地 MCP tools 需要 Python 包 mcp。请运行：pip install 'mcp>=1.6.0'") from exc

    server_cwd = str(pathlib.Path(server_path).resolve().parents[1])
    wrapper = str(pathlib.Path(__file__).resolve().parent / "mcp_server_wrapper.py")
    params = StdioServerParameters(command=sys_exec(), args=[wrapper, str(server_path)], env=local_stdio_env(), cwd=server_cwd)
    async with stdio_client(params) as streams:
        read_stream, write_stream, *_ = streams
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.list_tools()
            return _plain(result)


def sys_exec() -> str:
    return os.environ.get("HANDAAS_MCP_PYTHON") or "python3"


# --------------------------------------------------------------------------- #
# Per-product rate limiter (5 QPS) & persistent MCP session pool
# --------------------------------------------------------------------------- #

DEFAULT_PRODUCT_QPS = 5.0
_RATE_LIMIT_SLEEP = time.sleep

TOOL_PRODUCT_IDS: Dict[str, Tuple[str, ...]] = {
    "recruitment_business_scale": ("67189489ae286373219cdd32",),
    "recruitment_demand_analysis": ("66b338e274bf098447db7f09", "66b338e274bf098447db7f1b",),
    "recruitment_employer_profile": ("66b338e274bf098447db7f1b",),
    "recruitment_enterprise_search": ("675cea1f0e009a9ea37edaa1",),
    "recruitment_job_search": ("66b338e274bf098447db7f09",),
    "recruitment_salary": ("66b338e274bf098447db7f09",),
    "recruitment_social_security_info": ("66a25a5fc9953b6f556f310c",),
    "recruitment_trend": ("66b338e274bf098447db7f1b",),
    "recruitment_patent_stats": ('66d5b7df537c3f61d646c230',),
    "recruitment_court_hearings": ('66a0e123bc2d198e864482c4',),
    "recruitment_litigation_risk_profile": ('66bb1aa834d3cd3e43928163',),
}


def _resolve_product_qps(default: float = DEFAULT_PRODUCT_QPS) -> float:
    raw = os.environ.get("HANDAAS_PRODUCT_QPS")
    if raw is None or not str(raw).strip():
        return default
    try:
        val = float(str(raw).strip())
    except ValueError:
        return default
    if val != val or val == float("inf") or val == float("-inf"):
        return default
    return val


def _reuse_session_enabled() -> bool:
    raw = os.environ.get("HANDAAS_MCP_REUSE_SESSION", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _product_keys_for_tool(tool: str) -> Tuple[str, ...]:
    pids = TOOL_PRODUCT_IDS.get(tool)
    return pids if pids else (tool,)


class _ProductRateLimiter:
    """相同 product_id 的线程安全频率限制器（默认 5 QPS，不同商品互不阻塞）。"""

    def __init__(self, qps: Optional[float] = None, sleep_fn: Any = None) -> None:
        self._fixed_qps = qps
        self._sleep = sleep_fn or _RATE_LIMIT_SLEEP
        self._lock = threading.Lock()
        self._next_allowed: Dict[str, float] = {}

    def _qps(self) -> float:
        return _resolve_product_qps() if self._fixed_qps is None else self._fixed_qps

    def acquire(self, *product_ids: str) -> float:
        qps = self._qps()
        keys = tuple(dict.fromkeys(pid for pid in product_ids if pid))
        if qps <= 0 or not keys:
            return 0.0
        interval = 1.0 / qps
        with self._lock:
            now = time.monotonic()
            if len(self._next_allowed) > 1024:
                self._next_allowed = {k: v for k, v in self._next_allowed.items() if v > now}
            scheduled = max([now, *(self._next_allowed.get(k, now) for k in keys)])
            next_slot = scheduled + interval
            for k in keys:
                self._next_allowed[k] = next_slot
            wait = max(0.0, scheduled - now)
        if wait > 0:
            self._sleep(wait)
        return wait

    def reset(self, product_id: Optional[str] = None) -> None:
        with self._lock:
            if product_id is None:
                self._next_allowed.clear()
            else:
                self._next_allowed.pop(product_id, None)


_PRODUCT_RATE_LIMITER = _ProductRateLimiter()


class _PersistentMcpPool:
    """复用 MCP 会话的轻量连接池（单后台事件循环线程，进程退出自动关闭）。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._sessions: Dict[Tuple[Any, ...], Tuple[Any, contextlib.AsyncExitStack]] = {}
        self._key_locks: Dict[Tuple[Any, ...], asyncio.Lock] = {}

    def _ensure_loop(self) -> asyncio.AbstractEventLoop:
        with self._lock:
            if (
                self._loop is not None
                and not self._loop.is_closed()
                and self._thread is not None
                and self._thread.is_alive()
            ):
                return self._loop
            ready = threading.Event()
            holder: Dict[str, asyncio.AbstractEventLoop] = {}

            def _runner() -> None:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                holder["loop"] = loop
                ready.set()
                try:
                    loop.run_forever()
                finally:
                    try:
                        loop.close()
                    except Exception:
                        pass

            thread = threading.Thread(target=_runner, name="handaas-mcp-pool", daemon=True)
            thread.start()
            ready.wait(timeout=5.0)
            self._loop = holder["loop"]
            self._thread = thread
            return self._loop

    def _session_key(self, conn: Dict[str, Any], timeout: int) -> Tuple[Any, ...]:
        if conn["mode"] == "remote":
            return ("remote", conn["url"], conn.get("token", ""), int(timeout))
        return ("local", conn["server_path"], sys_exec())

    async def _open_session(self, conn: Dict[str, Any], timeout: int) -> Tuple[Any, contextlib.AsyncExitStack]:
        stack = contextlib.AsyncExitStack()
        try:
            if conn["mode"] == "remote":
                try:
                    import httpx
                    from mcp import ClientSession
                    from mcp.client.streamable_http import streamable_http_client
                except Exception as exc:  # pragma: no cover
                    raise ConfigError("调用 Remote MCP 需要 Python 包 mcp 和 httpx。请运行：pip install 'mcp>=1.6.0' httpx") from exc
                url = conn["url"]
                token = conn.get("token", "")
                headers, params = _remote_auth_options(url, token)
                http_client = await stack.enter_async_context(
                    _make_sse_safe_http_client(httpx, headers=headers, params=params, timeout=httpx.Timeout(timeout, read=max(timeout, 300)), follow_redirects=True)
                )
                streams = await stack.enter_async_context(streamable_http_client(url=url, http_client=http_client))
                read_stream, write_stream, *_ = streams
            else:
                try:
                    from mcp import ClientSession, StdioServerParameters
                    from mcp.client.stdio import stdio_client
                except Exception as exc:  # pragma: no cover
                    raise ConfigError("调用本地 MCP 需要 Python 包 mcp。请运行：pip install 'mcp>=1.6.0'") from exc
                server_path = conn["server_path"]
                server_cwd = str(pathlib.Path(server_path).resolve().parents[1])
                wrapper = str(pathlib.Path(__file__).resolve().parent / "mcp_server_wrapper.py")
                params = StdioServerParameters(command=sys_exec(), args=[wrapper, str(server_path)], env=local_stdio_env(), cwd=server_cwd)
                streams = await stack.enter_async_context(stdio_client(params))
                read_stream, write_stream, *_ = streams
            session = await stack.enter_async_context(ClientSession(read_stream, write_stream))
            await asyncio.wait_for(session.initialize(), timeout=timeout)
            return session, stack
        except BaseException as exc:
            try:
                await stack.aclose()
            except BaseException as close_exc:
                if isinstance(exc, asyncio.CancelledError) and not isinstance(close_exc, asyncio.CancelledError):
                    raise close_exc from None
            raise

    async def _get_session(self, key: Tuple[Any, ...], conn: Dict[str, Any], timeout: int) -> Any:
        entry = self._sessions.get(key)
        if entry is not None:
            return entry[0]
        lock = self._key_locks.setdefault(key, asyncio.Lock())
        async with lock:
            entry = self._sessions.get(key)
            if entry is not None:
                return entry[0]
            session, stack = await self._open_session(conn, timeout)
            self._sessions[key] = (session, stack)
            return session

    async def _evict(self, key: Tuple[Any, ...]) -> Optional[BaseException]:
        entry = self._sessions.pop(key, None)
        if entry is not None:
            try:
                await entry[1].aclose()
            except BaseException as close_exc:
                return close_exc
        return None

    async def _call_tool_async(
        self, key: Tuple[Any, ...], conn: Dict[str, Any], tool: str, arguments: Dict[str, Any], timeout: int
    ) -> Any:
        session = await self._get_session(key, conn, timeout)
        try:
            result = await asyncio.wait_for(session.call_tool(tool, arguments), timeout=timeout)
            return _extract_tool_result(result)
        except BaseException as exc:
            close_exc = await self._evict(key)
            if isinstance(exc, asyncio.CancelledError) and close_exc is not None and not isinstance(close_exc, asyncio.CancelledError):
                raise close_exc from None
            raise

    async def _list_tools_async(self, key: Tuple[Any, ...], conn: Dict[str, Any], timeout: int) -> Any:
        session = await self._get_session(key, conn, timeout)
        try:
            result = await asyncio.wait_for(session.list_tools(), timeout=timeout)
            return _plain(result)
        except BaseException as exc:
            close_exc = await self._evict(key)
            if isinstance(exc, asyncio.CancelledError) and close_exc is not None and not isinstance(close_exc, asyncio.CancelledError):
                raise close_exc from None
            raise

    def _submit(self, coro: Any, timeout: int) -> Any:
        loop = self._ensure_loop()
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        return future.result(timeout=max(int(timeout), 1) + 30)

    def call_tool(self, conn: Dict[str, Any], tool: str, arguments: Dict[str, Any], timeout: int) -> Any:
        key = self._session_key(conn, timeout)
        if conn["mode"] == "remote":
            with _private_remote(conn["url"], conn.get("token", "")):
                return self._submit(self._call_tool_async(key, conn, tool, arguments, timeout), timeout)
        return self._submit(self._call_tool_async(key, conn, tool, arguments, timeout), timeout)

    def list_tools(self, conn: Dict[str, Any], timeout: int) -> Any:
        key = self._session_key(conn, timeout)
        if conn["mode"] == "remote":
            with _private_remote(conn["url"], conn.get("token", "")):
                return self._submit(self._list_tools_async(key, conn, timeout), timeout)
        return self._submit(self._list_tools_async(key, conn, timeout), timeout)

    async def _close_all_async(self) -> None:
        items = list(self._sessions.items())
        self._sessions.clear()
        self._key_locks.clear()
        for _key, (_sess, stack) in items:
            try:
                await stack.aclose()
            except BaseException:
                pass

    def close(self) -> None:
        with self._lock:
            loop = self._loop
            thread = self._thread
            self._loop = None
            self._thread = None
        if loop is None or loop.is_closed():
            return
        try:
            fut = asyncio.run_coroutine_threadsafe(self._close_all_async(), loop)
            fut.result(timeout=3.0)
        except BaseException:
            pass
        try:
            loop.call_soon_threadsafe(loop.stop)
        except BaseException:
            pass
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)


_SESSION_POOL = _PersistentMcpPool()
_ORIG_REMOTE_CALL_TOOL = _remote_call_tool
_ORIG_LOCAL_CALL_TOOL = _local_call_tool
_ORIG_REMOTE_LIST_TOOLS = _remote_list_tools
_ORIG_LOCAL_LIST_TOOLS = _local_list_tools


def close_sessions() -> None:
    """Close any cached persistent MCP sessions."""
    _SESSION_POOL.close()


atexit.register(close_sessions)


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #

def _require_connection() -> Dict[str, Any]:
    conn = get_connection_config()
    if not conn:
        raise ConfigError(
            "未配置 MCP 连接。请设置 RECRUITMENT_MCP_URL="
            "https://mcp.handaas.com/recruiting/recruiting_bigdata 与 RECRUITMENT_MCP_TOKEN，"
            "或设置 HANDAAS_MCP_SERVER_ROOT 使用本地 stdio 连接。"
        )
    return conn


def list_tools(*, timeout: int = 60) -> Any:
    conn = _require_connection()
    if conn["mode"] == "remote":
        if _reuse_session_enabled() and _remote_list_tools is _ORIG_REMOTE_LIST_TOOLS:
            return _SESSION_POOL.list_tools(conn, timeout)
        return asyncio.run(_remote_list_tools(conn["url"], conn.get("token", ""), timeout))
    if _reuse_session_enabled() and _local_list_tools is _ORIG_LOCAL_LIST_TOOLS:
        return _SESSION_POOL.list_tools(conn, timeout)
    return asyncio.run(_local_list_tools(conn["server_path"], timeout))


def call_tool(tool: str, arguments: Dict[str, Any], *, timeout: int = 60) -> Any:
    conn = _require_connection()
    _PRODUCT_RATE_LIMITER.acquire(*_product_keys_for_tool(tool))
    if conn["mode"] == "remote":
        if _reuse_session_enabled() and _remote_call_tool is _ORIG_REMOTE_CALL_TOOL:
            return _SESSION_POOL.call_tool(conn, tool, arguments, timeout)
        return asyncio.run(_remote_call_tool(conn["url"], conn.get("token", ""), tool, arguments, timeout))
    if _reuse_session_enabled() and _local_call_tool is _ORIG_LOCAL_CALL_TOOL:
        return _SESSION_POOL.call_tool(conn, tool, arguments, timeout)
    return asyncio.run(_local_call_tool(conn["server_path"], tool, arguments, timeout))


def tool_names() -> list:
    payload = list_tools()
    out = []
    for item in _tools_to_list(payload):
        if isinstance(item, dict) and item.get("name"):
            out.append(str(item["name"]))
    return out


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def main() -> None:
    parser = argparse.ArgumentParser(description=f"Call the {MCP_SERVER_DIR} MCP service.")
    parser.add_argument("command", choices=["ping", "list-tools", "call-tool"])
    parser.add_argument("--tool", help="Tool name for call-tool.")
    parser.add_argument("--arguments-json", default="{}", help="Tool arguments JSON for call-tool.")
    parser.add_argument("--timeout", type=int, default=60)
    args = parser.parse_args()

    try:
        conn = _require_connection()
        if args.command == "ping":
            tools = list_tools(timeout=args.timeout)
            print_json({"ok": True, "tool_count": tool_count(tools), "mode": conn["mode"], "mcp": redact(conn)})
            return
        if args.command == "list-tools":
            print_json(list_tools(timeout=args.timeout))
            return
        if not args.tool:
            raise ConfigError("call-tool 需要 --tool")
        arguments = json.loads(args.arguments_json or "{}")
        if not isinstance(arguments, dict):
            raise ConfigError("--arguments-json 必须是 JSON object")
        print_json(call_tool(args.tool, arguments, timeout=args.timeout))
    except Exception as exc:
        print_json({"ok": False, "error": str(exc)})
        raise SystemExit(1)
    finally:
        close_sessions()


if __name__ == "__main__":
    main()
