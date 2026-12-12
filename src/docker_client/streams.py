"""Streams the Docker module hands out, which the caller reads and closes."""

from __future__ import annotations

import codecs
from collections.abc import Iterator


def close_if_closable(stream: object) -> None:
    """Close ``stream`` if it can be closed (holds a connection, say)."""
    close = getattr(stream, "close", None)
    if close is not None:
        close()


class LogStream:
    """A container's log as decoded text lines, without their line endings.

    Iterate it for the lines; a followed log keeps yielding until ``close``,
    which may be called from another thread and ends iteration cleanly. Use
    it as a context manager to close it when done. Reading raises
    RuntimeUnavailable if the connection drops.
    """

    def __init__(self, chunks: Iterator[bytes]):
        """``chunks``: raw log bytes, closable if they hold a connection.
        Reading them raises only the module's error kinds."""
        self._chunks = chunks
        self._closed = False
        self._lines = self._decode()

    def __iter__(self) -> LogStream:
        return self

    def __next__(self) -> str:
        if self._closed:
            raise StopIteration
        return next(self._lines)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        close_if_closable(self._chunks)

    def __enter__(self) -> LogStream:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _decode(self) -> Iterator[str]:
        # Incremental, so a character split across chunks decodes whole.
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        pending = ""
        while True:
            try:
                chunk = next(self._chunks)
            except StopIteration:
                break
            except Exception:
                # Closing a connection mid-read fails that read; that's the
                # stop the caller asked for, not an error.
                if self._closed:
                    return
                raise
            if self._closed:
                return
            pending += decoder.decode(chunk)
            *lines, pending = pending.split("\n")
            for line in lines:
                yield line.removesuffix("\r")
        pending += decoder.decode(b"", final=True)
        if pending:
            yield pending.removesuffix("\r")
