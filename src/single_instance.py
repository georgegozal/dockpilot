"""One DockPilot GUI per user: a second launch brings the first one to the front.

The first instance listens on a local socket. A later launch connects to it,
asks it to show its window, and exits.
"""

from __future__ import annotations

import getpass
from collections.abc import Callable

from PyQt6.QtNetwork import QLocalServer, QLocalSocket

CONNECT_TIMEOUT_MS = 500
SHOW = b"show\n"


def server_name() -> str:
    return f"dockpilot-{getpass.getuser()}"


def activate_running_instance(name: str | None = None) -> bool:
    """Ask a running DockPilot to show its window. True if one answered."""
    socket = QLocalSocket()
    socket.connectToServer(name or server_name())
    if not socket.waitForConnected(CONNECT_TIMEOUT_MS):
        return False
    socket.write(SHOW)
    socket.waitForBytesWritten(CONNECT_TIMEOUT_MS)
    socket.disconnectFromServer()
    return True


def listen_for_activation(on_activate: Callable[[], None], parent=None,
                          name: str | None = None) -> QLocalServer:
    """Call ``on_activate`` whenever a later launch asks to be shown.

    Only call this after ``activate_running_instance`` found no one: listening
    replaces any socket file already there, such as one left by a crash.
    """
    name = name or server_name()
    server = QLocalServer(parent)
    # Only this user may connect. With a socket option set, Qt binds under a
    # temporary name and renames it into place, so a stale file doesn't block.
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(name)

    def on_connection():
        while server.hasPendingConnections():
            conn = server.nextPendingConnection()
            conn.readyRead.connect(lambda c=conn: _handle(c, on_activate))
            conn.disconnected.connect(conn.deleteLater)

    server.newConnection.connect(on_connection)
    return server


def _handle(conn: QLocalSocket, on_activate: Callable[[], None]) -> None:
    if conn.readAll().data().startswith(SHOW.strip()):
        on_activate()
