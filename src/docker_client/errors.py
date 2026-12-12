"""The only error kinds that cross the Docker module's interface."""


class DockerError(Exception):
    """Base for every error the Docker module raises."""


class RuntimeUnavailable(DockerError):
    """The Runtime's daemon can't be reached."""


class NotFound(DockerError):
    """The requested resource doesn't exist."""


class ActionFailed(DockerError):
    """Docker refused or failed an action; the message is Docker's own."""
