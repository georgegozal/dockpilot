from __future__ import annotations

import threading

from PyQt6.QtCore import QThread, pyqtSignal

from src.docker_client import Docker, LogStream


class LogsWorker(QThread):
    """Follows a container's log, emitting each decoded line, until ``stop``."""

    new_line = pyqtSignal(str)
    error = pyqtSignal(str)

    def __init__(self, docker: Docker, container_id: str, tail: int = 500):
        super().__init__()
        self._docker = docker
        self._container_id = container_id
        self._tail = tail
        self._lock = threading.Lock()
        self._stopped = False
        self._lines: LogStream | None = None

    def run(self):
        try:
            lines = self._docker.logs(self._container_id, tail=self._tail,
                                      follow=True, timestamps=True)
            with self._lock:
                if self._stopped:
                    lines.close()
                    return
                self._lines = lines
            with lines:
                for line in lines:
                    self.new_line.emit(line)
        except Exception as e:
            if not self._stopped:
                self.error.emit(str(e))

    def stop(self):
        """Close the log stream, from any thread; ``run`` then returns."""
        with self._lock:
            self._stopped = True
            lines = self._lines
        if lines is not None:
            lines.close()
