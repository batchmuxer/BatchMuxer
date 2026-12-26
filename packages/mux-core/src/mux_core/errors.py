class BatchMuxerError(Exception):
    """Expected application error."""


class BackendError(BatchMuxerError):
    """An external tool failed, timed out, or returned invalid data."""


class PlanSafetyError(BatchMuxerError):
    """A plan failed integrity, source freshness or output safety checks."""
