#!/usr/bin/env python3
"""Cross-MCP L4 probe for recruitment-skill (labor disputes & R&D patent alignment)."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import threading
import time
import pathlib
import sys
from typing import Any, Dict, List, Optional, Sequence

# 单 MCP 闭环配置：生产环境严格仅连接当前 Skill 专属 MCP 服务（recruitment-mcp-server）；
# 仅在研发测试阶段显式设置 HANDAAS_ALLOW_EXPERIMENTAL_CROSS_MCP=1 时才允许跨源实验探查。
OWN_ENV_PREFIX = 'RECRUITMENT'
OWN_SERVER_DIR = 'recruitment-mcp-server'
SINGLE_MCP_ONLY = True
OWN_ALLOWED_TOOLS = frozenset(['recruitment_business_scale', 'recruitment_court_hearings', 'recruitment_demand_analysis', 'recruitment_employer_profile', 'recruitment_enterprise_search', 'recruitment_job_search', 'recruitment_litigation_risk_profile', 'recruitment_patent_stats', 'recruitment_salary', 'recruitment_social_security_info', 'recruitment_trend'])
PRUNED_TOOLS = frozenset(['enterprise_risk_insight_score'])


def _allow_experimental_cross_mcp() -> bool:
    return os.environ.get("HANDAAS_ALLOW_EXPERIMENTAL_CROSS_MCP", "").strip().lower() in ("1", "true", "yes")


def _is_placeholder(value: str) -> bool:
    t = (value or "").strip().lower()
    return not t or "your_" in t or "example" in t or t in {"todo", "xxx"}


def _find_repo_root() -> Optional[pathlib.Path]:
    env_root = os.environ.get("HANDAAS_MCP_SERVER_ROOT", "").strip()
    if env_root:
        p = pathlib.Path(env_root).expanduser()
        if p.exists():
            return p
    here = pathlib.Path(__file__).resolve()
    for parent in here.parents:
        cand = parent / "handaas-mcp-server"
        if cand.is_dir():
            return cand
    return None


def _get_own_connection() -> Optional[Dict[str, str]]:
    url = os.environ.get(f"{OWN_ENV_PREFIX}_MCP_URL", "").strip() or os.environ.get("HANDAAS_MCP_URL", "").strip()
    if url and not _is_placeholder(url):
        tok = os.environ.get(f"{OWN_ENV_PREFIX}_MCP_TOKEN", "").strip()
        return {"mode": "remote", "url": url, "token": tok}
    repo_root = _find_repo_root()
    if repo_root:
        spath = repo_root / OWN_SERVER_DIR / "server" / "mcp_server.py"
        if spath.is_file():
            return {"mode": "local", "server_path": str(spath)}
    return None


def _get_experimental_connection(domain: str) -> Optional[Dict[str, str]]:
    if not _allow_experimental_cross_mcp():
        return None
    raw_map = os.environ.get("HANDAAS_EXPERIMENTAL_CROSS_SERVERS", "").strip()
    if not raw_map:
        return None
    try:
        mapping = json.loads(raw_map)
    except Exception:
        return None
    cfg = mapping.get(domain) if isinstance(mapping, dict) else None
    if isinstance(cfg, dict):
        url = str(cfg.get("url") or "").strip()
        if url and not _is_placeholder(url):
            return {"mode": "remote", "url": url, "token": str(cfg.get("token") or "").strip()}
        sdir = str(cfg.get("server_dir") or "").strip()
        repo_root = _find_repo_root()
        if sdir and repo_root:
            spath = repo_root / sdir / "server" / "mcp_server.py"
            if spath.is_file():
                return {"mode": "local", "server_path": str(spath)}
    return None


def _get_connection(domain: str = "own") -> Optional[Dict[str, str]]:
    if domain in ("", "own", OWN_SERVER_DIR):
        return _get_own_connection()
    return _get_experimental_connection(domain)


def _resolve_wrapper_path() -> Optional[pathlib.Path]:
    here = pathlib.Path(__file__).resolve()
    for base in (here.parents[1], here.parents[2] if len(here.parents) > 2 else here.parents[1]):
        cand = base / "assets" / "mcp_server_wrapper.py"
        if cand.is_file():
            return cand
    return None

def _sys_exec() -> str:
    py = os.environ.get("HANDAAS_MCP_PYTHON", "").strip()
    if py:
        return py
    repo_root = _find_repo_root()
    if repo_root:
        venv_py = repo_root / "mcp_env" / "bin" / "python"
        if venv_py.is_file():
            return str(venv_py)
    return sys.executable or "python3"


def _plain(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return _plain(obj.model_dump())
    if isinstance(obj, dict):
        return {k: _plain(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_plain(v) for v in obj]
    return obj


def _extract_result(res: Any) -> Any:
    raw = _plain(res)
    if isinstance(raw, dict):
        if raw.get("structuredContent") is not None:
            return raw["structuredContent"]
        for blk in raw.get("content") or []:
            if isinstance(blk, dict) and isinstance(blk.get("text"), str):
                txt = blk["text"].strip()
                try:
                    return json.loads(txt)
                except Exception:
                    return {"text": txt}
    return raw


def _as_res(raw: Any) -> Any:
    if isinstance(raw, dict) and isinstance(raw.get("result"), (dict, list)):
        return raw["result"]
    return raw


def _first_list(raw: Any) -> List[Any]:
    r = _as_res(raw)
    if isinstance(r, list):
        return r
    if isinstance(r, dict):
        for k in ("resultList", "list", "items", "records", "data"):
            if isinstance(r.get(k), list):
                return r[k]
    return []


DEFAULT_PRODUCT_QPS = 5.0

_TOOL_PRODUCT_IDS: Dict[str, tuple[str, ...]] = {
    "recruitment_patent_stats": ("66d5b7df537c3f61d646c230",),
    "recruitment_court_hearings": ("66a0e123bc2d198e864482c4",),
    "recruitment_litigation_risk_profile": ("66bb1aa834d3cd3e43928163",),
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


def _product_keys_for_tool(tool: str) -> tuple[str, ...]:
    return _TOOL_PRODUCT_IDS.get(tool) or (tool,)


class _AsyncProductRateLimiter:
    """相同 product_id 的异步频率限制器（默认 5 QPS，不同商品互不阻塞）。"""

    def __init__(self, qps: Optional[float] = None) -> None:
        self._fixed_qps = qps
        self._lock = threading.Lock()
        self._next_allowed: Dict[str, float] = {}

    def _qps(self) -> float:
        return _resolve_product_qps() if self._fixed_qps is None else self._fixed_qps

    def _reserve_wait(self, product_ids: Sequence[str]) -> float:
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
            return max(0.0, scheduled - now)

    async def acquire(self, *product_ids: str) -> float:
        wait = self._reserve_wait(product_ids)
        if wait > 0:
            await asyncio.sleep(wait)
        return wait

    def reset(self, product_id: Optional[str] = None) -> None:
        with self._lock:
            if product_id is None:
                self._next_allowed.clear()
            else:
                self._next_allowed.pop(product_id, None)


_PRODUCT_RATE_LIMITER = _AsyncProductRateLimiter()


async def _call_domain(domain: str, calls: List[tuple[str, str, Dict[str, Any]]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    own_calls: List[tuple[str, str, Dict[str, Any]]] = []
    exp_calls: List[tuple[str, str, Dict[str, Any]]] = []
    for lbl, tool, targs in calls:
        if tool in PRUNED_TOOLS:
            out[lbl] = {"_pruned": True, "_error": f"已剔除低价值冗余工具: {tool}"}
        elif tool in OWN_ALLOWED_TOOLS:
            own_calls.append((lbl, tool, targs))
        elif _allow_experimental_cross_mcp():
            exp_calls.append((lbl, tool, targs))
        else:
            out[lbl] = {"_error": f"单MCP闭环模式已禁止运行时跨源调用: {tool}"}

    async def _run_batch(target_domain: str, batch: List[tuple[str, str, Dict[str, Any]]]) -> None:
        if not batch:
            return
        conn = _get_connection(target_domain)
        if not conn:
            for lbl, _, _ in batch:
                out[lbl] = {"_error": f"{OWN_SERVER_DIR} MCP未配置"}
            return
        from mcp.client.session import ClientSession
        async with contextlib.AsyncExitStack() as stack:
            if conn["mode"] == "remote":
                import httpx
                from mcp.client.streamable_http import streamable_http_client
                headers = {"Authorization": f"Bearer {conn['token']}"} if conn.get("token") else {}
                hc = await stack.enter_async_context(
                    httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(45, read=90), follow_redirects=True)
                )
                r, w, _ = await stack.enter_async_context(streamable_http_client(conn["url"], http_client=hc))
            else:
                from mcp.client.stdio import StdioServerParameters, stdio_client
                wp = _resolve_wrapper_path()
                sp = pathlib.Path(conn["server_path"])
                args = [str(wp), str(sp)] if wp else [str(sp), "stdio"]
                params = StdioServerParameters(command=_sys_exec(), args=args, cwd=str(sp.parent.parent))
                r, w = await stack.enter_async_context(stdio_client(params))
            sess = await stack.enter_async_context(ClientSession(r, w))
            await sess.initialize()
            for lbl, tool, targs in batch:
                try:
                    await _PRODUCT_RATE_LIMITER.acquire(*_product_keys_for_tool(tool))
                    res = await sess.call_tool(tool, targs)
                    out[lbl] = _extract_result(res)
                except Exception:
                    out[lbl] = {"_error": "调用失败"}

    await _run_batch("own", own_calls)
    await _run_batch(domain, exp_calls)
    return out


async def _probe_async(enterprise: str) -> Dict[str, Any]:
    risk_calls = [
        ("score", "enterprise_risk_insight_score", {"matchKeyword": enterprise, "keywordType": "name"}),
        ("litigation", "recruitment_litigation_risk_profile", {"matchKeyword": enterprise, "keywordType": "name"}),
        ("hearings", "recruitment_court_hearings", {"matchKeyword": enterprise, "keywordType": "name", "pageIndex": 1, "pageSize": 20}),
    ]
    pat_calls = [
        ("stats", "recruitment_patent_stats", {"matchKeyword": enterprise, "keywordType": "name"}),
    ]
    r_res, p_res = await asyncio.gather(
        _call_domain("enterprise-risk", risk_calls),
        _call_domain("patent", pat_calls),
        return_exceptions=True,
    )
    r_res = r_res if isinstance(r_res, dict) else {}
    p_res = p_res if isinstance(p_res, dict) else {}

    hearings = _first_list(r_res.get("hearings"))
    labor_cases = [
        h for h in hearings
        if isinstance(h, dict) and any(k in str(h.get("caseReason") or h.get("caseType") or h.get("title") or "") for k in ("劳动", "劳务", "人事", "竞业", "追索劳动报酬"))
    ]
    sc = _as_res(r_res.get("score")) if isinstance(r_res.get("score"), dict) else {}
    lt = _as_res(r_res.get("litigation")) if isinstance(r_res.get("litigation"), dict) else {}
    lp = lt.get("profile") if isinstance(lt.get("profile"), dict) else (lt if isinstance(lt, dict) else {})

    ps = _as_res(p_res.get("stats")) if isinstance(p_res.get("stats"), dict) else {}
    pat_type_stat = ps.get("patentTypeStat") if isinstance(ps.get("patentTypeStat"), dict) else {}
    pat_total = int(ps.get("patentCount") or ps.get("total") or 0) if isinstance(ps, dict) else 0
    if pat_total == 0 and pat_type_stat:
        pat_total = sum(
            int(pat_type_stat.get(tk) or 0)
            for tk in ("inventionAppPatentCount", "inventionLicPatentCount", "utilityModelPatentCount", "appearanceDesignPatentCount")
            if str(pat_type_stat.get(tk) or "").isdigit()
        )
    inv_grant = int(ps.get("inventionLicPatentCount") or pat_type_stat.get("inventionLicPatentCount") or 0) if isinstance(ps, dict) else 0
    if inv_grant == 0:
        for item in (ps.get("patentTypeStatList") or ps.get("typeStat") or []) if isinstance(ps, dict) else []:
            if isinstance(item, dict) and "发明授权" in str(item.get("name") or item.get("type") or ""):
                try:
                    inv_grant = int(item.get("count") or item.get("value") or 0)
                except (TypeError, ValueError):
                    pass

    return {
        "probed": bool(hearings or sc or ps),
        "risk_score": str(sc.get("score") or "-"),
        "labor_dispute_samples": len(labor_cases),
        "hearing_samples": len(hearings),
        "executed_count": int(lp.get("enforcementTotal") or lp.get("executedCount") or 0),
        "patent_total": pat_total,
        "invention_grant_count": inv_grant,
    }


def probe_recruitment_cross(enterprise: str) -> Dict[str, Any]:
    if not enterprise or enterprise == "-":
        return {"probed": False}
    try:
        return asyncio.run(_probe_async(enterprise))
    except Exception:
        return {"probed": False}
