"""A raw adapter that serves recorded Docker API JSON instead of a daemon."""

import copy

from src.docker_client import ActionFailed, NotFound, RuntimeUnavailable
from src.docker_client.streams import close_if_closable
from tests.conftest import load_fixture


class FakeRawAdapter:
    """Answers like the Docker HTTP API would, from tests/fixtures/docker.

    ``running=False`` behaves like a Runtime whose daemon can't be reached.
    The fixture lists are public so a test can reshape the world, e.g. drop
    an image to make it unresolvable; ``intermediate_image_list`` is listed
    only with ``all``. Set ``images_error`` to make the image
    listing fail with that error. Put an error in ``action_errors`` under an
    action's name (e.g. "start") to make that action raise it. Set ``pull_error`` to make a pull fail
    mid-stream, the way Docker reports it. Names in ``volumes_in_use`` are
    volumes some container mounts; a network with ``Containers`` is in use
    (only inspect shows them, as with Docker). IDs in
    ``networks_removed_after_listing`` are listed but gone by inspect.
    ``prune_layer_ids`` are layers an image prune reports deleting too.
    """

    def __init__(self, running: bool = True):
        self.running = running
        self.container_list = copy.deepcopy(load_fixture("containers"))
        self.image_list = copy.deepcopy(load_fixture("images"))
        self.intermediate_image_list = []
        self.images_error = None
        self.inspect_list = copy.deepcopy(load_fixture("containers_inspect"))
        self.action_errors = {}
        self.prune_space_reclaimed = 0
        self.pull_error = None
        self.volume_list = copy.deepcopy(load_fixture("volumes"))["Volumes"]
        self.volumes_in_use = set()
        self.network_list = copy.deepcopy(load_fixture("networks"))
        self.networks_removed_after_listing = set()
        self.prune_layer_ids = []
        recorded_stats = load_fixture("stats")
        recorded_logs = load_fixture("logs")
        self.lines_by_id = {self._id_named(recorded_logs["container"]): recorded_logs["lines"]}
        self.log_chunks = None
        self.log_requests = []
        self.open_streams = 0
        self.stats_by_id = {self._id_named(recorded_stats["container"]):
                            copy.deepcopy(recorded_stats["stats"])}

    def _check(self):
        if not self.running:
            raise RuntimeUnavailable("Cannot connect to the Docker daemon")

    def version(self):
        self._check()
        return load_fixture("version")

    def containers(self, all: bool):
        self._check()
        if all:
            return copy.deepcopy(self.container_list)
        return [copy.deepcopy(c) for c in self.container_list if c["State"] == "running"]

    def images(self, all=False):
        self._check()
        if self.images_error is not None:
            raise self.images_error
        return copy.deepcopy(self.image_list + (self.intermediate_image_list if all else []))

    def inspect_container(self, container_id):
        """The recorded details, kept in step with what actions changed."""
        self._check()
        container = self._container(container_id)
        details = copy.deepcopy(self._details(container_id))
        details["Name"] = container["Names"][0]
        details["State"]["Status"] = container["State"]
        return details

    def start(self, container_id):
        self._act("start", container_id, state="running", status="Up Less than a second")

    def stop(self, container_id, timeout):
        self._act("stop", container_id, state="exited", status="Exited (0) Less than a second ago")

    def restart(self, container_id, timeout):
        self._act("restart", container_id, state="running", status="Up Less than a second")

    def pause(self, container_id):
        self._act("pause", container_id, state="paused", status="Up 1 minute (Paused)")

    def unpause(self, container_id):
        self._act("unpause", container_id, state="running", status="Up 1 minute")

    def remove(self, container_id, force):
        self._check()
        self._raise_injected("remove")
        container = self._container(container_id)
        if container["State"] in ("running", "paused") and not force:
            raise ActionFailed(
                f"cannot remove container \"{container['Names'][0]}\": container is running: "
                "stop the container before removing or force remove"
            )
        self.container_list.remove(container)

    def rename(self, container_id, name):
        self._check()
        self._raise_injected("rename")
        container = self._container(container_id)
        for other in self.container_list:
            if other is not container and other["Names"] == [f"/{name}"]:
                raise ActionFailed(
                    f'Conflict. The container name "/{name}" is already in use by container '
                    f'"{other["Id"]}". You have to remove (or rename) that container to be '
                    "able to reuse that name."
                )
        container["Names"] = [f"/{name}"]

    def update(self, container_id, body):
        self._check()
        self._raise_injected("update")
        self._container(container_id)
        host_config = self._details(container_id)["HostConfig"]
        policy = body.get("RestartPolicy")
        if policy is not None:
            if policy["Name"] not in ("no", "always", "unless-stopped", "on-failure"):
                raise ActionFailed(f"invalid restart policy '{policy['Name']}'")
            host_config["RestartPolicy"] = dict(policy)
        for key in ("Memory", "MemorySwap"):
            if key in body:
                host_config[key] = body[key]

    def prune_containers(self):
        self._check()
        self._raise_injected("prune")
        stopped = [c for c in self.container_list if c["State"] not in ("running", "paused")]
        for c in stopped:
            self.container_list.remove(c)
        # Docker answers null, not [], when nothing was deleted.
        return {
            "ContainersDeleted": [c["Id"] for c in stopped] or None,
            "SpaceReclaimed": self.prune_space_reclaimed if stopped else 0,
        }

    def logs(self, container_id, tail, follow, timestamps):
        """The recorded log, a line a chunk; any other container has none.
        A test can set ``log_chunks`` to any chunk iterable instead."""
        self._check()
        self._container(container_id)
        self.log_requests.append((container_id, tail, follow, timestamps))
        chunks = self.log_chunks
        if chunks is None:
            lines = self.lines_by_id.get(container_id, [])
            shown = lines if tail is None else lines[max(len(lines) - tail, 0):]
            chunks = [f"{line}\n".encode() for line in shown]
        return _FakeStream(self, chunks)

    def stats(self, container_id):
        """The recorded reading for the container it was recorded from; any
        other container reads as a stopped one does."""
        self._check()
        self._container(container_id)
        return copy.deepcopy(self.stats_by_id.get(container_id, _STOPPED_STATS))

    def remove_image(self, ref, force):
        self._check()
        self._raise_injected("remove_image")
        image = self._image(ref)
        users = [c for c in self.container_list if c["ImageID"] == image["Id"]]
        if users and not force:
            raise ActionFailed(
                f'conflict: unable to remove repository reference "{ref}" (must force) - '
                f'container {users[0]["Id"][:12]} is using its referenced image '
                f'{image["Id"][7:19]}'
            )
        self.image_list.remove(image)

    def inspect_image(self, ref):
        self._check()
        return copy.deepcopy(self._image(ref))

    def pull(self, reference):
        self._check()
        self._raise_injected("pull")
        if self.pull_error is not None:
            return _FakeStream(self, [
                {"status": "Pulling from library/redis", "id": "nope"},
                {"errorDetail": {"message": self.pull_error}, "error": self.pull_error}])
        recorded = load_fixture("pull_progress")
        events = recorded["events"] if reference == recorded["image"] else [
            {"status": "Pulling from library/redis", "id": "latest"},
            {"status": "Download complete", "progressDetail": {}, "id": "a1b2c3d4e5f6"},
            {"status": f"Status: Downloaded newer image for {reference}"}]
        repository, _, digest = reference.partition("@")
        self.image_list.append({
            "Id": "sha256:" + format(len(self.image_list), "064x"),
            "RepoTags": [] if digest else [reference],
            "RepoDigests": [reference] if digest else [],
            "Size": 1024, "Created": 1700000000, "ParentId": "", "Labels": None,
        })
        return _FakeStream(self, copy.deepcopy(events))

    def prune_images(self):
        self._check()
        self._raise_injected("prune_images")
        dangling = [i for i in self.image_list
                    if not [t for t in i.get("RepoTags") or [] if t != "<none>:<none>"]]
        for image in dangling:
            self.image_list.remove(image)
        layers = self.prune_layer_ids if dangling else []
        return {
            "ImagesDeleted": [{"Deleted": i} for i in [d["Id"] for d in dangling] + layers] or None,
            "SpaceReclaimed": sum(i["Size"] for i in dangling),
        }

    def volumes(self):
        self._check()
        return {"Volumes": copy.deepcopy(self.volume_list), "Warnings": None}

    def create_volume(self, name, driver):
        self._check()
        if driver != "local":
            raise NotFound(f'error looking up volume plugin {driver}: plugin "{driver}" not found')
        volume = {"CreatedAt": "2026-12-12T12:00:00+01:00", "Driver": driver, "Labels": None,
                  "Mountpoint": f"/var/lib/docker/volumes/{name}/_data", "Name": name,
                  "Options": None, "Scope": "local"}
        self.volume_list.append(volume)
        return copy.deepcopy(volume)

    def remove_volume(self, name, force):
        self._check()
        volume = self._volume(name)
        if name in self.volumes_in_use:
            raise ActionFailed(f"remove {name}: volume is in use - [{self.container_list[0]['Id']}]")
        self.volume_list.remove(volume)

    def inspect_volume(self, name):
        self._check()
        return copy.deepcopy(self._volume(name))

    def prune_volumes(self):
        self._check()
        self._raise_injected("prune_volumes")
        unused = [v for v in self.volume_list if v["Name"] not in self.volumes_in_use]
        for v in unused:
            self.volume_list.remove(v)
        return {"VolumesDeleted": [v["Name"] for v in unused] or None,
                "SpaceReclaimed": self.prune_space_reclaimed if unused else 0}

    def networks(self):
        self._check()
        # Docker's listing leaves every network's Containers empty.
        return [{**copy.deepcopy(n), "Containers": {}} for n in self.network_list]

    def create_network(self, name, driver):
        self._check()
        if driver != "bridge":
            raise NotFound(f'plugin "{driver}" not found')
        network_id = format(len(self.network_list) + 1, "064x")
        self.network_list.append({
            "Name": name, "Id": network_id, "Scope": "local", "Driver": driver,
            "IPAM": {"Driver": "default", "Options": None,
                     "Config": [{"Subnet": "172.30.0.0/16", "Gateway": "172.30.0.1"}]},
            "Containers": {}, "Labels": {},
        })
        return {"Id": network_id, "Warning": ""}

    def remove_network(self, ref):
        self._check()
        network = self._network(ref)
        if network.get("Containers"):
            raise ActionFailed(f"error while removing network: network {network['Name']} id "
                               f"{network['Id']} has active endpoints")
        self.network_list.remove(network)

    def inspect_network(self, ref):
        self._check()
        network = self._network(ref)
        if network["Id"] in self.networks_removed_after_listing:
            raise NotFound(f"network {ref} not found")
        return copy.deepcopy(network)

    def prune_networks(self):
        self._check()
        self._raise_injected("prune_networks")
        unused = [n for n in self.network_list if not n.get("Containers")]
        for n in unused:
            self.network_list.remove(n)
        return {"NetworksDeleted": [n["Name"] for n in unused] or None}

    def _network(self, ref):
        """Docker's network lookup: a name, an ID or an ID prefix."""
        for n in self.network_list:
            if ref == n["Name"] or n["Id"].startswith(ref):
                return n
        raise NotFound(f"network {ref} not found")

    def _volume(self, name):
        for v in self.volume_list:
            if v["Name"] == name:
                return v
        raise NotFound(f"get {name}: no such volume")

    def _image(self, ref):
        """Docker's image lookup: a tag (``:latest`` implied), an ID or an ID prefix."""
        tag = ref if ":" in ref.rsplit("/", 1)[-1] else f"{ref}:latest"
        for image in self.image_list:
            hex_id = image["Id"].removeprefix("sha256:")
            if tag in (image.get("RepoTags") or []) or ref == image["Id"] \
                    or (len(ref) >= 4 and hex_id.startswith(ref.removeprefix("sha256:"))):
                return image
        raise NotFound(f"No such image: {tag}")

    def _raise_injected(self, action):
        if action in self.action_errors:
            raise self.action_errors[action]

    def _act(self, action, container_id, *, state, status):
        """Move a container to ``state`` the way Docker would."""
        self._check()
        self._raise_injected(action)
        container = self._container(container_id)
        container["State"] = state
        container["Status"] = status

    def _id_named(self, name):
        return next(c["Id"] for c in self.container_list if c["Names"] == [f"/{name}"])

    def _container(self, container_id):
        for c in self.container_list:
            if c["Id"] == container_id:
                return c
        raise NotFound(f"No such container: {container_id}")

    def _details(self, container_id):
        for d in self.inspect_list:
            if d["Id"] == container_id:
                return d
        raise NotFound(f"No such container: {container_id}")


class _FakeStream:
    """A streamed answer holding a connection: ``open_streams`` counts it
    until it's closed."""

    def __init__(self, adapter, chunks):
        self._adapter = adapter
        self._chunks = chunks
        self._iter = iter(chunks)
        self._open = True
        adapter.open_streams += 1

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._iter)

    def close(self):
        if self._open:
            self._open = False
            self._adapter.open_streams -= 1
            close_if_closable(self._chunks)


# What Docker reports for a container that isn't running.
_STOPPED_STATS = {
    "read": "0001-01-01T00:00:00Z",
    "cpu_stats": {"cpu_usage": {"total_usage": 0}, "throttling_data": {}},
    "precpu_stats": {"cpu_usage": {"total_usage": 0}, "throttling_data": {}},
    "memory_stats": {}, "blkio_stats": {"io_service_bytes_recursive": None},
    "pids_stats": {}, "num_procs": 0, "storage_stats": {},
}
