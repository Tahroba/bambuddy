"""Unit tests for backend.app.workbench_serve (explicit host binding & LAN opt-in).

All tests exercise pure resolution and entrypoint wiring with a stubbed server
runner — no sockets are opened or bound.
"""

from __future__ import annotations

import logging

import pytest

from backend.app.workbench_serve import (
    BindConfigError,
    is_loopback_host,
    main,
    resolve_bind,
    resolve_bind_config,
)


@pytest.mark.unit
class TestResolveBindDefaultsAndPrecedence:
    def test_defaults_to_loopback_8000(self):
        assert resolve_bind([], {}) == ("127.0.0.1", 8000)

    def test_env_sets_host_and_port(self):
        env = {"WORKBENCH_HOST": "localhost", "WORKBENCH_PORT": "8010"}
        assert resolve_bind([], env) == ("localhost", 8010)

    def test_cli_flags_override_env(self):
        env = {"WORKBENCH_HOST": "localhost", "WORKBENCH_PORT": "8010"}
        assert resolve_bind(["--host", "127.0.0.1", "--port", "8020"], env) == (
            "127.0.0.1",
            8020,
        )

    def test_cli_allow_lan_overrides_unset_or_zero_env(self):
        env = {"WORKBENCH_HOST": "0.0.0.0", "WORKBENCH_ALLOW_LAN": "0"}
        assert resolve_bind(["--allow-lan"], env) == ("0.0.0.0", 8000)

    def test_env_allow_lan_permits_cli_lan_host(self):
        env = {"WORKBENCH_ALLOW_LAN": "1"}
        assert resolve_bind(["--host", "192.168.1.42", "--port", "8080"], env) == (
            "192.168.1.42",
            8080,
        )


@pytest.mark.unit
class TestResolveBindLoopbackAndIPv6:
    @pytest.mark.parametrize(
        "host,expected",
        [
            ("127.0.0.1", "127.0.0.1"),
            ("127.0.0.2", "127.0.0.2"),
            ("localhost", "localhost"),
            ("LOCALHOST", "LOCALHOST"),
            ("::1", "::1"),
            ("[::1]", "::1"),
        ],
    )
    def test_loopback_hosts_accepted_without_lan_opt_in(self, host, expected):
        assert is_loopback_host(host) is True
        assert resolve_bind(["--host", host], {}) == (expected, 8000)


@pytest.mark.unit
class TestResolveBindPortPolicy:
    def test_port_5000_always_rejected_via_flag(self):
        with pytest.raises(BindConfigError, match="5000"):
            resolve_bind(["--port", "5000"], {})

    def test_port_5000_always_rejected_via_env_even_with_allow_lan(self):
        env = {
            "WORKBENCH_HOST": "127.0.0.1",
            "WORKBENCH_PORT": "5000",
            "WORKBENCH_ALLOW_LAN": "1",
        }
        with pytest.raises(BindConfigError, match="5000"):
            resolve_bind(["--allow-lan"], env)

    @pytest.mark.parametrize("bad_port", ["0", "80", "443", "1023", "65536", "99999", "-1", "abc"])
    def test_out_of_range_or_invalid_ports_rejected(self, bad_port):
        with pytest.raises(BindConfigError):
            resolve_bind(["--port", bad_port], {})

    @pytest.mark.parametrize("good_port", ["1024", "8010", "65535"])
    def test_boundary_ports_accepted(self, good_port):
        assert resolve_bind(["--port", good_port], {}) == ("127.0.0.1", int(good_port))


@pytest.mark.unit
class TestResolveBindLanPolicy:
    @pytest.mark.parametrize(
        "host",
        [
            "0.0.0.0",
            "::",
            "[::]",
            "192.168.1.25",
            "10.0.0.5",
            "fe80::1",
            "my-workstation.local",
            "printer-host",
            "::ffff:0.0.0.0",
            "::ffff:192.168.1.1",
        ],
    )
    def test_non_loopback_rejected_without_opt_in(self, host):
        assert is_loopback_host(host) is False
        with pytest.raises(BindConfigError, match="non-loopback"):
            resolve_bind(["--host", host], {})

    def test_empty_host_rejected(self):
        with pytest.raises(BindConfigError, match="empty"):
            resolve_bind(["--host", "   "], {})

    @pytest.mark.parametrize(
        "host,expected",
        [
            ("0.0.0.0", "0.0.0.0"),
            ("::", "::"),
            ("192.168.1.25", "192.168.1.25"),
            ("my-workstation.local", "my-workstation.local"),
        ],
    )
    def test_non_loopback_accepted_with_flag_opt_in_resolution_only(self, host, expected):
        cfg = resolve_bind_config(["--host", host, "--port", "8080", "--allow-lan"], {})
        assert (cfg.host, cfg.port) == (expected, 8080)
        assert cfg.allow_lan is True
        assert cfg.is_loopback is False

    def test_non_loopback_accepted_with_env_opt_in_resolution_only(self):
        env = {
            "WORKBENCH_HOST": "192.168.1.25",
            "WORKBENCH_PORT": "8080",
            "WORKBENCH_ALLOW_LAN": "1",
        }
        assert resolve_bind([], env) == ("192.168.1.25", 8080)


@pytest.mark.unit
class TestMainEntrypointWithoutSockets:
    def test_main_refuses_port_5000_with_nonzero_exit(self, capsys):
        called = []
        rc = main(["--port", "5000"], {}, run_server=lambda *a, **kw: called.append((a, kw)))
        assert rc != 0
        assert not called
        assert "5000" in capsys.readouterr().err

    def test_main_refuses_lan_without_opt_in_with_nonzero_exit(self, capsys):
        called = []
        rc = main(["--host", "0.0.0.0"], {}, run_server=lambda *a, **kw: called.append((a, kw)))
        assert rc != 0
        assert not called
        assert "non-loopback" in capsys.readouterr().err

    def test_main_logs_loud_warning_when_lan_allowed(self, caplog, capsys):
        calls = []

        def fake_run(app_target, **kwargs):
            calls.append((app_target, kwargs))

        with caplog.at_level(logging.WARNING):
            rc = main(
                ["--host", "192.168.1.50", "--port", "8080", "--allow-lan"],
                {},
                run_server=fake_run,
            )

        assert rc == 0
        assert len(calls) == 1
        assert calls[0][0] == "backend.app.main:app"
        assert calls[0][1]["host"] == "192.168.1.50"
        assert calls[0][1]["port"] == 8080
        err = capsys.readouterr().err
        assert "auth" in err.lower()
        assert "studio" in err.lower()
        assert any("LAN BINDING ENABLED" in rec.message for rec in caplog.records)

    def test_main_loopback_emits_no_lan_warning(self, caplog, capsys):
        calls = []

        def fake_run(app_target, **kwargs):
            calls.append((app_target, kwargs))

        with caplog.at_level(logging.WARNING):
            rc = main(["--port", "8010"], {}, run_server=fake_run)

        assert rc == 0
        assert calls[0][1]["host"] == "127.0.0.1"
        assert calls[0][1]["port"] == 8010
        assert capsys.readouterr().err == ""
        assert not caplog.records
