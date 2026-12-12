"""Record Docker API JSON from a live Runtime as test fixtures.

Run from the repo root against a running Runtime:

    python -m scripts.record_fixtures

It creates short-lived samples (removed afterwards): a running Standalone
container with a published port, and a Compose project with its own network,
a volume and two Services, one stopped. By default only those samples are
recorded, never this machine's own resources. It pulls a small image to capture a
pull-progress stream, blanks secrets and home paths, writes JSON files and
prints a summary to review before committing.
"""

import argparse
import json
import os
import re
import time
from pathlib import Path

ENV_PLACEHOLDER = "***"
HOME_PLACEHOLDER = "<home>"


def sanitize(data, home: str):
    """Return a copy of Docker API JSON that is safe to commit.

    Every environment-variable value becomes ``***`` and every path under
    ``home`` (in keys and values alike) is rewritten to ``<home>``. Labels and
    all other fields are kept.
    """
    home_re = re.compile(re.escape(home.rstrip("/")) + r"(?![\w.-])")

    def walk(node):
        if isinstance(node, dict):
            out = {}
            for key, value in node.items():
                if key == "Env" and isinstance(value, list):
                    out[walk(key)] = [_blank_env(item) for item in value]
                else:
                    out[walk(key)] = walk(value)
            return out
        if isinstance(node, list):
            return [walk(item) for item in node]
        if isinstance(node, str):
            return home_re.sub(HOME_PLACEHOLDER, node)
        return node

    return walk(data)


def user_home(environ) -> str:
    """The home folder to scrub: the invoking user's, even under sudo.

    Under sudo, HOME may point at /root while recorded paths (mounts, Compose
    working dirs) live under the real user's home.
    """
    sudo_user = environ.get("SUDO_USER")
    if sudo_user:
        return os.path.expanduser(f"~{sudo_user}")
    return environ["HOME"]


def _blank_env(item):
    name, sep, _ = str(item).partition("=")
    if not sep:
        return item  # pass-through entry ("TERM"): no value to blank
    return f"{name}={ENV_PLACEHOLDER}"


# ----------------------------------------------------------------------
# Recording (needs the docker SDK and a live Runtime; not run in CI)
# ----------------------------------------------------------------------

DEFAULT_OUT = "tests/fixtures/docker"
SAMPLE_LABEL = "dockpilot.fixture"
SAMPLE_NAME = "dockpilot-fixture-web"
SAMPLE_COMPOSE_PROJECT = "dockpilot-fixture"
SAMPLE_NETWORK = f"{SAMPLE_COMPOSE_PROJECT}_default"
SAMPLE_VOLUME = f"{SAMPLE_COMPOSE_PROJECT}_data"
SUSPECT_RE = re.compile(r"passw|secret|token|api[_-]?key|credential", re.I)


def record(api, sample_image: str, pull_image: str, host_port: int,
           include_host: bool = False) -> dict:
    """Return raw (unsanitized) fixture data keyed by output file stem.

    Temporary samples, all removed afterwards, make the set cover every case
    the tests need on any machine:

    - a running Standalone container with a published port;
    - a Compose project with its own network and two Services, one running
      and one stopped with a volume mounted.

    By default only those samples are recorded, so nothing from this machine
    (project names, command lines) ends up in the fixtures. ``include_host``
    also records the machine's own containers, images, volumes and networks.
    """
    pulled_sample_image = _ensure_image(api, sample_image)
    sample_filter = None if include_host else {"label": SAMPLE_LABEL}
    fixtures = {}
    containers_created = []
    network_created = volume_created = False
    try:
        api.create_volume(SAMPLE_VOLUME, labels=_compose_labels(volume="data"))
        volume_created = True
        api.create_network(SAMPLE_NETWORK, driver="bridge", labels=_compose_labels(network="default"))
        network_created = True

        web = api.create_container(
            sample_image,
            name=SAMPLE_NAME,
            ports=[80],
            host_config=api.create_host_config(port_bindings={80: host_port}),
            labels={SAMPLE_LABEL: "standalone"},
        )
        containers_created.append(web)
        app = _create_compose_container(api, sample_image, "app", mount_volume=True)
        containers_created.append(app)
        worker = _create_compose_container(api, sample_image, "worker")
        containers_created.append(worker)

        api.start(app)
        api.stop(app, timeout=5)  # leaves it "exited", like a stopped Service
        api.start(worker)
        api.start(web)
        time.sleep(2)  # let it log something and accumulate stats

        containers = api.containers(all=True, filters=sample_filter)
        fixtures["containers"] = containers
        fixtures["containers_inspect"] = [api.inspect_container(c["Id"]) for c in containers]
        images = api.images()
        if not include_host:
            used = {c["ImageID"] for c in containers}
            images = [i for i in images if i["Id"] in used]
        fixtures["images"] = images
        fixtures["volumes"] = api.volumes(filters=sample_filter)
        fixtures["networks"] = api.networks(filters=sample_filter)
        fixtures["stats"] = {
            "container": SAMPLE_NAME,
            "stats": api.stats(web, stream=False),
        }
        raw_logs = api.logs(web, tail=50, timestamps=True)
        fixtures["logs"] = {
            "container": SAMPLE_NAME,
            "lines": raw_logs.decode("utf-8", errors="replace").splitlines(),
        }
    finally:
        for container in containers_created:
            api.remove_container(container, force=True)
        if network_created:
            api.remove_network(SAMPLE_NETWORK)
        if volume_created:
            api.remove_volume(SAMPLE_VOLUME, force=True)
        if pulled_sample_image:
            api.remove_image(sample_image)

    fixtures["pull_progress"] = {"image": pull_image, "events": _record_pull(api, pull_image)}
    fixtures["version"] = api.version()
    return fixtures


def _compose_labels(**compose_fields) -> dict:
    """Labels Docker Compose puts on a project's resources, e.g. service="app"."""
    labels = {SAMPLE_LABEL: "compose", "com.docker.compose.project": SAMPLE_COMPOSE_PROJECT}
    labels.update({f"com.docker.compose.{k}": v for k, v in compose_fields.items()})
    return labels


def _create_compose_container(api, image: str, service: str, mount_volume: bool = False):
    labels = _compose_labels(service=service)
    labels.update({"com.docker.compose.container-number": "1",
                   "com.docker.compose.oneoff": "False"})
    binds = {SAMPLE_VOLUME: {"bind": "/data", "mode": "rw"}} if mount_volume else None
    return api.create_container(
        image,
        name=f"{SAMPLE_COMPOSE_PROJECT}-{service}-1",
        volumes=["/data"] if mount_volume else None,
        labels=labels,
        host_config=api.create_host_config(binds=binds, network_mode=SAMPLE_NETWORK),
        networking_config=api.create_networking_config(
            {SAMPLE_NETWORK: api.create_endpoint_config(aliases=[service])}
        ),
    )


def _split_ref(image: str):
    """Split "repo[:tag]" into (repo, tag), defaulting the tag to latest."""
    if ":" in image.split("/")[-1]:
        repo, _, tag = image.rpartition(":")
        return repo, tag
    return image, "latest"


def _ensure_image(api, image: str) -> bool:
    """Pull the image if missing (the low-level API does not pull on create).

    Returns whether it was pulled, so the caller can remove it again.
    """
    import docker.errors

    try:
        api.inspect_image(image)
        return False
    except docker.errors.ImageNotFound:
        repo, tag = _split_ref(image)
        print(f"Pulling {image} ...")
        for _ in api.pull(repo, tag=tag, stream=True, decode=True):
            pass
        return True


def _record_pull(api, image: str) -> list:
    """Pull an image not yet present, keep its progress events, then remove it.

    A pull of an image that is already present has no per-layer progress, so
    that case is refused rather than recording a useless sample.
    """
    import docker.errors

    try:
        api.inspect_image(image)
    except docker.errors.ImageNotFound:
        pass
    else:
        raise SystemExit(f"{image} is already present; pass --pull-image with an image you don't have.")
    repo, tag = _split_ref(image)
    events = list(api.pull(repo, tag=tag, stream=True, decode=True))
    api.remove_image(image)
    return events


def write_fixtures(fixtures: dict, out_dir) -> list:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for stem, data in fixtures.items():
        path = out / f"{stem}.json"
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        paths.append(path)
    return paths


def print_review(fixtures: dict, paths: list) -> None:
    print("\nRecorded fixtures:")
    for path in paths:
        print(f"  {path}  ({path.stat().st_size:,} bytes)")

    print("\nContainers:")
    for c in fixtures["containers"]:
        labels = c.get("Labels") or {}
        project = labels.get("com.docker.compose.project", "-")
        ports = ", ".join(
            f"{p.get('IP', '')}:{p['PublicPort']}->{p['PrivatePort']}/{p['Type']}"
            for p in c.get("Ports") or [] if p.get("PublicPort")
        ) or "-"
        name = (c.get("Names") or ["?"])[0].lstrip("/")
        print(f"  {name:<30} {c.get('State', '?'):<10} project={project:<20} ports={ports}")

    suspects = sorted(set(_find_suspects(fixtures)))
    print("\nStrings worth a second look (env values are already blanked):")
    for s in suspects or ["  (none)"]:
        print(f"  {s}")
    print("\nReview the files (e.g. `git diff tests/fixtures`) before committing.")


def _find_suspects(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _find_suspects(key)
            yield from _find_suspects(value)
    elif isinstance(node, list):
        for item in node:
            yield from _find_suspects(item)
    elif isinstance(node, str) and SUSPECT_RE.search(node) and not node.endswith("=" + ENV_PLACEHOLDER):
        yield node[:200]


def _connect(base_url):
    import docker

    if base_url is None:
        colima = os.path.expanduser("~/.colima/default/docker.sock")
        if os.path.exists(colima) and "DOCKER_HOST" not in os.environ:
            base_url = f"unix://{colima}"
    if base_url:
        return docker.APIClient(base_url=base_url)
    return docker.from_env().api


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", help="Docker socket, e.g. unix:///var/run/docker.sock "
                        "(default: Colima's socket if present, else the Docker environment)")
    parser.add_argument("--out", default=DEFAULT_OUT, help=f"output folder (default: {DEFAULT_OUT})")
    parser.add_argument("--sample-image", default="nginx:1.27-alpine",
                        help="image for the temporary running container with a published port")
    parser.add_argument("--host-port", type=int, default=8080,
                        help="host port published by the temporary container")
    parser.add_argument("--pull-image", default="hello-world:latest",
                        help="small image pulled to capture a pull-progress stream")
    parser.add_argument("--include-host", action="store_true",
                        help="also record this machine's own containers, images, volumes "
                        "and networks (never commit such a recording to a public repo)")
    args = parser.parse_args(argv)

    api = _connect(args.base_url)
    raw = record(api, args.sample_image, args.pull_image, args.host_port,
                 include_host=args.include_host)
    fixtures = sanitize(raw, user_home(os.environ))
    paths = write_fixtures(fixtures, args.out)
    print_review(fixtures, paths)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
