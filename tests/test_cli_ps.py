"""`dockpilot ps`, through the real Docker module on the fake raw adapter."""

import pytest

from src.cli.app import cli_main
from tests.fake_docker import FakeRawAdapter


@pytest.fixture
def adapter(monkeypatch):
    fake = FakeRawAdapter()
    monkeypatch.setattr("src.docker_client.client.SdkRawAdapter", lambda socket_address: fake)
    return fake


def run(argv, capsys):
    try:
        cli_main(argv)
        code = 0
    except SystemExit as e:
        code = e.code
    out, err = capsys.readouterr()
    return code, out, err


def test_ps_all_lists_every_container_with_full_image_and_ports(adapter, capsys):
    code, out, err = run(["ps", "-a"], capsys)

    assert (code, err) == (0, "")
    assert out.splitlines() == [
        "CONTAINER ID  NAME                        STATUS   IMAGE              PORTS",
        "f71b6f427e32  dockpilot-fixture-worker-1  running  nginx:1.27-alpine  80/tcp",
        "f31c350e3aee  dockpilot-fixture-app-1     exited   nginx:1.27-alpine",
        "85d8abb928ad  dockpilot-fixture-web       running  nginx:1.27-alpine  "
        "0.0.0.0:8080->80/tcp  [::]:8080->80/tcp",
    ]


def test_ps_shows_the_full_tag_not_the_short_form(adapter, capsys):
    for image in adapter.image_list:
        image["RepoTags"] = ["ghcr.io/org/nginx:1.27-alpine"]

    _, out, _ = run(["ps"], capsys)

    assert "ghcr.io/org/nginx:1.27-alpine" in out


def test_ps_lists_only_running_containers_by_default(adapter, capsys):
    code, out, _ = run(["ps"], capsys)

    assert code == 0
    assert "dockpilot-fixture-web" in out
    assert "dockpilot-fixture-app-1" not in out


def test_ps_with_no_containers_says_so(adapter, capsys):
    adapter.container_list.clear()

    code, out, _ = run(["ps", "-a"], capsys)

    assert (code, out) == (0, "No containers.\n")


def test_ps_with_the_runtime_down_reports_it_and_exits_non_zero(adapter, capsys):
    adapter.running = False

    code, out, err = run(["ps", "-a"], capsys)

    assert code != 0
    assert out == ""
    assert err.startswith("dockpilot: Runtime not running.")


@pytest.mark.parametrize("platform, hint", [
    ("darwin", "colima start"),
    ("linux", "systemctl start docker"),
])
def test_runtime_down_hint_fits_the_platform(adapter, capsys, monkeypatch, platform, hint):
    adapter.running = False
    monkeypatch.setattr("sys.platform", platform)

    _, _, err = run(["ps"], capsys)

    assert hint in err


def test_runtime_down_hint_does_not_call_docker_a_service(adapter, capsys, monkeypatch):
    """GLOSSARY: a Service is a role within a Compose project, not dockerd."""
    adapter.running = False
    monkeypatch.setattr("sys.platform", "linux")

    _, _, err = run(["ps"], capsys)

    assert "service" not in err.lower()
