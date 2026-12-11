# Phase 2: Explicit Host Binding & Opt-In LAN Access

## Overview

Bambuddy's container entrypoint (`Dockerfile`) binds `0.0.0.0:8000` by default, while the local Windows test launcher (`run-local.py`) pins `127.0.0.1:8000`. For the Print Workbench port, `backend.app.workbench_serve` provides a repo-native launcher with a **loopback-by-default** bind policy and an explicit opt-in gate for LAN exposure.

Run from the repository root:

```powershell
python -m backend.app.workbench_serve
```

## Configuration & Precedence

CLI flags take precedence over environment variables, which take precedence over safe defaults:

| Setting | CLI Flag | Environment Variable | Default |
| --- | --- | --- | --- |
| Bind host | `--host <addr>` | `WORKBENCH_HOST` | `127.0.0.1` |
| Bind port | `--port <port>` | `WORKBENCH_PORT` | `8000` |
| LAN opt-in | `--allow-lan` | `WORKBENCH_ALLOW_LAN=1` | disabled (`0`) |

Runtime data/log directories follow Bambuddy's existing environment variables (`DATA_DIR`, `LOG_DIR`, `DATABASE_URL`, `WORKBENCH_STUDIO_BIN`, `WORKBENCH_STUDIO_PROFILES`, `WORKBENCH_STORAGE_ROOTS`, `UVICORN_TIMEOUT_GRACEFUL_SHUTDOWN`).

## Enforcement Rules

Pure resolution lives in `backend.app.workbench_serve.resolve_bind(args, env) -> (host, port)` (unit-tested without opening sockets):

1. **Loopback default**: `127.0.0.1`, `127.x.x.x`, `localhost`, and IPv6 loopback (`::1`, `[::1]`) are permitted without opt-in. No DNS resolution is performed during policy evaluation.
2. **Non-loopback refusal**: `0.0.0.0`, `::`, LAN IPs (e.g. `192.168.x.x`, `10.x.x.x`), and any hostname other than `localhost` are refused with a clear stderr error and non-zero exit code (`2`) unless `--allow-lan` or `WORKBENCH_ALLOW_LAN=1` is explicitly supplied.
3. **Loud security warning**: When a non-loopback host is accepted with explicit opt-in, the launcher logs a `WARNING` (and prints to `stderr`) noting that Bambuddy authentication may be off and `/api/v1/workbench/studio/*` endpoints carry no extra network protection beyond Bambuddy's auth state.
4. **Port guardrails**:
   - Port `5000` is **always refused** (reserved for Printventory), even with `--allow-lan`.
   - Ports outside `1024-65535` are always refused.

## Local Loopback Verification

Verify on loopback using a scratch data/log directory and a free non-8000, non-5000 port (e.g. `8010`):

```powershell
$env:DATA_DIR = "C:\Workbench\phase2\lane-c-scratch\server\data"
$env:LOG_DIR  = "C:\Workbench\phase2\lane-c-scratch\server\logs"
$env:DATABASE_URL = "sqlite+aiosqlite:///C:/Workbench/phase2/lane-c-scratch/server/data/bambuddy.db"
$env:WORKBENCH_STUDIO_BIN = "C:\Program Files\Bambu Studio\bambu-studio.exe"
$env:WORKBENCH_STUDIO_PROFILES = "C:\Program Files\Bambu Studio\resources\profiles\BBL"
C:\Workbench\bambuddy\.venv\Scripts\python.exe -m backend.app.workbench_serve --host 127.0.0.1 --port 8010
```

Then verify:
- `GET http://127.0.0.1:8010/health` returns `200 OK`.
- `GET http://127.0.0.1:8010/api/v1/workbench/studio/status` returns `200 OK` with `found: true` and the detected Studio version.
- `Get-NetTCPConnection -LocalPort 8010 -State Listen` shows `LocalAddress = 127.0.0.1` only.

## Live LAN test - needs Amer's ok

> **Do not run automatically from agents.** Agents never bind `0.0.0.0` or a LAN IP and never modify Windows Firewall rules. Perform this manual check only after Amer approves live LAN testing.

- [ ] Confirm Bambuddy authentication status (enable Bambuddy auth first if testing on a shared Wi-Fi network, since `/api/v1/workbench/studio/*` has no extra protection when auth is off).
- [ ] Pick the workstation's specific LAN IPv4 address (e.g. from `ipconfig`) and a free non-5000 port (e.g. `8010` or `8080`; avoid `5000` Printventory and avoid colliding with any running `8000` instance).
- [ ] Start the launcher with explicit opt-in bound to that LAN IP (not `0.0.0.0` unless multi-interface binding is specifically wanted):
  ```powershell
  python -m backend.app.workbench_serve --host <LAN_IP> --port 8010 --allow-lan
  ```
- [ ] Confirm the loud LAN security warning appears on startup and `Get-NetTCPConnection -LocalPort 8010 -State Listen` shows the chosen `<LAN_IP>:8010` only.
- [ ] If Windows prompts for firewall access, decide explicitly on the workstation (no firewall changes have been made by agents, and do **not** run `printventory-firewall.ps1`).
- [ ] From an iPhone on the same Wi-Fi network, open `http://<LAN_IP>:8010/health` and `http://<LAN_IP>:8010/api/v1/workbench/studio/status` in Safari and confirm responses arrive cleanly.
- [ ] Stop the LAN-bound test server when done and return to default loopback (`127.0.0.1`) for normal local runs.
