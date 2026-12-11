"""Unit tests for backend.app.services.workbench_studio.studio discovery."""

from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest

from backend.app.services.workbench_studio import studio


@pytest.mark.unit
def test_parse_version_strips_leading_zeros():
    assert studio.parse_version("BambuStudio-02.09.02.62:") == "2.9.2.62"
    assert studio.parse_version("no banner here") is None


@pytest.mark.unit
def test_discover_windows_file_version_fallback(tmp_path, monkeypatch):
    fake_exe = tmp_path / "bambu-studio.exe"
    fake_exe.write_bytes(b"MZ-fake")

    seen_cmds = []

    def fake_run(cmd, capture_output, text, timeout, env):
        seen_cmds.append(cmd)
        if "--help" in cmd:
            assert "--datadir" in cmd
            assert "--outputdir" in cmd
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if cmd[0] == "powershell.exe":
            assert env["WORKBENCH_STUDIO_DISCOVERY_PATH"] == str(fake_exe.resolve())
            return SimpleNamespace(returncode=0, stdout="02.09.02.62\n", stderr="")
        raise AssertionError(f"unexpected cmd: {cmd}")

    monkeypatch.setattr(studio.os, "name", "nt")
    monkeypatch.setattr(studio.subprocess, "run", fake_run)

    result = studio.discover(explicit=str(fake_exe))
    assert result["found"] is True
    assert result["version"] == "2.9.2.62"
    assert result["version_source"] == "windows-file-version"
    assert result["error"] is None
    assert len(seen_cmds) == 2


@pytest.mark.unit
def test_discover_prefers_cli_banner_over_windows_fallback(tmp_path, monkeypatch):
    fake_exe = tmp_path / "bambu-studio.exe"
    fake_exe.write_bytes(b"MZ-fake")

    calls = []

    def fake_run(cmd, capture_output, text, timeout, env):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout="BambuStudio-02.09.02.65:\n", stderr="")

    monkeypatch.setattr(studio.os, "name", "nt")
    monkeypatch.setattr(studio.subprocess, "run", fake_run)

    result = studio.discover(explicit=str(fake_exe))
    assert result["found"] is True
    assert result["version"] == "2.9.2.65"
    assert result["version_source"] == "cli-help"
    assert result["error"] is None
    assert len(calls) == 1


@pytest.mark.unit
def test_discover_handles_subprocess_error(tmp_path, monkeypatch):
    fake_exe = tmp_path / "bambu-studio.exe"
    fake_exe.write_bytes(b"MZ-fake")

    def boom(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="bambu-studio", timeout=1)

    monkeypatch.setattr(studio.subprocess, "run", boom)

    result = studio.discover(explicit=str(fake_exe), timeout=1)
    assert result["found"] is True
    assert result["version"] is None
    assert "timed out" in result["error"]
