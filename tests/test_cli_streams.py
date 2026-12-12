"""CLI stats, logs and status, through the real Docker module on the fake adapter."""

import sys

import pytest

from tests.conftest import load_fixture

WEB = "dockpilot-fixture-web"
RECORDED_LOG = load_fixture("logs")["lines"]


def test_stats_prints_a_recorded_reading_with_compact_sizes(cli_adapter, run_cli):
    code, out, err = run_cli(["stats", "web"])

    assert (code, err) == (0, "")
    assert out.splitlines() == [
        f"Container:  {WEB}",
        "CPU:        0.0%",
        "Memory:     7.0MB / 15.4GB  (0.0%)",
        "Net I/O:    3.4KB rx / 126B tx",
        "Block I/O:  0B read / 8.0KB write",
    ]


def test_stats_of_a_stopped_container_is_refused(cli_adapter, run_cli):
    code, out, err = run_cli(["stats", "app"])

    assert (code, out) == (1, "")
    assert err == "dockpilot: container 'dockpilot-fixture-app-1' is not running.\n"


def test_logs_prints_the_last_lines(cli_adapter, run_cli):
    code, out, err = run_cli(["logs", "web", "--tail", "3"])

    assert (code, err) == (0, "")
    assert out.splitlines() == RECORDED_LOG[-3:]
    assert cli_adapter.log_requests[-1][1:] == (3, False, True)


def test_logs_without_timestamps_asks_docker_for_none(cli_adapter, run_cli):
    run_cli(["logs", "web", "--no-timestamps"])

    assert cli_adapter.log_requests[-1][1:] == (200, False, False)


def test_following_logs_stops_cleanly_on_ctrl_c(cli_adapter, run_cli):
    def interrupted():
        yield b"first\n"
        raise KeyboardInterrupt

    cli_adapter.log_chunks = interrupted()

    code, out, err = run_cli(["logs", "web", "-f"])

    assert (code, out, err) == (0, "first\n", "")
    assert cli_adapter.log_requests[-1][2] is True
    assert cli_adapter.open_streams == 0


def test_status_names_the_engine_version(cli_adapter, run_cli, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")

    assert run_cli(["status"]) == (0, "Docker daemon:  connected (Docker 29.10.2)\n", "")


def test_status_with_the_runtime_down_says_the_daemon_is_unreachable(
        cli_adapter, run_cli, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    cli_adapter.running = False

    assert run_cli(["status"]) == (0, "Docker daemon:  not reachable\n", "")


@pytest.mark.parametrize("command", ["logs", "stats"])
def test_the_runtime_down_is_reported_with_a_non_zero_exit(cli_adapter, run_cli, command):
    cli_adapter.running = False

    code, out, err = run_cli([command, "web"])

    assert (code, out) == (1, "")
    assert err.startswith("dockpilot: Runtime not running.")


def test_status_reports_a_refusal_as_a_failure_not_an_unreachable_daemon(
        cli_adapter, run_cli, monkeypatch):
    from src.docker_client import ActionFailed

    def refuse():
        raise ActionFailed("client version 1.99 is too new")

    monkeypatch.setattr(cli_adapter, "version", refuse)

    code, out, err = run_cli(["status"])

    assert (code, out) == (1, "")
    assert err == "dockpilot: action failed: client version 1.99 is too new\n"
