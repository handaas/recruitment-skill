#!/usr/bin/env python3
"""Cross-MCP L4 probe for recruitment-skill (labor disputes & R&D patent alignment)."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import pathlib
import sys
from typing import Any, Dict, List, Optional

_SERVER_MAP = {
    "enterprise-risk": ("ENTERPRISE_RISK", "enterprise-risk-mcp-server"),
    "patent": ("PATENT", "patent-mcp-server"),
}


def _find_repo_root() -> Optional[pathlib.Path]:
    env_root = os.environ.get("HANDAAS_MCP_SERVER_ROOT")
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


def _get_connection(domain: str) -> Optional[Dict[str, str]]:
    prefix, server_dir = _SERVER_MAP[domain]
    url = os.environ.get(f"{prefix}_MCP_URL", "").strip()
    tok = os.environ.get(f"{prefix}_MCP_TOKEN", "").strip()
    if url:
        return {"mode": "remote", "url": url, "token": tok}
    repo_root = _find_repo_root()
    if repo_root:
        spath = repo_root / server_dir / "server" / "mcp_server.py"
        if spath.is_file():
            return {"mode": "local", "server_path": str(spath)}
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


async def _call_domain(domain: str, calls: List[tuple[str, str, Dict[str, Any]]]) -> Dict[str, Any]:
    conn = _get_connection(domain)
    if not conn:
        return {lbl: {"_error": "MCP未配置"} for lbl, _, _ in calls}
    from mcp.client.session import ClientSession
    out: Dict[str, Any] = {}
    async with contextlib.AsyncExitStack() as stack:
        if conn["mode"] == "remote":
            import httpx
            from mcp.client.streamable_http import streamable_http_client
            headers = {"Authorization": f"Bearer {conn['token']}"} if conn.get("token") else {}
            hc = await stack.enter_async_context(httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(45, read=90), follow_redirects=True))
            r, w, _ = await stack.enter_async_context(streamable_http_client(conn["url"], http_client=hc))
        else:
            from mcp.client.stdio import StdioServerParameters, stdio_client
            wrapper = pathlib.Path(__file__).resolve().parent.parent / "assets" / "mcp_server_wrapper.py"
            sp = pathlib.Path(conn["server_path"])
            args = [str(wrapper), str(sp)] if wrapper.is_file() else [str(sp), "stdio"]
            params = StdioServerParameters(command=_sys_exec(), args=args, cwd=str(sp.parent.parent))
            r, w = await stack.enter_async_context(stdio_client(params))
        sess = await stack.enter_async_context(ClientSession(r, w))
        await sess.initialize()
        for lbl, tool, targs in calls:
            try:
                res = await sess.call_tool(tool, targs)
                out[lbl] = _extract_result(res)
            except Exception:
                out[lbl] = {"_error": "调用失败"}
    return out


async def _probe_async(enterprise: str) -> Dict[str, Any]:
    risk_calls = [
        ("score", "enterprise_risk_insight_score", {"matchKeyword": enterprise, "keywordType": "name"}),
        ("litigation", "risk_insight_litigation_risk_profile", {"matchKeyword": enterprise, "keywordType": "name"}),
        ("hearings", "risk_insight_court_hearings", {"matchKeyword": enterprise, "keywordType": "name", "pageIndex": 1, "pageSize": 20}),
    ]
    pat_calls = [
        ("stats", "patent_bigdata_patent_stats", {"matchKeyword": enterprise, "keywordType": "name"}),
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
