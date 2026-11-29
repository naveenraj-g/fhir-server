from enum import Enum


class ListStatus(str, Enum):
    """List.status (ListStatus, required) - stored by value, so `entered-in-error` is the real
    FHIR code."""

    current = "current"
    retired = "retired"
    entered_in_error = "entered-in-error"
