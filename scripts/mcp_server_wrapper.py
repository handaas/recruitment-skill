#!/usr/bin/env python3
"""Launch a HandaaS MCP server over stdio without corrupting JSON-RPC.

Responsibilities:
1. Redirect builtins.print -> stderr during server execution, so the server's
   startup logs (e.g. "正在启动MCP服务...") don't corrupt the JSON-RPC stream
   on stdout. The MCP SDK writes JSON-RPC via os-level fd 1 (sys.stdout.buffer),
   which is unaffected by this print redirect.
2. Load a complete, matching INTEGRATOR_ID / SECRET_ID / SECRET_KEY bundle from
   the upstream MCP repository's .env files, never mixing credential fields.
3. Accept ``HANDAAS_UNIFIED_ENV`` as an explicit source, only when its ID matches
   the selected ``HANDAAS_INTEGRATOR_ID`` (or the repository default).
4. Run from the server root. No secrets are copied to disk, logged, or borrowed
   by default from projects outside the configured MCP repository.

Usage: python3 mcp_server_wrapper.py <server_path.py> [extra args]
"""
from __future__ import annotations

import builtins
import os
import re
import runpy
import sys
from io import StringIO
from pathlib import Path

from dotenv import dotenv_values


CREDENTIAL_KEYS = ("INTEGRATOR_ID", "SECRET_ID", "SECRET_KEY")
DEFAULT_INTEGRATOR_ID = "683e574805537ace146cc05e"


def local_stdio_env() -> dict[str, str]:
    """Pass only the local routing selectors; credentials come from a complete file."""
    fields = ("HANDAAS_INTEGRATOR_ID", "HANDAAS_UNIFIED_ENV", "HANDAAS_MCP_SERVER_ROOT")
    return {key: os.environ[key] for key in fields if key in os.environ}

def local_integrator_id() -> str:
    """Resolve the non-secret local routing ID without reading credentials."""
    value = os.environ.get("HANDAAS_INTEGRATOR_ID", DEFAULT_INTEGRATOR_ID).strip()
    if not re.fullmatch(r"[0-9a-fA-F]{24}", value):
        raise ValueError("HANDAAS_INTEGRATOR_ID 必须为24位十六进制 ID")
    return value


class CredentialConfigError(RuntimeError):
    """Raised when an explicit credential override is unsafe to use."""


def _is_placeholder(value: str) -> bool:
    text = value.strip().lower()
    return (
        not text
        or "your_" in text
        or "example" in text
        or bool(re.search(r"\$\{[^}]*\}|\$[a-z_]\w*", text))
        or text in {"todo", "xxx", "placeholder", "change_me", "changeme"}
    )


def _read_credentials(env_path: Path) -> dict[str, str]:
    """Read one indivisible bundle; parent environment cannot fill its fields."""
    try:
        contents = env_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise CredentialConfigError("无法读取") from exc

    parsed = dotenv_values(stream=StringIO(contents), interpolate=False)
    result = {
        key: str(parsed.get(key) or "").strip()
        for key in CREDENTIAL_KEYS
    }
    if any(_is_placeholder(result[key]) for key in CREDENTIAL_KEYS):
        raise CredentialConfigError("字段缺失、为空或仍为占位值")
    return result


def _load_local_credentials(server_path: Path) -> dict[str, str]:
    """Select exactly one complete bundle for the requested integrator."""
    integrator_id = local_integrator_id()
    explicit = os.environ.get("HANDAAS_UNIFIED_ENV", "").strip()
    if explicit:
        try:
            credentials = _read_credentials(Path(explicit).expanduser())
        except CredentialConfigError as exc:
            raise CredentialConfigError(f"HANDAAS_UNIFIED_ENV 无效：{exc}") from None
        if credentials["INTEGRATOR_ID"] != integrator_id:
            raise CredentialConfigError("HANDAAS_UNIFIED_ENV 的对接器 ID 与目标不一致")
        return credentials

    configured_root = os.environ.get("HANDAAS_MCP_SERVER_ROOT", "").strip()
    root = Path(configured_root).expanduser().resolve() if configured_root else _server_root(server_path).parent
    bundles: set[tuple[str, ...]] = set()
    for path in sorted(root.glob("*-mcp-server/.env")):
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
            continue
        try:
            credentials = _read_credentials(path)
        except CredentialConfigError:
            continue
        if credentials["INTEGRATOR_ID"] == integrator_id:
            bundle = tuple(credentials[key] for key in CREDENTIAL_KEYS)
            bundles.add(bundle)
    if not bundles:
        raise CredentialConfigError("未找到与目标对接器匹配的完整 MCP 凭证")
    if len(bundles) != 1:
        raise CredentialConfigError("目标对接器存在多组不同凭证，请显式指定 HANDAAS_UNIFIED_ENV")
    bundle = next(iter(bundles))
    return dict(zip(CREDENTIAL_KEYS, bundle))


def configure_local_credentials(server_path: Path) -> str:
    """Apply all three fields together inside the server process only."""
    credentials = _load_local_credentials(server_path)
    for key in CREDENTIAL_KEYS:
        os.environ.pop(key, None)
    os.environ.update(credentials)
    return credentials["INTEGRATOR_ID"]


def _server_root(server_path: Path) -> Path:
    """Return the project root for ``<root>/server/mcp_server.py`` layouts."""
    parent = server_path.parent
    return parent.parent if parent.name == "server" else parent


def main() -> None:
    if len(sys.argv) < 2:
        sys.stderr.write("usage: mcp_server_wrapper.py <server_path.py>\n")
        raise SystemExit(2)
    server_path = Path(sys.argv[1]).expanduser().resolve()
    extra = sys.argv[2:]

    try:
        local_integrator_id()
    except ValueError:
        sys.stderr.write("[wrapper] HANDAAS_INTEGRATOR_ID 格式无效，已停止启动\n")
        raise SystemExit(2) from None

    # The operator selected an integrator, not permission to mix it with a
    # different account's keys. Resolve and apply one complete matching bundle.
    try:
        configure_local_credentials(server_path)
    except CredentialConfigError as exc:
        sys.stderr.write(f"[wrapper] MCP 凭证配置无效（{exc}），已停止启动\n")
        raise SystemExit(2) from None

    # Redirect print -> stderr so startup logs don't corrupt JSON-RPC on stdout.
    real_print = builtins.print

    def quiet_print(*args, **kwargs):
        kwargs.setdefault("file", sys.stderr)
        return real_print(*args, **kwargs)

    builtins.print = quiet_print
    original_cwd = Path.cwd()
    original_argv = sys.argv
    try:
        os.chdir(_server_root(server_path))
        sys.argv = [str(server_path)] + extra
        runpy.run_path(str(server_path), run_name="__main__")
    finally:
        sys.argv = original_argv
        os.chdir(original_cwd)
        builtins.print = real_print


if __name__ == "__main__":
    main()
