"""Errors that stop a step, each with the exit code of the command.

The text of these errors is logged. It must never contain a source line, a loan ID or a key.
"""


class PipelineError(Exception):
    """A step cannot continue."""

    exit_code = 1


class UsageError(PipelineError):
    """The command or a setting is wrong."""

    exit_code = 2


class CheckFailed(PipelineError):
    """A blocking check failed. It is never retried: the data has to be looked at first."""

    exit_code = 3


class NotBuilt(PipelineError):
    """The step belongs to a task (TSK) that is not built yet."""

    exit_code = 4


class ServiceUnavailable(PipelineError):
    """Kafka, the storage or the BLS API did not answer, also after the retries."""

    exit_code = 75
