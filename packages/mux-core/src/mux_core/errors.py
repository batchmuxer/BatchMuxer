class BatchMuxerError(Exception):
    """Expected application error."""


class BackendError(BatchMuxerError):
    """An external tool failed, timed out, or returned invalid data."""


class PlanSafetyError(BatchMuxerError):
    """A plan failed integrity, source freshness or output safety checks."""


class AcquisitionError(BatchMuxerError):
    """An acquisition failed or violated a staging safety constraint."""


class MatchingError(BatchMuxerError):
    """A session or manual matching request is inconsistent."""


class SelectionError(BatchMuxerError):
    """A selection or template is invalid or cannot be applied."""
