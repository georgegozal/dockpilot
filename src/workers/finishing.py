"""Keeping stopped workers alive until their threads end."""

from __future__ import annotations

from PyQt6.QtCore import QThread

# Workers told to stop whose threads may still be running.
_finishing: set[QThread] = set()


def let_finish(worker: QThread) -> None:
    """Hold ``worker`` until its thread ends, so its owner can let go of it
    at once: a QThread collected while running aborts the app. Disconnect
    its signals first if nothing should hear from it any more."""
    _finishing.add(worker)
    worker.finished.connect(lambda: _finishing.discard(worker))
    if not worker.isRunning():  # ended before the connection was made
        _finishing.discard(worker)
