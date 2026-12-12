"""The only error kinds that cross the Docker module's interface."""


class DockerError(Exception):
    """Base for every error the Docker module raises."""


class RuntimeUnavailable(DockerError):
    """The Runtime's daemon can't be reached."""


class NotFound(DockerError):
    """The requested resource doesn't exist."""


class ActionFailed(DockerError):
    """Docker refused or failed an action; the message is Docker's own."""


class AmbiguousReference(NotFound):
    """A container reference matches more than one container.

    A kind of Not found (no single container answers to the reference), so it
    adds no fourth error kind. ``candidates`` holds the matching containers'
    summaries, each with a name and short ID.
    """

    def __init__(self, ref: str, candidates):
        self.ref = ref
        self.candidates = tuple(candidates)
        matches = ", ".join(f"{c.name} ({c.short_id})" for c in self.candidates)
        super().__init__(f"ambiguous reference {ref!r}: matches {matches}")
