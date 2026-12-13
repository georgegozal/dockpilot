"""Display formatters shared by the GUI and the CLI."""

from src.docker_client import (
    PortMapping, PruneResult, format_ports, format_prune, format_size, short_image, split_tag,
)


def published(host_port, container_port=80, host_ip="0.0.0.0", protocol="tcp"):
    return PortMapping(container_port=container_port, protocol=protocol,
                       host_ip=host_ip, host_port=host_port)


def test_no_ports_format_as_empty():
    assert format_ports(()) == ""


def test_published_port_includes_the_host_ip():
    assert format_ports([published(8080)]) == "0.0.0.0:8080->80/tcp"


def test_localhost_binding_is_distinguishable_from_all_interfaces():
    assert format_ports([published(5432, 5432, host_ip="127.0.0.1")]) == "127.0.0.1:5432->5432/tcp"


def test_ipv6_host_ip_is_bracketed():
    assert format_ports([published(8080, host_ip="::")]) == "[::]:8080->80/tcp"


def test_unpublished_port_shows_only_the_container_side():
    assert format_ports([PortMapping(container_port=53, protocol="udp")]) == "53/udp"


def test_published_port_without_host_ip_shows_just_the_host_port():
    assert format_ports([published(8080, host_ip=None)]) == "8080->80/tcp"


def test_several_ports_are_joined():
    ports = [published(8080), PortMapping(container_port=443, protocol="tcp")]

    assert format_ports(ports) == "0.0.0.0:8080->80/tcp  443/tcp"


def test_more_than_three_ports_are_capped_with_an_ellipsis():
    ports = [published(8000 + i, 80 + i) for i in range(4)]

    assert format_ports(ports) == (
        "0.0.0.0:8000->80/tcp  0.0.0.0:8001->81/tcp  0.0.0.0:8002->82/tcp…"
    )


def test_exactly_three_ports_are_not_capped():
    ports = [published(8000 + i, 80 + i) for i in range(3)]

    assert not format_ports(ports).endswith("…")


def test_short_image_drops_registry_and_namespace():
    assert short_image("ghcr.io/org/app:1.0") == "app:1.0"


def test_short_image_keeps_a_plain_tag():
    assert short_image("nginx:latest") == "nginx:latest"


def test_short_image_keeps_a_registry_port_out_of_the_tag():
    assert short_image("localhost:5000/team/app") == "app"


def test_short_image_leaves_a_fallback_alone():
    assert short_image("<unknown>") == "<unknown>"
    assert short_image("6769dc3a703c") == "6769dc3a703c"


def test_sizes_under_a_kilobyte_are_whole_bytes():
    assert format_size(512) == "512B"
    assert format_size(0) == "0B"


def test_sizes_are_compact_with_one_decimal():
    assert format_size(2048) == "2.0KB"
    assert format_size(48216274) == "46.0MB"
    assert format_size(int(12.3 * 1024 ** 2)) == "12.3MB"
    assert format_size(3 * 1024 ** 3) == "3.0GB"


def test_huge_sizes_stop_at_petabytes():
    assert format_size(2 * 1024 ** 5) == "2.0PB"


def test_split_tag_separates_repository_and_tag():
    assert split_tag("nginx:1.27-alpine") == ("nginx", "1.27-alpine")


def test_split_tag_keeps_a_registry_port_in_the_repository():
    assert split_tag("localhost:5000/app:1.0") == ("localhost:5000/app", "1.0")
    assert split_tag("localhost:5000/app") == ("localhost:5000/app", "")


def test_format_prune_counts_what_was_removed_and_the_space_reclaimed():
    result = PruneResult(deleted=("a", "b"), space_reclaimed=12_900_000)
    assert format_prune("images", result) == "Pruned 2 images (12.3MB reclaimed)."
