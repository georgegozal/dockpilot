"""Container stats snapshots, through the Docker module's interface."""

import pytest

from src.docker_client import Docker, NotFound, RuntimeUnavailable, StatsSnapshot
from tests.fake_docker import FakeRawAdapter

APP_ID = "f31c350e3aeec4c419a0d41830eecdcf288d657bb50fc328b29c5ca5f7dd2052"
WEB_ID = "85d8abb928ade5b8b2a4f94f8065e9fb94607d1e64ab97be1be5e0f04ba0f266"


@pytest.fixture
def adapter():
    return FakeRawAdapter()


@pytest.fixture
def docker(adapter):
    return Docker(None, adapter=adapter)


def test_a_recorded_snapshot_gives_memory_network_and_block_io(docker):
    s = docker.stats(WEB_ID)

    assert isinstance(s, StatsSnapshot)
    assert s.memory_used == 7348224
    assert s.memory_limit == 16574320640
    assert s.memory_percent == pytest.approx(0.044335, abs=1e-6)
    assert (s.net_rx, s.net_tx) == (3498, 126)
    # cgroup v2 spells the ops in lower case.
    assert (s.block_read, s.block_write) == (0, 8192)


def test_an_idle_container_uses_no_cpu(docker):
    # The recording's two samples have the same total CPU usage.
    assert docker.stats(WEB_ID).cpu_percent == 0.0


def test_cpu_percent_is_the_containers_share_of_system_time_across_cpus(adapter, docker):
    # Over 8.02 s of system time the container used 0.401 s: 5% of one
    # CPU's share, on 8 CPUs, is 40%.
    adapter.stats_by_id[WEB_ID]["cpu_stats"]["cpu_usage"]["total_usage"] += 401_000_000

    assert docker.stats(WEB_ID).cpu_percent == pytest.approx(40.0)


def test_page_cache_does_not_count_as_used_memory(adapter, docker):
    memory = adapter.stats_by_id[WEB_ID]["memory_stats"]
    memory["usage"] = 300 * 1024 * 1024
    memory["limit"] = 1024 * 1024 * 1024
    memory["stats"]["cache"] = 44 * 1024 * 1024  # cgroup v1

    s = docker.stats(WEB_ID)

    assert s.memory_used == 256 * 1024 * 1024
    assert s.memory_percent == pytest.approx(25.0)


def test_traffic_on_every_interface_is_summed(adapter, docker):
    adapter.stats_by_id[WEB_ID]["networks"]["eth1"] = {"rx_bytes": 2, "tx_bytes": 74}

    s = docker.stats(WEB_ID)

    assert (s.net_rx, s.net_tx) == (3500, 200)


def test_v1_block_io_ops_are_counted_too(adapter, docker):
    adapter.stats_by_id[WEB_ID]["blkio_stats"]["io_service_bytes_recursive"] = [
        {"major": 8, "minor": 0, "op": "Read", "value": 4096},
        {"major": 8, "minor": 0, "op": "Write", "value": 1024},
        {"major": 8, "minor": 0, "op": "Total", "value": 5120},
        {"major": 8, "minor": 16, "op": "Read", "value": 4096},
    ]

    s = docker.stats(WEB_ID)

    assert (s.block_read, s.block_write) == (8192, 1024)


def test_a_stopped_container_reads_as_zero(docker):
    assert docker.stats(APP_ID) == StatsSnapshot(
        cpu_percent=0.0, memory_used=0, memory_limit=0, memory_percent=0.0,
        net_rx=0, net_tx=0, block_read=0, block_write=0)


def test_stats_of_an_unknown_container_is_not_found(docker):
    with pytest.raises(NotFound):
        docker.stats("nope")


def test_stats_with_the_runtime_down_raises_runtime_unavailable(adapter, docker):
    adapter.running = False

    with pytest.raises(RuntimeUnavailable):
        docker.stats(WEB_ID)


def test_a_reading_without_a_previous_sample_shows_no_cpu(adapter, docker):
    # Docker's first streamed reading has an empty precpu_stats: there is no
    # interval to measure yet, so no figure rather than an average since start.
    adapter.stats_by_id[WEB_ID]["precpu_stats"] = {"cpu_usage": {"total_usage": 0},
                                                   "throttling_data": {}}

    assert docker.stats(WEB_ID).cpu_percent == 0.0
