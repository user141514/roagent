"""Domain errors raised by the authoritative runtime core."""


class RuntimeCoreError(Exception):
    """Base error for runtime-core contract violations."""


class CommandConflictError(RuntimeCoreError):
    """A command id was reused with a different semantic payload."""


class InvalidTransitionError(RuntimeCoreError):
    """A lifecycle transition is not legal from the current state."""


class AgentNotFoundError(RuntimeCoreError):
    """A requested managed agent does not exist."""


class AgentSelectionRequiredError(RuntimeCoreError):
    """Runtime cannot choose one active Agent without an explicit selection."""


class GoalNotFoundError(RuntimeCoreError):
    """A requested user Goal does not exist."""


class ArtifactNotFoundError(RuntimeCoreError):
    """A requested durable Artifact reference does not exist."""


class TaskNotFoundError(RuntimeCoreError):
    """A requested action task does not exist."""


class ResourceNotFoundError(RuntimeCoreError):
    """A requested runtime resource does not exist."""


class ResourceConflictError(RuntimeCoreError):
    """An exclusive resource is already claimed by another task."""


class ResourceClaimRequiredError(RuntimeCoreError):
    """A task cannot execute without its required active resource claim."""


class TopicNotFoundError(RuntimeCoreError):
    """A requested Topic does not exist."""


class TopicConflictError(RuntimeCoreError):
    """A Topic identity or name conflicts with durable state."""


class SubscriptionNotFoundError(RuntimeCoreError):
    """A requested Topic subscription does not exist."""


class SubscriptionConflictError(RuntimeCoreError):
    """A duplicate active Topic subscription already exists."""


class TopicMessageNotFoundError(RuntimeCoreError):
    """A requested Topic message does not exist."""


class TopicDeliveryNotFoundError(RuntimeCoreError):
    """A requested Topic delivery does not exist."""


class TopicDeliveryOwnershipError(RuntimeCoreError):
    """A delivery acknowledgement does not match the bound subscriber."""


class TopicDeliveryExpiredError(RuntimeCoreError):
    """A Topic delivery is past the Topic TTL and no longer consumable."""


class LeaseNotFoundError(RuntimeCoreError):
    """A requested liveliness lease does not exist."""


class LeaseConflictError(RuntimeCoreError):
    """A task already has an active liveliness lease."""


class LeaseExpiredError(RuntimeCoreError):
    """A liveliness lease expired and cannot be renewed."""


class LeaseOwnershipError(RuntimeCoreError):
    """A lease renewal does not match its durable holder/incarnation."""


class ObservationNotFoundError(RuntimeCoreError):
    """A requested observation does not exist."""


class EvidenceError(RuntimeCoreError):
    """A terminal transition lacks admissible runtime evidence."""


class ExternalEffectUnknownError(RuntimeCoreError):
    """A durable command may already have caused an external effect."""


class RuntimeInvariantError(RuntimeCoreError):
    """Durable state violates an internal invariant."""
