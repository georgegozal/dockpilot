from __future__ import annotations

import threading

from PyQt6.QtCore import QThread, pyqtSignal

from src.docker_client import Docker


class PullWorker(QThread):
    """Pulls an image, emitting each PullProgress step as Docker reports it,
    until the pull ends or is cancelled."""

    progress = pyqtSignal(object)   # PullProgress
    pulled = pyqtSignal()
    error = pyqtSignal(str)

    def __init__(self, docker: Docker, reference: str):
        super().__init__()
        self._docker = docker
        self._reference = reference
        self._cancelled = threading.Event()

    def run(self):
        try:
            steps = self._docker.pull(self._reference)
            try:
                for step in steps:
                    if self._cancelled.is_set():
                        return
                    self.progress.emit(step)
            finally:
                steps.close()  # drops the connection when cancelled
            self.pulled.emit()
        except Exception as e:
            if not self._cancelled.is_set():
                self.error.emit(str(e))

    def cancel(self):
        """Stop at the pull's next step, from any thread."""
        self._cancelled.set()
