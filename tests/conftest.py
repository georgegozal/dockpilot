import json
from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "docker"


def load_fixture(name: str):
    """Load one recorded Docker API JSON fixture by file stem, e.g. "containers"."""
    return json.loads((FIXTURES_DIR / f"{name}.json").read_text())


@pytest.fixture
def docker_json():
    return load_fixture


@pytest.fixture
def cli_adapter(monkeypatch):
    """The fake raw adapter the real Docker module uses when the CLI runs."""
    from tests.fake_docker import FakeRawAdapter

    fake = FakeRawAdapter()
    monkeypatch.setattr("src.docker_client.client.SdkRawAdapter", lambda socket_address: fake)
    # The old wrapper would talk to whatever real daemon this machine runs.
    monkeypatch.setattr("src.cli.commands.DockerClient", _NoRealDocker)
    return fake


class _NoRealDocker:
    """Stands in for the old DockerClient as one that can't reach a daemon,
    so a CLI test can never touch the machine's real Docker."""

    is_connected = False

    def __getattr__(self, name):
        raise AssertionError(f"CLI test used the old DockerClient ({name})")


@pytest.fixture
def run_cli(capsys):
    """Run the CLI with ``argv``; returns (exit code, stdout, stderr)."""
    from src.cli.app import cli_main

    def run(argv):
        try:
            cli_main(argv)
            code = 0
        except SystemExit as e:
            code = e.code
        out, err = capsys.readouterr()
        return code, out, err

    return run
