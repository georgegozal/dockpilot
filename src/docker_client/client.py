"""The Docker module: DockPilot's view of a Runtime's daemon.

``Docker`` receives its socket address when created. It never discovers or
starts a Runtime; that is Runtime code's job (see ``src.runtime``).
"""

from __future__ import annotations

from src.docker_client.adapter import RawAdapter, SdkRawAdapter
from src.docker_client.errors import ActionFailed, NotFound
from src.docker_client.summaries import ContainerSummary, PortMapping

LABEL_COMPOSE_PROJECT = "com.docker.compose.project"
LABEL_COMPOSE_SERVICE = "com.docker.compose.service"
UNKNOWN_IMAGE = "<unknown>"


class Docker:
    def __init__(self, socket_address: str | None, *, adapter: RawAdapter | None = None):
        """``socket_address`` is e.g. ``unix:///…/docker.sock``; ``None`` means
        the standard Docker environment (``DOCKER_HOST`` or the default socket).
        """
        self._raw = adapter if adapter is not None else SdkRawAdapter(socket_address)

    def containers(self, all: bool = True) -> list[ContainerSummary]:
        """Every container (or only running ones), as summaries.

        Raises RuntimeUnavailable when the daemon can't be reached.
        """
        raw_containers = self._raw.containers(all=all)
        tags_by_image_id = self._tags_by_image_id()
        return [_container_summary(c, tags_by_image_id) for c in raw_containers]

    def _tags_by_image_id(self) -> dict[str, list[str]]:
        """Image tags for resolving container images. If the image listing
        fails, every image counts as unresolvable and falls back."""
        try:
            raw_images = self._raw.images()
        except (ActionFailed, NotFound):
            return {}
        return {i["Id"]: _real_tags(i) for i in raw_images}


def _container_summary(raw: dict, tags_by_image_id: dict[str, list[str]]) -> ContainerSummary:
    names = raw.get("Names") or []
    labels = raw.get("Labels") or {}
    return ContainerSummary(
        id=raw["Id"],
        short_id=raw["Id"][:12],
        name=names[0].lstrip("/") if names else "",
        image=_image_tag(raw, tags_by_image_id),
        state=raw.get("State", ""),
        status=raw.get("Status", ""),
        ports=tuple(_port_mapping(p) for p in raw.get("Ports") or []),
        compose_project=labels.get(LABEL_COMPOSE_PROJECT),
        service=labels.get(LABEL_COMPOSE_SERVICE),
    )


def _real_tags(raw_image: dict) -> list[str]:
    return [t for t in raw_image.get("RepoTags") or [] if t != "<none>:<none>"]


def _image_tag(raw_container: dict, tags_by_image_id: dict[str, list[str]]) -> str:
    """The full tag of the image a container runs.

    Prefers the reference the container was created from while it still names
    that image; an untagged image shows as its short ID. When the image can't
    be resolved (deleted, say) it falls back to the container's own reference.
    """
    reference = raw_container.get("Image") or ""
    image_id = raw_container.get("ImageID", "")
    if image_id not in tags_by_image_id:
        if reference.startswith("sha256:"):
            return _short_image_id(reference)
        return reference or UNKNOWN_IMAGE
    tags = tags_by_image_id[image_id]
    if reference in tags:
        return reference
    if tags:
        return tags[0]
    return _short_image_id(image_id)


def _short_image_id(image_id: str) -> str:
    return image_id.removeprefix("sha256:")[:12]


def _port_mapping(raw: dict) -> PortMapping:
    published = raw.get("PublicPort")
    return PortMapping(
        container_port=raw["PrivatePort"],
        protocol=raw.get("Type", "tcp"),
        host_ip=(raw.get("IP") or None) if published else None,
        host_port=published or None,
    )
