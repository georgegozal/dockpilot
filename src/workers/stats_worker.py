from __future__ import annotations

import threading
import time

from PyQt6.QtCore import QThread, pyqtSignal

from src.docker_client import Docker

# Seconds between readings.
INTERVAL = 1.0


class StatsWorker(QThread):
    """Reads a container's stats about once every INTERVAL seconds and emits
    each StatsSnapshot, until ``stop``."""

    stats_updated = pyqtSignal(str, object)   # container_id, StatsSnapshot
    error = pyqtSignal(str, str)              # container_id, error message

    def __init__(self, docker: Docker, container_id: str):
        super().__init__()
        self._docker = docker
        self._container_id = container_id
        self._stopped = threading.Event()

    def run(self):
        try:
            while not self._stopped.is_set():
                started = time.monotonic()
                snapshot = self._docker.stats(self._container_id)
                if self._stopped.is_set():
                    break
                self.stats_updated.emit(self._container_id, snapshot)
                # Docker's reading already takes about a second; only wait
                # out what's left of the interval.
                self._stopped.wait(max(0.0, INTERVAL - (time.monotonic() - started)))
        except Exception as e:
            if not self._stopped.is_set():
                self.error.emit(self._container_id, str(e))

    def stop(self):
        self._stopped.set()
