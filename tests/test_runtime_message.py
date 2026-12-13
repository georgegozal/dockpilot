"""The "Runtime not running" message every GUI panel shows in its table area."""

from src.runtime import not_running_message


def test_on_macos_it_suggests_preferences_or_colima_start(monkeypatch):
    monkeypatch.setattr("sys.platform", "darwin")

    assert not_running_message() == (
        "Runtime not running. Start it from Preferences or run `colima start`"
    )


def test_on_linux_it_suggests_starting_the_docker_service(monkeypatch):
    monkeypatch.setattr("sys.platform", "linux")

    assert not_running_message() == (
        "Runtime not running. Start the Docker service, "
        "e.g. `sudo systemctl start docker`"
    )
