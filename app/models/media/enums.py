from enum import Enum


class MediaStatus(str, Enum):
    """Media.status (EventStatus, required) - stored by value, so `entered-in-error` is the
    real FHIR code."""

    preparation = "preparation"
    in_progress = "in-progress"
    not_done = "not-done"
    on_hold = "on-hold"
    stopped = "stopped"
    completed = "completed"
    entered_in_error = "entered-in-error"
    unknown = "unknown"
