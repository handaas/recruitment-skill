"""Opt-in storage for verified business pages within one observation batch."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from datetime import datetime, timedelta, timezone
import hashlib
from importlib import import_module
import json
import os
from pathlib import Path
import re
import stat
import time
from typing import Any, Iterator
import unicodedata
from urllib.parse import unquote
from uuid import uuid4

try:
    import fcntl
except ImportError:  # Platforms without advisory file locks cannot opt in.
    fcntl = None  # type: ignore[assignment]


BATCH_ENV = "HANDAAS_CHECKPOINT_BATCH"
DIRECTORY = ".page-checkpoints"
MAX_FILE_BYTES = 8 * 1024 * 1024
QUERY_LOCK_SECONDS = 15
_SHANGHAI = timezone(timedelta(hours=8))
_BATCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
_INTERNAL_KEYS = {
    "raw", "rawresponse", "rawrequest", "headers", "header", "request", "requestid", "traceid",
    "structuredcontent", "jsonrpc", "metadata", "meta", "pagination", "response", "statuscode",
    "authorization", "proxyauthorization", "cookie", "setcookie", "password", "credential",
    "credentials", "apikey", "secret", "secretid", "secretkey", "clientsecret", "accesskey",
    "accesskeyid", "accesskeysecret", "privatekey", "bearertoken", "token", "accesstoken",
    "refreshtoken", "idtoken", "sessiontoken", "signature", "sign", "oauthsignature",
    "xamzsignature", "xamzcredential", "xamzsecuritytoken", "xgoogsignature", "ossaccesskeyid",
}
_URL_CREDENTIAL = re.compile(
    r"https?://[^/\s?#]+@|(?:[?&#;\s]|^)(?:authorization|api[_-]?key|auth|access[_-]?token|"
    r"refresh[_-]?token|security[_-]?token|token|signature|sig|sign|secret(?:[_-]?(?:id|key))?|"
    r"x-(?:amz|goog)-(?:signature|credential|security-token)|ossaccesskeyid)\s*[:=]|"
    r"(?:^|\s)(?:Bearer|Basic)\s+[a-zA-Z0-9._~+/=-]{8,}",
    re.IGNORECASE,
)
_FUSION_TOOL_PREFIXES = {
    "enterprise": ("enterprise_",),
    "risk": ("risk_insight_", "enterprise_risk_"),
    "operation": ("operation_insight_",),
    "bidding": ("bid_bigdata_",),
    "patent": ("patent_",),
    "trademark": ("trademark_",),
    "recruitment": ("recruitment_",),
    "news": ("news_",),
    "channel": ("channel_insight_",),
    "factory": ("factory_insight_",),
    "qualification": ("qualification_",),
}


class CheckpointUnavailable(RuntimeError):
    """An enabled checkpoint cannot safely issue or reuse a page."""

    def __init__(self) -> None:
        super().__init__("采集断点状态不可用，已停止本批次后续请求。")


def _observation_day() -> str:
    return datetime.now(_SHANGHAI).date().isoformat()


def account_for_probe(current: dict, probe: dict) -> None:
    """Count pages fetched to choose the budget as requests of this run."""
    if "checkpoint_pages" not in current or not probe.get("pages_requested"):
        return
    fresh = set(probe["attempted_pages"]) - set(probe["checkpoint_pages"])
    current["checkpoint_pages"] = [p for p in current["checkpoint_pages"] if p not in fresh]
    current["pages_requested"] = current["pages_fetched"] - len(current["checkpoint_pages"])


def _encode(data: Any) -> bytes:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checkpoint_source(skill_dir: Path, tool: str) -> str:
    """Fingerprint this Skill's selected client route without exposing connection data."""
    scripts = (Path(skill_dir) / "scripts").resolve()
    fusion = (scripts / "multi_mcp_client.py").is_file()
    module_name = "multi_mcp_client" if fusion else "mcp_client"
    try:
        client = import_module(module_name)
        client_file = client.__file__
        if not client_file or Path(client_file).resolve() != scripts / (module_name + ".py"):
            raise CheckpointUnavailable()
        if fusion:
            matches = [
                domain for domain in client.SERVER_REGISTRY
                if tool in client.TOOL_PRODUCT_IDS and tool.startswith(_FUSION_TOOL_PREFIXES.get(domain, ()))
            ]
            # enterprise_risk_ is a distinct upstream route from enterprise_.
            if "risk" in matches and tool.startswith("enterprise_risk_"):
                matches = [domain for domain in matches if domain != "enterprise"]
            if len(matches) != 1:
                if any(client.get_connection(domain) for domain in client.SERVER_REGISTRY):
                    raise CheckpointUnavailable()
                return _digest(_encode([str(scripts), "offline", tool]))
            domain = matches[0]
            service = client.SERVER_REGISTRY[domain]
            connection = client.get_connection(domain)
        else:
            service = client.MCP_SERVER_DIR
            connection = client.get_connection_config()
        mode = connection.get("mode")
        if mode == "remote":
            identity = [connection["url"], connection.get("token", "")]
        elif mode == "local":
            identity = [connection["server_path"], os.getenv("HANDAAS_MCP_PYTHON", "")]
        elif not connection:
            mode, identity = "offline", [tool]
        else:
            raise CheckpointUnavailable()
        return _digest(_encode([str(scripts), service, mode, identity]))
    except CheckpointUnavailable:
        raise
    except Exception:
        raise CheckpointUnavailable() from None


def _page_number(value: Any) -> bool:
    return type(value) is int and 0 < value <= 1_000_000_000


def _total_number(value: Any) -> int | None:
    if type(value) is int and value >= 0:
        return value
    if type(value) is float and value >= 0 and value.is_integer():
        return int(value)
    if isinstance(value, str):
        value = value.strip()
        if len(value) <= 30 and value.isdecimal():
            return int(value)
    return None


def _safe_content(data: Any, depth: int = 0) -> bool:
    if depth > 20:
        return False
    if isinstance(data, dict):
        for key, value in data.items():
            if not isinstance(key, str):
                return False
            normalized = re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKC", key).lower())
            if normalized in _INTERNAL_KEYS or _URL_CREDENTIAL.search(key) or not _safe_content(value, depth + 1):
                return False
        return True
    if isinstance(data, list):
        return all(_safe_content(item, depth + 1) for item in data)
    if isinstance(data, str):
        return _URL_CREDENTIAL.search(unquote(unquote(data))) is None
    return data is None or type(data) in (int, bool, float)


def _business_page(payload: Any, total: Any, page_size: int, page: int) -> bool:
    # Only the sanitized, explicit empty marker is cacheable without a total.
    if (page == 1 and total is None and isinstance(payload, dict)
            and payload.get("query_empty") is True and payload == {"query_empty": True, "resultList": []}):
        return True
    if not isinstance(payload, dict) or _total_number(total) is None:
        return False
    if any(payload.get(key) not in (None, False, "") for key in ("isError", "is_error", "error", "_error")):
        return False
    if any(key in payload for key in ("content", "text", "jsonrpc", "_raw", "structuredContent", "structured_content")):
        return False
    if any(isinstance(payload.get(key), dict) for key in ("data", "result", "response")):
        return False
    direct_total = _total_number(payload.get("total"))
    if "total" in payload and (direct_total is None or direct_total != _total_number(total)):
        return False
    if payload.get("code") not in (None, 0, "0", 200, "200") or payload.get("success") is False:
        return False
    status = payload.get("status")
    if isinstance(status, str) and status.strip().lower() in {"error", "failed", "failure", "fail", "unconfirmed"}:
        return False
    status_number = _total_number(status)
    if status_number is not None and status_number >= 400:
        return False
    return any(isinstance(value, list) and len(value) <= page_size
               for value in payload.values()) and _safe_content(payload)


def _open_directory(parent: int, name: str, *, private: bool) -> int:
    try:
        os.mkdir(name, 0o700 if private else 0o755, dir_fd=parent)
        os.fsync(parent)
    except FileExistsError:
        pass
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    if private:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            os.close(fd)
            raise CheckpointUnavailable()
    return fd


def _require_private_file(info: os.stat_result) -> None:
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise CheckpointUnavailable()


class PageCheckpoint:
    def __init__(self, directory: int, query: str, page_size: int) -> None:
        self._directory = directory
        self._query = query
        self._page_size = page_size

    def _read(self, name: str) -> dict | None:
        try:
            try:
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=self._directory)
            except FileNotFoundError:
                return None
            with os.fdopen(fd, "rb") as stream:
                _require_private_file(os.fstat(stream.fileno()))
                contents = stream.read(MAX_FILE_BYTES + 1)
            if len(contents) > MAX_FILE_BYTES:
                raise CheckpointUnavailable()
            envelope = json.loads(contents)
            value = envelope["value"]
            if (envelope["hash"] != _digest(_encode(value)) or not isinstance(value, dict)
                    or value.get("query") != self._query or value.get("name") != name):
                raise CheckpointUnavailable()
            return value
        except (TypeError, ValueError, KeyError, OSError, RecursionError):
            raise CheckpointUnavailable() from None

    def _write(self, name: str, value: dict) -> None:
        temp = ".tmp-" + uuid4().hex
        try:
            try:
                _require_private_file(os.stat(name, dir_fd=self._directory, follow_symlinks=False))
            except FileNotFoundError:
                pass
            record = {**value, "query": self._query, "name": name}
            raw = _encode({"value": record, "hash": _digest(_encode(record))})
            if len(raw) > MAX_FILE_BYTES:
                raise CheckpointUnavailable()
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=self._directory)
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, name, src_dir_fd=self._directory, dst_dir_fd=self._directory)
            os.fsync(self._directory)
        except (TypeError, ValueError, OSError, RecursionError):
            raise CheckpointUnavailable() from None
        finally:
            try:
                os.unlink(temp, dir_fd=self._directory)
            except OSError:
                pass

    def _state(self) -> tuple[int | None, int | None, bool, list[int]]:
        record = self._read("state.json")
        if record is None:
            return None, None, False, []
        pending, billing, invalid = record.get("pending"), record.get("billing"), record.get("invalid")
        finished = record.get("finished")
        if ((pending is not None and not _page_number(pending)) or (billing is not None and not _page_number(billing))
                or type(invalid) is not bool or (pending is not None and billing is not None)
                or not isinstance(finished, list) or not all(_page_number(page) for page in finished)
                or len(set(finished)) != len(finished) or pending in finished or billing in finished):
            raise CheckpointUnavailable()
        return pending, billing, invalid, finished

    def _save_state(
        self, finished: list[int], *, pending: int | None = None, billing: int | None = None, invalid: bool = False,
    ) -> None:
        self._write("state.json", {"pending": pending, "billing": billing, "invalid": invalid, "finished": finished})

    def _page_file(self, page: int) -> str:
        if not _page_number(page):
            raise CheckpointUnavailable()
        return f"page-{page}.json"

    @property
    def billing_page(self) -> int | None:
        return self._state()[1]

    @property
    def interrupted_page(self) -> int | None:
        return self._state()[0]

    def load(self, page: int) -> dict | None:
        _, billing, invalid, finished = self._state()
        name = self._page_file(page)
        if invalid:
            raise CheckpointUnavailable()
        if billing is not None and page >= billing:
            return None
        record = self._read(name)
        if record is None:
            if page in finished:
                raise CheckpointUnavailable()
            return None
        if record.get("kind") == "unusable":
            return None
        payload = record.get("payload")
        if record.get("kind") == "page" and _business_page(payload, record.get("total"), self._page_size, page):
            return payload
        raise CheckpointUnavailable()

    def begin(self, page: int) -> None:
        """Persist the request intent before touching the upstream transport."""
        pending, billing, invalid, finished = self._state()
        name = self._page_file(page)
        if pending is not None or billing is not None or invalid or page in finished or self._read(name) is not None:
            raise CheckpointUnavailable()
        self._save_state(finished, pending=page)

    def _require_pending(self, page: int) -> tuple[str, list[int]]:
        pending, billing, invalid, finished = self._state()
        name = self._page_file(page)
        if pending != page or billing is not None or invalid:
            raise CheckpointUnavailable()
        return name, finished

    def finish(self, page: int) -> None:
        """Record an attempted page for which there is no reusable snapshot."""
        name, finished = self._require_pending(page)
        self._write(name, {"kind": "unusable"})
        self._save_state([*finished, page])

    def save(self, page: int, payload: dict, *, total: int | None = None) -> bool:
        """Store a page after caller-side validation of totals and continuity."""
        name, finished = self._require_pending(page)
        if total is None and isinstance(payload, dict):
            total = _total_number(payload.get("total"))
        if not _business_page(payload, total, self._page_size, page):
            self.finish(page)
            return False
        try:
            encoded = _encode(payload)
        except (TypeError, ValueError, RecursionError):
            self.finish(page)
            return False
        if len(encoded) > MAX_FILE_BYTES - 1024:
            self.finish(page)
            return False
        self._write(name, {"kind": "page", "payload": payload, "total": total})
        self._save_state([*finished, page])
        return True

    def mark_billing(self, page: int) -> None:
        _, finished = self._require_pending(page)
        self._save_state(finished, billing=page)

    def invalidate(self) -> None:
        """Reject stale data without removing a previously recorded billing hold."""
        _, billing, invalid, finished = self._state()
        if billing is None and not invalid:
            self._save_state(finished, invalid=True)


@contextmanager
def open_page_checkpoint(
    skill_dir: Path, *, source: str, tool: str, arguments: dict, page_size: int,
) -> Iterator[PageCheckpoint | None]:
    batch = os.getenv(BATCH_ENV)
    if batch is None or batch == "":
        yield None
        return
    if (fcntl is None or not _BATCH.fullmatch(batch) or not isinstance(source, str) or not source.strip()
            or not isinstance(tool, str) or not tool.strip() or not _page_number(page_size)
            or not isinstance(arguments, dict) or not _safe_content(arguments)):
        raise CheckpointUnavailable()
    with ExitStack() as stack:
        try:
            scope = {"version": 1, "batch": batch, "date": _observation_day(), "source": source, "tool": tool,
                     "filters": {k: v for k, v in arguments.items() if k != "pageIndex"}, "page_size": page_size}
            query = _digest(_encode(scope))
            skill_root = Path(skill_dir).absolute()
            if skill_root.resolve(strict=True) != skill_root:
                raise CheckpointUnavailable()
            root = os.open(skill_root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            stack.callback(os.close, root)
            output = _open_directory(root, "output", private=False)
            stack.callback(os.close, output)
            storage = _open_directory(output, DIRECTORY, private=True)
            stack.callback(os.close, storage)
            directory = _open_directory(storage, query, private=True)
            stack.callback(os.close, directory)
            lock = os.open(".lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=directory)
            stack.callback(os.close, lock)
            _require_private_file(os.fstat(lock))
            deadline = time.monotonic() + QUERY_LOCK_SECONDS
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise CheckpointUnavailable() from None
                    time.sleep(0.05)
            if os.stat(".lock", dir_fd=directory, follow_symlinks=False).st_ino != os.fstat(lock).st_ino:
                raise CheckpointUnavailable()
        except (OSError, TypeError, ValueError, RecursionError):
            raise CheckpointUnavailable() from None
        yield PageCheckpoint(directory, query, page_size)
