"""Domain errors raised by the authoritative runtime core."""


class RuntimeCoreError(Exception):
    """Base error for runtime-core contract violations."""


class CommandConflictError(RuntimeCoreError):
    """A command id was reused with a different semantic payload."""


class InvalidTransitionError(RuntimeCoreError):
    """A lifecycle transition is not legal from the current state."""


class AgentNotFoundError(RuntimeCoreError):
    """A requested managed agent does not exist."""


class RuntimeInvariantError(RuntimeCoreError):
    """Durable state violates an internal invariant."""
