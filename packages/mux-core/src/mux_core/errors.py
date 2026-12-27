class BatchMuxerError(Exception):
    """Expected application error."""


class BackendError(BatchMuxerError):
    """An external tool failed, timed out, or returned invalid data."""


class PlanSafetyError(BatchMuxerError):
    """A plan failed integrity, source freshness or output safety checks."""


class AcquisitionError(BatchMuxerError):
    """An acquisition failed or violated a staging safety constraint."""


class AcquisitionCancelled(AcquisitionError):
    """An acquisition was cancelled before its staging result was returned."""


class MatchingError(BatchMuxerError):
    """A session or manual matching request is inconsistent."""


class SelectionError(BatchMuxerError):
    """A selection or template is invalid or cannot be applied."""


class MetadataError(BatchMuxerError):
    """Metadata or naming resolution failed."""


class ExecutionError(BatchMuxerError):
    """Approved media execution failed."""


class ExecutionCancelled(ExecutionError):
    """Execution was cancelled before publication."""


class StoreError(BatchMuxerError):
    """Persistent state or job lifecycle error."""


class DraftConflict(StoreError):
    """The referenced session draft revision has changed."""
