"""Pull progress, through the Docker module's interface."""

import pytest

from src.docker_client import (
    ActionFailed,
    Docker,
    NotFound,
    PullProgress,
    RuntimeUnavailable,
    format_pull_progress,
)
from tests.fake_docker import FakeRawAdapter

LAYER = "4f55086f7dd0"


@pytest.fixture
def adapter():
    return FakeRawAdapter()


@pytest.fixture
def docker(adapter):
    return Docker(None, adapter=adapter)


def test_a_recorded_pull_yields_each_layers_status_and_progress(docker):
    events = list(docker.pull("hello-world"))

    assert events == [
        PullProgress("Pulling from library/hello-world", layer="latest"),
        PullProgress("Pulling fs layer", layer=LAYER),
        PullProgress("Downloading", layer=LAYER, current=2415, total=2415),
        PullProgress("Verifying Checksum", layer=LAYER),
        PullProgress("Download complete", layer=LAYER),
        PullProgress("Extracting", layer=LAYER, current=2415, total=2415),
        PullProgress("Extracting", layer=LAYER, current=2415, total=2415),
        PullProgress("Pull complete", layer=LAYER),
        PullProgress("Digest: sha256:8c1bdbe92e92a6c632bd8ece95b3547a40c7607df1e44fd91f649a030a4abdd1"),
        PullProgress("Status: Downloaded newer image for hello-world:latest"),
    ]


def test_the_pulled_image_is_listed_once_progress_is_consumed(docker):
    list(docker.pull("redis"))

    assert "redis:latest" in {t for i in docker.images() for t in i.tags}


def test_a_failure_docker_reports_mid_stream_raises_action_failed_after_earlier_events(
        adapter, docker):
    adapter.pull_error = "manifest for redis:nope not found: manifest unknown"
    seen = []

    with pytest.raises(ActionFailed, match="manifest unknown"):
        for event in docker.pull("redis:nope"):
            seen.append(event)

    assert seen == [PullProgress("Pulling from library/redis", layer="nope")]


def test_stopping_early_releases_the_pull_stream(adapter, docker):
    events = docker.pull("hello-world")
    next(events)

    events.close()

    assert adapter.open_streams == 0


def test_a_failed_pull_releases_its_stream(adapter, docker):
    adapter.pull_error = "manifest unknown"

    with pytest.raises(ActionFailed):
        list(docker.pull("redis:nope"))
    assert adapter.open_streams == 0


def test_pulling_an_unknown_repository_is_not_found(adapter, docker):
    adapter.action_errors["pull"] = NotFound("pull access denied for nope, repository does not exist")

    with pytest.raises(NotFound, match="repository does not exist"):
        list(docker.pull("nope"))


def test_pulling_with_the_runtime_down_raises_runtime_unavailable(adapter, docker):
    adapter.running = False

    with pytest.raises(RuntimeUnavailable):
        list(docker.pull("redis"))


# The pull dialog's lines, as it shows them today.

def test_a_layer_event_with_progress_shows_the_layer_and_megabytes():
    event = PullProgress("Downloading", layer=LAYER, current=3 * 1024 * 1024 // 2,
                         total=12 * 1024 * 1024)

    assert format_pull_progress(event) == f"[{LAYER}] Downloading  1.5/12.0 MB"


def test_a_layer_event_without_progress_shows_the_layer_and_status():
    assert format_pull_progress(PullProgress("Pull complete", layer=LAYER)) == \
        f"[{LAYER}] Pull complete"


def test_an_overall_event_shows_only_its_status():
    assert format_pull_progress(PullProgress("Status: Image is up to date for redis:latest")) == \
        "Status: Image is up to date for redis:latest"
