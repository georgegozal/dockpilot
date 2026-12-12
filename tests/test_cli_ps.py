"""`dockpilot ps`, through the real Docker module on the fake raw adapter."""

import pytest


def test_ps_all_lists_every_container_with_full_image_and_ports(cli_adapter, run_cli):
    code, out, err = run_cli(["ps", "-a"])

    assert (code, err) == (0, "")
    assert out.splitlines() == [
        "CONTAINER ID  NAME                        STATUS   IMAGE              PORTS",
        "f71b6f427e32  dockpilot-fixture-worker-1  running  nginx:1.27-alpine  80/tcp",
        "f31c350e3aee  dockpilot-fixture-app-1     exited   nginx:1.27-alpine",
        "85d8abb928ad  dockpilot-fixture-web       running  nginx:1.27-alpine  "
        "0.0.0.0:8080->80/tcp  [::]:8080->80/tcp",
    ]


def test_ps_shows_the_full_tag_not_the_short_form(cli_adapter, run_cli):
    for image in cli_adapter.image_list:
        image["RepoTags"] = ["ghcr.io/org/nginx:1.27-alpine"]

    _, out, _ = run_cli(["ps"])

    assert "ghcr.io/org/nginx:1.27-alpine" in out


def test_ps_lists_only_running_containers_by_default(cli_adapter, run_cli):
    code, out, _ = run_cli(["ps"])

    assert code == 0
    assert "dockpilot-fixture-web" in out
    assert "dockpilot-fixture-app-1" not in out


def test_ps_with_no_containers_says_so(cli_adapter, run_cli):
    cli_adapter.container_list.clear()

    code, out, _ = run_cli(["ps", "-a"])

    assert (code, out) == (0, "No containers.\n")


def test_ps_with_the_runtime_down_reports_it_and_exits_non_zero(cli_adapter, run_cli):
    cli_adapter.running = False

    code, out, err = run_cli(["ps", "-a"])

    assert code != 0
    assert out == ""
    assert err.startswith("dockpilot: Runtime not running.")


@pytest.mark.parametrize("platform, hint", [
    ("darwin", "colima start"),
    ("linux", "systemctl start docker"),
])
def test_runtime_down_hint_fits_the_platform(cli_adapter, monkeypatch, platform, hint, run_cli):
    cli_adapter.running = False
    monkeypatch.setattr("sys.platform", platform)

    _, _, err = run_cli(["ps"])

    assert hint in err


def test_runtime_down_hint_does_not_call_docker_a_service(cli_adapter, monkeypatch, run_cli):
    """GLOSSARY: a Service is a role within a Compose project, not dockerd."""
    cli_adapter.running = False
    monkeypatch.setattr("sys.platform", "linux")

    _, _, err = run_cli(["ps"])

    assert "service" not in err.lower()


def test_ps_reports_a_failed_listing_without_a_traceback(cli_adapter, run_cli):
    from src.docker_client import ActionFailed

    def refuse(all):
        raise ActionFailed("page not found")
    cli_adapter.containers = refuse

    code, out, err = run_cli(["ps"])

    assert (code, out, err) == (1, "", "dockpilot: action failed: page not found\n")
