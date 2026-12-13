"""Which socket the Docker module is handed."""

from src.runtime import colima_socket_path, socket_address


def _on_macos_without_colima_socket(monkeypatch, tmp_path):
    monkeypatch.setattr("sys.platform", "darwin")
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))  # no ~/.colima/default/docker.sock


def test_on_macos_a_stopped_colima_means_the_standard_environment(monkeypatch, tmp_path):
    _on_macos_without_colima_socket(monkeypatch, tmp_path)

    assert socket_address() is None


def test_on_macos_colima_about_to_start_means_its_socket(monkeypatch, tmp_path):
    """The GUI starts Colima itself, so it talks to Colima's socket even
    before the socket exists."""
    _on_macos_without_colima_socket(monkeypatch, tmp_path)

    assert socket_address(colima_expected=True) == f"unix://{colima_socket_path()}"


def test_docker_host_wins_over_colima(monkeypatch, tmp_path):
    _on_macos_without_colima_socket(monkeypatch, tmp_path)
    monkeypatch.setenv("DOCKER_HOST", "tcp://example:2375")

    assert socket_address(colima_expected=True) is None


def test_on_linux_colima_is_never_assumed(monkeypatch, tmp_path):
    _on_macos_without_colima_socket(monkeypatch, tmp_path)
    monkeypatch.setattr("sys.platform", "linux")

    assert socket_address(colima_expected=True) is None
