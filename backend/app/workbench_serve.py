"""Explicit host-binding launcher for Bambuddy + Print Workbench.

Runnable as ``python -m backend.app.workbench_serve``.

Defaults to loopback (``127.0.0.1:8000``). Binding any non-loopback host
(``0.0.0.0``, ``::``, a LAN IP, or any non-``localhost`` hostname) is refused
unless LAN access is explicitly opted in via ``--allow-lan`` or
``WORKBENCH_ALLOW_LAN=1``. Port ``5000`` is always refused (reserved for
Printventory), and ports outside ``1024-65535`` are refused.
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import ipaddress
import logging
import os
import sys

logger = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
FORBIDDEN_PORTS = frozenset({5000})
MIN_PORT = 1024
MAX_PORT = 65535
DEFAULT_GRACEFUL_SHUTDOWN_TIMEOUT = 5

LAN_OPT_IN_VALUES = frozenset({"1", "true", "yes"})


class BindConfigError(ValueError):
    """Raised when requested host/port binding violates safety policy."""


@dataclass(frozen=True)
class BindConfig:
    host: str
    port: int
    allow_lan: bool
    is_loopback: bool


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m backend.app.workbench_serve",
        description=(
            "Launch Bambuddy + Print Workbench via uvicorn with safe default "
            "loopback binding and explicit LAN opt-in."
        ),
    )
    parser.add_argument(
        "--host",
        default=None,
        help=f"Bind host address (overrides WORKBENCH_HOST; default: {DEFAULT_HOST}).",
    )
    parser.add_argument(
        "--port",
        default=None,
        help=(
            f"Bind TCP port in {MIN_PORT}-{MAX_PORT}, excluding 5000 "
            f"(overrides WORKBENCH_PORT; default: {DEFAULT_PORT})."
        ),
    )
    parser.add_argument(
        "--allow-lan",
        action="store_true",
        default=False,
        help=(
            "Explicitly allow binding to a non-loopback host (equivalent to "
            "WORKBENCH_ALLOW_LAN=1). Logs a loud security warning."
        ),
    )
    return parser


def _normalize_host(raw: str) -> str:
    host = raw.strip()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1].strip()
    return host


def is_loopback_host(host: str) -> bool:
    """Return True only for explicit loopback IP literals or 'localhost'.

    Pure and offline: never performs DNS resolution. Any non-loopback IP
    (including 0.0.0.0, ::, LAN IPs, IPv4-mapped IPv6 addresses) and any
    hostname other than 'localhost' returns False.
    """
    cleaned = _normalize_host(host)
    if not cleaned:
        return False
    if cleaned.lower() == "localhost":
        return True
    try:
        addr = ipaddress.ip_address(cleaned)
    except ValueError:
        return False
    return bool(addr.is_loopback)


def _env_allow_lan(env: Mapping[str, str]) -> bool:
    raw = env.get("WORKBENCH_ALLOW_LAN", "")
    return raw.strip().lower() in LAN_OPT_IN_VALUES


def _parse_port(raw: int | str) -> int:
    if isinstance(raw, bool):
        raise BindConfigError(f"Invalid port value: {raw!r}")
    if isinstance(raw, int):
        port = raw
    else:
        text = str(raw).strip()
        try:
            port = int(text, 10)
        except ValueError as exc:
            raise BindConfigError(f"Invalid port {raw!r}: must be an integer.") from exc

    if port in FORBIDDEN_PORTS:
        raise BindConfigError(
            f"Port {port} is reserved (Printventory) and is always refused."
        )
    if not (MIN_PORT <= port <= MAX_PORT):
        raise BindConfigError(
            f"Port {port} is outside the allowed range {MIN_PORT}-{MAX_PORT}."
        )
    return port


def resolve_bind_config(
    args: Sequence[str] | argparse.Namespace | None = None,
    env: Mapping[str, str] | None = None,
) -> BindConfig:
    """Pure resolver for bind host, port, and LAN opt-in policy.

    Precedence: CLI flags > WORKBENCH_* environment variables > safe defaults
    (127.0.0.1, 8000, LAN disallowed). Raises BindConfigError on violation.
    """
    env_map: Mapping[str, str] = {} if env is None else env
    if isinstance(args, argparse.Namespace):
        ns = args
    else:
        argv = [] if args is None else list(args)
        ns = build_parser().parse_args(argv)

    raw_host = ns.host if ns.host is not None else env_map.get("WORKBENCH_HOST")
    if raw_host is None:
        host = DEFAULT_HOST
    else:
        host = _normalize_host(raw_host)
        if not host:
            raise BindConfigError("Bind host must not be empty.")

    raw_port = ns.port if ns.port is not None else env_map.get("WORKBENCH_PORT")
    port = DEFAULT_PORT if raw_port is None else _parse_port(raw_port)

    allow_lan = bool(ns.allow_lan) or _env_allow_lan(env_map)
    loopback = is_loopback_host(host)

    if not loopback and not allow_lan:
        raise BindConfigError(
            f"Refusing to bind non-loopback host {host!r} without explicit LAN opt-in "
            "(pass --allow-lan or set WORKBENCH_ALLOW_LAN=1)."
        )

    return BindConfig(host=host, port=port, allow_lan=allow_lan, is_loopback=loopback)


def resolve_bind(
    args: Sequence[str] | argparse.Namespace | None = None,
    env: Mapping[str, str] | None = None,
) -> tuple[str, int]:
    """Pure function returning validated ``(host, port)`` without opening sockets."""
    cfg = resolve_bind_config(args=args, env=env)
    return cfg.host, cfg.port


def format_lan_warning(host: str, port: int) -> str:
    return (
        f"WARNING: LAN BINDING ENABLED on {host}:{port}. "
        "Bambuddy authentication may be OFF, and the Print Workbench Studio "
        "endpoints (/api/v1/workbench/studio/*) have NO extra protection beyond "
        "Bambuddy's auth state. Only bind to a trusted local network."
    )


def _graceful_shutdown_timeout(env: Mapping[str, str]) -> int:
    raw = env.get("UVICORN_TIMEOUT_GRACEFUL_SHUTDOWN")
    if not raw:
        return DEFAULT_GRACEFUL_SHUTDOWN_TIMEOUT
    try:
        val = int(raw.strip(), 10)
        return val if val >= 0 else DEFAULT_GRACEFUL_SHUTDOWN_TIMEOUT
    except ValueError:
        return DEFAULT_GRACEFUL_SHUTDOWN_TIMEOUT


def main(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
    *,
    run_server=None,
) -> int:
    """CLI entrypoint: validate bind settings, warn if LAN-exposed, and run uvicorn."""
    eff_argv = sys.argv[1:] if argv is None else list(argv)
    eff_env = os.environ if env is None else env

    try:
        cfg = resolve_bind_config(eff_argv, eff_env)
    except BindConfigError as exc:
        print(f"workbench_serve: error: {exc}", file=sys.stderr)
        return 2

    if not cfg.is_loopback:
        msg = format_lan_warning(cfg.host, cfg.port)
        logger.warning("%s", msg)
        print(msg, file=sys.stderr)

    timeout = _graceful_shutdown_timeout(eff_env)

    if run_server is None:
        import uvicorn

        uvicorn.run(
            "backend.app.main:app",
            host=cfg.host,
            port=cfg.port,
            loop="asyncio",
            timeout_graceful_shutdown=timeout,
        )
    else:
        run_server(
            "backend.app.main:app",
            host=cfg.host,
            port=cfg.port,
            loop="asyncio",
            timeout_graceful_shutdown=timeout,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
