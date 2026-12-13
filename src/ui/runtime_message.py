"""GUI wording for a down Runtime. Qt-free, so it's tested without Qt."""

from __future__ import annotations

import sys


def not_running_message() -> str:
    """What a GUI panel shows in its table area while the Runtime is down."""
    if sys.platform == "darwin":
        return "Runtime not running. Start it from Preferences or run `colima start`"
    return ("Runtime not running. Start the Docker daemon, "
            "e.g. `sudo systemctl start docker`")
