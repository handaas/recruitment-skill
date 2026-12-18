#!/usr/bin/env python3
"""Shared helpers for the trademark-skill.

These helpers purposefully mirror the conventions of the reference
industry-chain-processing skill: standard-library only, JSON output with
ensure_ascii=False, secret redaction, and no third-party deps in this file.
"""
from __future__ import annotations

import copy
import functools
import hashlib
import json
import os
import pathlib
import sys
import urllib.parse
from contextvars import ContextVar
from typing import Any, Callable, Dict, List, Optional

SKILL_DIR = pathlib.Path(__file__).resolve().parents[1]
EXAMPLE_CONFIG = SKILL_DIR / "assets" / "config.example.json"

# Domain constants — change per skill when copying this template.
DOMAIN = "recruitment"
DOMAIN_UPPER = "RECRUITMENT"
MCP_SERVER_DIR = "recruitment-mcp-server"
MCP_SERVER_NAME = "企业用人需求洞察"
REPORT_BANNER = "招聘大数据报告"
REPORT_TYPE = "recruitment_analysis"

SECRET_KEYWORDS = ("secret", "signature", "token", "api_key", "apikey", "password")


class ConfigError(RuntimeError):
    pass


class ApiError(RuntimeError):
    pass


class QualityGateError(RuntimeError):
    """Raised when quality gate check fails."""
    pass


def json_dumps(value: Any, *, pretty: bool = False) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        indent=2 if pretty else None,
        separators=None if pretty else (",", ":"),
    )


def print_json(value: Any) -> None:
    print(json_dumps(value, pretty=True))


def die(message: str, code: int = 1) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(code)


def load_json_file(path: pathlib.Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"配置文件不存在：{path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"配置文件不是合法 JSON：{path}: {exc}") from exc


def env(*names: str) -> Optional[str]:
    for name in names:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def is_placeholder(value: Any) -> bool:
    text = str(value or "").strip().lower()
    if not text:
        return True
    return (
        text.startswith("your_")
        or "your_" in text
        or "_for_" in text
        or "example.com" in text
        or "your token" in text
        or text in {"todo", "replace_me", "changeme", "xxx"}
    )


def redact_url(value: str) -> str:
    if not any(marker in value.lower() for marker in ("token=", "signature=", "secret_id=", "secret_key=")):
        return value
    try:
        parsed = urllib.parse.urlparse(value)
        query = []
        for key, item in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True):
            if key.lower() in {"token", "signature", "secret", "secret_id", "secret_key"}:
                query.append((key, "REDACTED"))
            else:
                query.append((key, item))
        return urllib.parse.urlunparse(parsed._replace(query=urllib.parse.urlencode(query)))
    except Exception:
        return value


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        out: Dict[str, Any] = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if any(token in lowered for token in SECRET_KEYWORDS):
                out[key] = "***REDACTED***"
            else:
                out[key] = redact(item)
        return out
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str):
        return redact_url(value)
    return value


def resolve_config_path(config_path: Optional[str] = None, *, allow_example: bool = False) -> Optional[pathlib.Path]:
    candidates = [
        config_path,
        os.environ.get(f"{DOMAIN_UPPER}_CONFIG"),
        os.environ.get("HANDAAS_SKILLS_CONFIG"),
    ]
    for candidate in candidates:
        if candidate and pathlib.Path(candidate).expanduser().exists():
            return pathlib.Path(candidate).expanduser().resolve()
    if allow_example and EXAMPLE_CONFIG.exists():
        return EXAMPLE_CONFIG.resolve()
    return None


def load_config(config_path: Optional[str] = None, *, allow_example: bool = False) -> Dict[str, Any]:
    path = resolve_config_path(config_path, allow_example=allow_example)
    if path is None:
        return {}
    data = load_json_file(path)
    if not isinstance(data, dict):
        raise ConfigError("配置文件顶层必须是 JSON object")
    return data


_PAID_CALL_STATE: ContextVar[Optional[Dict[str, Any]]] = ContextVar("paid_call_state", default=None)


def paid_call_scope(function: Callable[..., Dict[str, Any]]) -> Callable[..., Dict[str, Any]]:
    """Reuse identical paid requests within one report, never across independent reports."""
    @functools.wraps(function)
    def wrapped(*args: Any, **kwargs: Any) -> Dict[str, Any]:
        if _PAID_CALL_STATE.get() is not None:
            return function(*args, **kwargs)
        state: Dict[str, Any] = {"responses": {}, "executed_requests": 0, "reused_requests": 0}
        token = _PAID_CALL_STATE.set(state)
        try:
            report = function(*args, **kwargs)
            report.setdefault("data_source", {})["call_usage"] = {
                "executed_requests": state["executed_requests"],
                "reused_requests": state["reused_requests"],
                "scope": "current_report_only",
            }
            pending_tools = sorted({
                tool for (tool, _), response in state["responses"].items()
                if isinstance(response, dict) and response.get("code") == "BILLING_UNKNOWN"
            })
            if pending_tools:
                report["data_source"]["billing_status"] = "unconfirmed"
                report["data_source"]["billing_unconfirmed_tools"] = pending_tools
            return report
        finally:
            _PAID_CALL_STATE.reset(token)
    return wrapped


def call_tool_once(call: Callable[[str, Dict[str, Any]], Any], tool: str, arguments: Dict[str, Any]) -> Any:
    """Do not repay for the same tool and parameters; isolate reused mutable results."""
    state = _PAID_CALL_STATE.get()
    if state is None:
        result = call(tool, arguments)
        return billing_unconfirmed(result) or result
    key = (tool, json.dumps(arguments, sort_keys=True, ensure_ascii=False, separators=(",", ":")))
    if key in state["responses"]:
        state["reused_requests"] += 1
        return copy.deepcopy(state["responses"][key])
    state["executed_requests"] += 1
    try:
        result = call(tool, arguments)
    except Exception:
        state["responses"][key] = {"_error": "调用失败"}
        raise
    result = billing_unconfirmed(result) or result
    state["responses"][key] = copy.deepcopy(result)
    return result


def billing_unconfirmed(value: Any, _depth: int = 0) -> Optional[Dict[str, str]]:
    """Keep only the known billing status from supported result envelopes."""
    if _depth > 6 or not isinstance(value, dict):
        return None
    if value.get("code") == "BILLING_UNKNOWN":
        return {
            "code": "BILLING_UNKNOWN",
            "_error": "本次查询计费状态待确认，未重发。",
            "billing_status": "unconfirmed",
        }
    for key in ("structuredContent", "structured_content", "result", "data", "_raw"):
        pending = billing_unconfirmed(value.get(key), _depth + 1)
        if pending:
            return pending
    content = value.get("content")
    if isinstance(content, list):
        for item in content:
            if not isinstance(item, dict) or item.get("type") != "text":
                continue
            raw = item.get("text")
            if isinstance(raw, str) and "BILLING_UNKNOWN" in raw and raw.lstrip().startswith("{"):
                try:
                    decoded = json.loads(raw)
                except (ValueError, RecursionError):
                    continue
                pending = billing_unconfirmed(decoded, _depth + 1)
                if pending:
                    return pending
    return None


def _pagination_total(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float):
        return int(value) if value >= 0 and value.is_integer() else None
    if isinstance(value, str):
        digits = value.strip()
        if digits.isdecimal():
            significant = digits.lstrip("0") or "0"
            if len(significant) <= 30:
                return int(significant)
    return None


def adaptive_tail_pages() -> int:
    """Opt-in per collector. A user-provided page cap always takes precedence."""
    import os

    raw = os.environ.get("HANDAAS_TAIL_PAGES", "2").strip()
    if raw not in {str(value) for value in range(11)}:
        raise ValueError("补采页数必须为 0 到 10 的整数")
    return int(raw)


def _page_intervals(total_pages: int, budget: int):
    for i in range(budget):
        yield i * total_pages // budget + 1, (i + 1) * total_pages // budget


def large_page_plan(rows: List[Any], total_pages: int, budget: int) -> List[int]:
    """Opt in to one page per result-position interval, retaining the first page."""
    import os
    if (os.environ.get("HANDAAS_STRATIFIED_PAGES") != "1" or not rows
            or budget < 3 or total_pages < max(100, 3 * budget)):
        return []
    return [1 if start == 1 else (start + end) // 2
            for start, end in _page_intervals(total_pages, budget)]


def collect_detail_pages(
    call: Callable[[str, Dict[str, Any]], Any],
    tool: str,
    arguments: Dict[str, Any],
    *,
    get_rows: Callable[[Any], List[Any]],
    get_total: Callable[[Any], Any],
    is_error: Callable[[Any], bool],
    max_pages: Optional[int] = 1,
    tail_pages: int = 0,
    sample_size: Optional[int] = None,
    matches: Optional[Callable[[Any], bool]] = None,
    page_size: Optional[int] = None,
    continue_without_total: bool = False,
    page_plan: Optional[Callable[[List[Any], int, int], List[int]]] = None,
    position_window_rows: Optional[int] = None,
) -> Dict[str, Any]:
    """Calculate total-driven quantities within an explicit paid-page budget; default to one page."""
    size = page_size if page_size is not None else arguments.get("pageSize")
    if isinstance(size, bool) or not isinstance(size, int) or size < 1:
        raise ValueError("明细分页必须提供正整数 pageSize 或已确认的接口固定页大小")
    if max_pages is not None and (isinstance(max_pages, bool) or not isinstance(max_pages, int) or max_pages < 1):
        raise ValueError("max_pages 必须为正整数或 None")
    if sample_size is not None and (isinstance(sample_size, bool) or not isinstance(sample_size, int) or sample_size < 1):
        raise ValueError("sample_size 必须为正整数或 None")
    if type(tail_pages) is not int or not 0 <= tail_pages <= 10:
        raise ValueError("补采页数必须为 0 到 10 的整数")
    from contextlib import nullcontext
    import os

    if position_window_rows is not None and (type(position_window_rows) is not int or position_window_rows < size):
        raise ValueError("位置采样窗口至少包含一页")
    if os.environ.get("HANDAAS_STRATIFIED_PAGES") != "1":
        position_window_rows = None
    session: Any = nullcontext(None)
    if os.getenv("HANDAAS_CHECKPOINT_BATCH"):
        from pathlib import Path
        from page_checkpoint import checkpoint_source, open_page_checkpoint
        root = Path(__file__).absolute().parents[1]
        session = open_page_checkpoint(root, source=checkpoint_source(root, tool), tool=tool,
                                       arguments=arguments, page_size=size)
    with session as checkpoint:
        return _collect_pages(call, tool, arguments, get_rows, get_total, is_error, max_pages, tail_pages,
                              sample_size, matches, size, continue_without_total, page_plan, checkpoint, position_window_rows)


def _collect_pages(
    call: Callable, tool: str, arguments: Dict[str, Any], get_rows: Callable, get_total: Callable,
    is_error: Callable, max_pages: Optional[int], tail_pages: int, sample_size: Optional[int],
    matches: Optional[Callable], size: int, continue_without_total: bool, page_plan: Optional[Callable],
    checkpoint: Any, position_window_rows: Optional[int],
) -> Dict[str, Any]:
    # A domain callback may explicitly permit a filtered query. The generic plan cannot.
    if matches is not None and page_plan is large_page_plan:
        page_plan = None
    base_max_pages = max_pages
    checkpoint_pages: List[int] = []
    rows: List[Any] = []
    seen_pages: Dict[str, int] = {}
    first_payload: Any = None
    total = latest_total = None
    fetched = accepted = matched = pages = succeeded = 0
    reason = "max_pages"
    failed_page = repeated_from_page = None
    attempted_pages: List[int] = []
    sampled_pages: List[int] = []
    short_pages: List[int] = []
    missing_total_pages: List[int] = []
    planned_pages: List[int] = []
    strata: List[Dict[str, int]] = []
    seen_rows: set[str] = set()
    overlap_rows = within_page_duplicates = outside_window_rows = 0
    page_index = 1
    while max_pages is None or pages < max_pages:
        payload = checkpoint.load(page_index) if checkpoint is not None else None
        if payload is None and checkpoint is not None and checkpoint.billing_page is not None:
            reason, failed_page = "billing_unconfirmed", checkpoint.billing_page
            break
        if payload is None and checkpoint is not None and checkpoint.interrupted_page is not None:
            reason, failed_page = "checkpoint_interrupted", checkpoint.interrupted_page
            break
        attempted_pages.append(page_index)
        pages += 1
        writing = checkpoint is not None and payload is None
        if payload is not None:
            checkpoint_pages.append(page_index)
        else:
            if writing:
                checkpoint.begin(page_index)
            try:
                payload = call(tool, {**arguments, "pageIndex": page_index})
            except Exception:
                # A pending request cannot safely be replayed after a transport failure.
                reason, failed_page = "error", page_index
                break
        billing = billing_unconfirmed(payload)
        if billing:
            if writing:
                checkpoint.mark_billing(page_index)
            if first_payload is None:
                first_payload = billing
            reason, failed_page = "billing_unconfirmed", page_index
            break
        if first_payload is None:
            first_payload = payload
        if is_error(payload):
            if writing:
                checkpoint.finish(page_index)
            reason, failed_page = "error", page_index
            break
        page_rows = get_rows(payload)
        if (page_index == 1 and not page_rows and isinstance(payload, dict)
                and payload.get("query_empty") is True and get_total(payload) is None):
            if writing:
                checkpoint.save(page_index, {"resultList": [], "query_empty": True})
            reason = "confirmed_empty"
            succeeded += 1
            break
        fetched += len(page_rows)
        if len(page_rows) < size:
            short_pages.append(page_index)
        if strata:
            strata[pages - 1]["rows_fetched"] = len(page_rows)
        metadata = payload.get("meta") if isinstance(payload, dict) else None
        capped = isinstance(metadata, dict) and metadata.get("totalCapped") is True
        latest_total = None if capped else _pagination_total(get_total(payload))
        if latest_total is None:
            missing_total_pages.append(page_index)
        if total is None:
            total = latest_total
        elif latest_total is not None and latest_total != total:
            if checkpoint is not None:
                checkpoint.invalidate()
            reason = "total_changed"
            break
        if strata and (latest_total is None or len(page_rows) != size
                       or (isinstance(metadata, dict) and metadata.get("truncated"))):
            if checkpoint is not None:
                checkpoint.invalidate()
            reason = ("capped_total" if capped else "missing_total" if latest_total is None
                      else "empty_page" if not page_rows else "short_stratum")
            failed_page = page_index
            break
        if page_rows:
            # A changed row order is still the same page. Retain multiplicity.
            records = [json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":")) for row in page_rows]
            fingerprint = hashlib.sha256(json.dumps(sorted(records)).encode("utf-8")).hexdigest()
            if fingerprint in seen_pages:
                if checkpoint is not None:
                    checkpoint.invalidate()
                reason, repeated_from_page = "repeated_page", seen_pages[fingerprint]
                break
            seen_pages[fingerprint] = page_index
        if (pages == 1 and page_plan and max_pages and sample_size is None and len(page_rows) == size and total is not None
                and not (isinstance(metadata, dict) and metadata.get("truncated"))):
            total_pages = (total + size - 1) // size
            if position_window_rows:
                total_pages = min(total_pages, position_window_rows // size)
            if total_pages > max_pages:
                proposed = list(page_plan(page_rows, total_pages, max_pages))
                if (
                    len(proposed) == max_pages and proposed[0] == 1
                    and all(isinstance(page, int) and not isinstance(page, bool) for page in proposed)
                    and proposed == sorted(set(proposed)) and proposed[-1] <= total_pages
                    and proposed != list(range(1, max_pages + 1))
                ):
                    planned_pages = proposed
                    if proposed == large_page_plan(page_rows, total_pages, max_pages):
                        outside_window_rows = max(0, total - total_pages * size)
                        strata = [
                            {"start_page": start, "end_page": end, "selected_page": selected,
                             "population_rows": min(total, end * size) - (start - 1) * size,
                             "rows_fetched": len(page_rows) if selected == 1 else 0, "rows_accepted": 0}
                            for (start, end), selected in zip(_page_intervals(total_pages, max_pages), proposed)
                        ]
        if strata:
            # Preserve multiplicity within a source page for domain-specific cleaning.
            # A repeated position across pages is ambiguous, so reject the overlap and stop.
            within_page_duplicates += len(records) - len(set(records))
            distinct = []
            for row, key in zip(page_rows, records):
                if key in seen_rows:
                    overlap_rows += 1
                else:
                    distinct.append(row)
            seen_rows.update(records)
            page_rows = distinct
            strata[pages - 1]["rows_accepted"] = len(page_rows)
        if writing and not overlap_rows:
            if (latest_total is not None and accepted + len(page_rows) <= latest_total
                    and (len(page_rows) == size or accepted + len(page_rows) == latest_total)
                    and not missing_total_pages and not any(index < page_index for index in short_pages)):
                # Some services attach transport diagnostics to a business page.
                # Never persist these, and never lose a capped or truncated warning.
                snapshot = payload
                if isinstance(metadata, dict) and not metadata.get("truncated"):
                    snapshot = {key: value for key, value in payload.items() if key != "meta"}
                checkpoint.save(page_index, snapshot, total=latest_total)
            else:
                checkpoint.finish(page_index)
        accepted += len(page_rows)
        succeeded += 1
        if page_rows:
            sampled_pages.append(page_index)
        for row in page_rows:
            rows.append(row)
            if matches is None or matches(row):
                matched += 1
            if sample_size is not None and matched >= sample_size:
                break
        if overlap_rows:
            if checkpoint is not None:
                checkpoint.invalidate()
            reason = "duplicate_rows"
            break
        if capped:
            reason = "capped_total"
            break
        if total is not None and accepted > total:
            reason = "count_mismatch"
            break
        if sample_size is not None and matched >= sample_size:
            reason = "target_reached"
            break
        if latest_total is None:
            if not continue_without_total or max_pages is None:
                reason = "missing_total"
                break
            if len(page_rows) < size:
                reason = "missing_total_short_page"
                break
        if total is not None and accepted == total:
            reason = "missing_total" if missing_total_pages else "total_exhausted"
            break
        if not page_rows:
            reason = "empty_page"
            break
        # Extend only a stable, contiguous full prefix when the entire tail fits.
        # Page plans and explicit sample targets retain their original semantics.
        if (tail_pages and base_max_pages and pages == base_max_pages
                and not planned_pages and sample_size is None and matches is None
                and total is not None and not missing_total_pages and not short_pages
                and accepted == pages * size and total <= (pages + tail_pages) * size):
            max_pages = (total + size - 1) // size
        elif base_max_pages and pages > base_max_pages and len(page_rows) != size:
            reason = "short_tail_page"
            break
        if planned_pages and pages == len(planned_pages):
            reason = "stratified_budget"
            break
        page_index = planned_pages[pages] if planned_pages else page_index + 1
    complete = (not planned_pages and not missing_total_pages and total is not None
                and len(rows) == total and reason in ("total_exhausted", "target_reached"))
    stable = total is not None and reason not in ("total_changed", "count_mismatch")
    unfetched = max(total - accepted, 0) if total is not None and stable else None
    info = {
        "sample_size": sample_size, "page_size": size, "max_pages": max_pages,
        "call_budget": max_pages, "base_max_pages": base_max_pages,
        "tail_page_limit": tail_pages,
        "tail_pages_used": max(0, pages - base_max_pages) if base_max_pages else 0,
        "estimated_calls": min(max(1, (total + size - 1) // size), max_pages) if total is not None and max_pages is not None else None,
        "collection_mode": "sample" if sample_size is not None else "stratified_page_position" if planned_pages else "coverage",
        "upstream_total": total, "latest_total": latest_total,
        "total_pages": (total + size - 1) // size if total is not None else None,
        "pages_fetched": pages, "pages_succeeded": succeeded,
        "rows_fetched": fetched, "rows_accepted": accepted, "rows_scanned": len(rows),
        "sample_count": matched,
        "remaining_rows": max(total - len(rows), 0) if total is not None and stable else None,
        "unfetched_rows": unfetched,
        "remaining_pages": (unfetched + size - 1) // size if unfetched is not None else None,
        "source_exhausted": complete, "stop_reason": reason,
        "failed_page": failed_page, "repeated_from_page": repeated_from_page,
        "attempted_pages": attempted_pages, "sampled_pages": sampled_pages,
        "short_pages": short_pages, "missing_total_pages": missing_total_pages,
    }
    if strata:
        info.update(sampling_method="equal_page_intervals", page_strata=strata, outside_window_rows=outside_window_rows,
                    within_page_duplicates=within_page_duplicates, overlap_rows=overlap_rows)
    if reason == "confirmed_empty":
        info["query_empty"] = True
    if checkpoint is not None:
        info["checkpoint_pages"] = checkpoint_pages
        info["pages_requested"] = pages - len(checkpoint_pages)
    result = dict(first_payload) if isinstance(first_payload, dict) else {}
    # Preserve an unknown total without letting bools or fractions re-enter downstream models.
    if total is None:
        result.pop("total", None)
    if reason == "error" and not rows:
        result = {"_error": "明细接口调用失败"}
    if reason == "checkpoint_interrupted" and not rows:
        result = {"_error": "上次查询状态未知，已停止重复请求"}
    if reason == "billing_unconfirmed":
        info["billing_status"] = "unconfirmed"
        result["billing_status"] = "unconfirmed"
    result.update(resultList=rows, _pagination=info)
    if total is not None:
        result["total"] = total
    return result


def attach_pagination(report: Dict[str, Any], sources: Dict[str, Any]) -> Dict[str, Any]:
    """Expose per-interface totals and incomplete collection in every report format."""
    pagination = {label: payload["_pagination"] for label, payload in sources.items()
                  if isinstance(payload, dict) and isinstance(payload.get("_pagination"), dict)}
    if not pagination:
        return report
    source = report.setdefault("data_source", {})
    source["pagination"] = pagination
    if any(info.get("stop_reason") == "billing_unconfirmed" for info in pagination.values()):
        source["billing_status"] = "unconfirmed"
    disclosures = []
    for label, info in pagination.items():
        if info.get("query_empty") is True and info.get("stop_reason") == "confirmed_empty":
            disclosures.append(f"{label}：本次查询已确认查无记录，来源未另列总量。")
            continue
        total = info["upstream_total"]
        expected = info["total_pages"]
        disclosure = f"{label}：来源披露 {total} 条" if total is not None else f"{label}：来源未披露有效总量"
        if expected is not None:
            disclosure += f"，按单页 {info['page_size']} 条预计 {expected} 页"
        if info.get("checkpoint_pages"):
            disclosure += f"，本次请求 {info['pages_requested']} 页、复用 {len(info['checkpoint_pages'])} 页、取得 {info['rows_scanned']} 条"
        else:
            disclosure += f"，本次请求 {info.get('pages_requested', info['pages_fetched'])} 页、取得 {info['rows_scanned']} 条"
        if info.get("collection_mode") == "stratified_page_position" and info.get("sampled_pages"):
            disclosure += "，按源结果位置取样，采用第 " + "、".join(map(str, info["sampled_pages"])) + " 页"
        if info["remaining_rows"] is not None:
            disclosure += f"，未纳入 {info['remaining_rows']} 条"
        if info["stop_reason"] == "total_changed":
            disclosure += f"；分页期间总量变为 {info['latest_total']} 条，仅保留变动前取得的样本。"
        elif info["stop_reason"] == "checkpoint_interrupted":
            disclosure += "；上次查询中断，已保留此前取得的记录，未重复请求。"
        elif info["stop_reason"] == "billing_unconfirmed":
            disclosure += "；本次查询计费状态待确认，已停止后续分页。"
        elif info["source_exhausted"]:
            disclosure += "；已取得该条件下披露的全部记录。"
        else:
            reason = {
                "max_pages": "已达本次采集页数上限", "stratified_budget": "按分层样本解读",
                "repeated_page": "已剔除重复页并停止采集", "target_reached": "已达到本次样本量",
                "error": "查询中断", "empty_page": "后续页未返回记录",
                "short_tail_page": "补采页记录数不足，已停止采集", "capped_total": "来源显示总量已达上限",
                "count_mismatch": "返回条数与披露总量不一致", "missing_total": "未取得可核对的总量",
            }.get(info["stop_reason"], "按本次取得的样本解读")
            disclosure += f"；{reason}。"
        disclosures.append(disclosure)
    text = "".join(disclosures)
    if any(not info["source_exhausted"] and not (info.get("query_empty") is True and info.get("stop_reason") == "confirmed_empty")
           for info in pagination.values()):
        for key in ("abstract", "summary"):
            report[key] = str(report.get(key) or "") + "明细采用已获取的样本，具体覆盖条数与统计口径详见「口径与边界」。"
    caliber = report.setdefault("caliber", {})
    caliber["limit"] = str(caliber.get("limit") or "") + text
    return report
