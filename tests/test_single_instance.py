"""A second DockPilot launch shows the first one instead of opening another.

Needs PyQt6, so CI (Qt-free) skips it; run it where PyQt6 is installed.
"""

import os
import socket
import uuid

import pytest

QtCore = pytest.importorskip("PyQt6.QtCore")
pytest.importorskip("PyQt6.QtNetwork")

from src.single_instance import activate_running_instance, listen_for_activation  # noqa: E402


@pytest.fixture
def app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])


@pytest.fixture
def name():
    return f"dockpilot-test-{uuid.uuid4().hex[:8]}"


def wait_until(app, condition, timeout_ms=2000):
    timer = QtCore.QElapsedTimer()
    timer.start()
    while not condition() and timer.elapsed() < timeout_ms:
        app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 50)
    return condition()


def test_a_first_launch_finds_no_running_instance(app, name):
    assert activate_running_instance(name) is False


def test_a_second_launch_asks_the_first_to_show_itself(app, name):
    shown = []
    server = listen_for_activation(lambda: shown.append(True), name=name)

    assert activate_running_instance(name) is True
    assert wait_until(app, lambda: shown)
    server.close()


def test_a_socket_left_by_a_crashed_instance_does_not_block_the_next_one(app, name):
    # A crash leaves the socket file behind with nothing listening on it.
    stale = socket.socket(socket.AF_UNIX)
    stale.bind(os.path.join(QtCore.QDir.tempPath(), name))
    stale.close()
    assert activate_running_instance(name) is False

    shown = []
    server = listen_for_activation(lambda: shown.append(True), name=name)

    assert server.isListening()
    assert activate_running_instance(name) is True
    assert wait_until(app, lambda: shown)
    server.close()
