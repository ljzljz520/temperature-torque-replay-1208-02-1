class ReplayError(Exception):
    """Base error for the replay console."""


class ScaleError(ReplayError):
    """Raised when a scale is invalid or a scale version is unknown."""


class RangeError(ReplayError):
    """Raised when a range declaration is incomplete or missing."""


class ExcerptError(ReplayError):
    """Raised when an excerpt cannot be built or reopened."""


class DeliveryError(ReplayError):
    """Raised when a delivery package violates its gating rules."""
