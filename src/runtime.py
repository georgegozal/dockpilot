"""Runtime code: finding the Runtime that provides the Docker daemon.

Qt-free, so both the CLI and the GUI can use it. Only Runtime code discovers,
starts or stops a Runtime; the Docker module just receives the socket address.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys


def colima_socket_path() -> str:
    return os.path.join(os.path.expanduser("~"), ".colima", "default", "docker.sock")


def socket_address(colima_expected: bool = False) -> str | None:
    """The Docker socket address to talk to.

    Colima's socket on macOS when present, or when ``colima_expected`` (the
    GUI starts Colima itself, so its socket appears later), unless
    ``DOCKER_HOST`` already says otherwise. ``None`` means the standard Docker
    environment (``DOCKER_HOST`` or the platform's default socket).
    """
    if sys.platform == "darwin" and "DOCKER_HOST" not in os.environ:
        sock = colima_socket_path()
        if colima_expected or os.path.exists(sock):
            return f"unix://{sock}"
    return None


def start_hint() -> str:
    """How to start this platform's Runtime, for "Runtime not running" messages."""
    if sys.platform == "darwin":
        return "Start Colima with: colima start  (or: dockpilot -d)"
    return "Start Docker, e.g.: sudo systemctl start docker"


def not_running_message() -> str:
    """What a GUI panel shows in its table area while the Runtime is down."""
    if sys.platform == "darwin":
        return "Runtime not running. Start it from Preferences or run `colima start`"
    return ("Runtime not running. Start the Docker service, "
            "e.g. `sudo systemctl start docker`")


def colima_bin() -> str | None:
    """Return full path to colima binary, or None if not installed."""
    p = shutil.which("colima")
    if p:
        return p
    for candidate in ("/opt/homebrew/bin/colima", "/usr/local/bin/colima"):
        if os.path.isfile(candidate):
            return candidate
    return None


def colima_installed() -> bool:
    return colima_bin() is not None


def colima_running() -> bool:
    """Return True if colima is currently running."""
    bin_ = colima_bin()
    if not bin_:
        return False
    try:
        r = subprocess.run([bin_, "status"], capture_output=True, timeout=8)
        return r.returncode == 0
    except Exception:
        return False
