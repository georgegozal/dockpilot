"""Container log streaming, through the Docker module's interface."""

import queue
import threading

import pytest

from src.docker_client import Docker, NotFound, RuntimeUnavailable
from tests.conftest import load_fixture
from tests.fake_docker import FakeRawAdapter

WEB_ID = "85d8abb928ade5b8b2a4f94f8065e9fb94607d1e64ab97be1be5e0f04ba0f266"
RECORDED = load_fixture("logs")["lines"]


@pytest.fixture
def adapter():
    return FakeRawAdapter()


@pytest.fixture
def docker(adapter):
    return Docker(None, adapter=adapter)


def test_recorded_logs_come_back_as_text_lines(docker):
    with docker.logs(WEB_ID) as lines:
        assert list(lines) == RECORDED


def test_tail_limits_the_lines_to_the_last_ones(docker):
    with docker.logs(WEB_ID, tail=2) as lines:
        assert list(lines) == RECORDED[-2:]


def test_logs_are_asked_for_with_or_without_timestamps(adapter, docker):
    with docker.logs(WEB_ID, tail=5, follow=True, timestamps=False) as lines:
        list(lines)

    assert adapter.log_requests == [(WEB_ID, 5, True, False)]


def test_lines_split_across_chunks_are_joined(adapter, docker):
    adapter.log_chunks = [b"first li", b"ne\nsecond line\nthi", b"rd line\n"]

    with docker.logs(WEB_ID) as lines:
        assert list(lines) == ["first line", "second line", "third line"]


def test_a_character_split_across_chunks_is_decoded_whole(adapter, docker):
    encoded = "café ✓\n".encode()
    adapter.log_chunks = [encoded[:4], encoded[4:8], encoded[8:]]

    with docker.logs(WEB_ID) as lines:
        assert list(lines) == ["café ✓"]


def test_bytes_that_are_not_utf8_are_replaced_not_fatal(adapter, docker):
    adapter.log_chunks = [b"bad \xff byte\n"]

    with docker.logs(WEB_ID) as lines:
        assert list(lines) == ["bad � byte"]


def test_a_last_line_without_a_newline_is_still_yielded(adapter, docker):
    adapter.log_chunks = [b"done\npartial"]

    with docker.logs(WEB_ID) as lines:
        assert list(lines) == ["done", "partial"]


def test_tty_carriage_returns_are_dropped(adapter, docker):
    adapter.log_chunks = [b"one\r\ntwo\r\n"]

    with docker.logs(WEB_ID) as lines:
        assert list(lines) == ["one", "two"]


def test_closing_a_followed_stream_from_another_thread_ends_it_cleanly(adapter, docker):
    chunks = queue.Queue()
    adapter.log_chunks = BlockingChunks(chunks)
    seen, errors = [], []
    stream = docker.logs(WEB_ID, follow=True)

    def follow():
        try:
            for line in stream:
                seen.append(line)
        except Exception as e:  # noqa: BLE001 - the test reports any error
            errors.append(e)

    reader = threading.Thread(target=follow)
    reader.start()
    chunks.put(b"started\n")
    while not seen:
        reader.join(0.01)

    stream.close()
    reader.join(2)

    assert not reader.is_alive()
    assert (seen, errors) == (["started"], [])
    assert adapter.log_chunks.closed


def test_closing_ends_iteration_and_releases_the_stream(adapter, docker):
    adapter.log_chunks = [b"one\n", b"two\n", b"three\n"]

    with docker.logs(WEB_ID) as lines:
        first = next(lines)
    assert first == "one"
    assert list(lines) == []
    assert adapter.open_streams == 0


def test_logs_of_an_unknown_container_is_not_found(docker):
    with pytest.raises(NotFound):
        docker.logs("nope")


def test_logs_with_the_runtime_down_raises_runtime_unavailable(adapter, docker):
    adapter.running = False

    with pytest.raises(RuntimeUnavailable):
        docker.logs(WEB_ID)


def test_the_connection_dropping_mid_stream_raises_runtime_unavailable(adapter, docker):
    adapter.log_chunks = DroppingChunks([b"one\n"])

    with docker.logs(WEB_ID) as lines:
        assert next(lines) == "one"
        with pytest.raises(RuntimeUnavailable):
            next(lines)


class BlockingChunks:
    """A followed log: each read waits for the next chunk until closed, and a
    read blocked when it's closed fails, as the SDK's stream does."""

    def __init__(self, chunks):
        self._chunks = chunks
        self.closed = False

    def __iter__(self):
        return self

    def __next__(self):
        chunk = self._chunks.get()
        if chunk is None:
            raise RuntimeUnavailable("connection closed")
        return chunk

    def close(self):
        self.closed = True
        self._chunks.put(None)


class DroppingChunks:
    def __init__(self, chunks):
        self._chunks = iter(chunks)

    def __iter__(self):
        return self

    def __next__(self):
        for chunk in self._chunks:
            return chunk
        raise RuntimeUnavailable("Connection broken")
