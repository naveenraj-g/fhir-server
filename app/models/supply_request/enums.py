from enum import Enum


class SupplyRequestStatus(str, Enum):
    """SupplyRequest.status (SupplyRequestStatus, required) - stored by value, so
    `entered-in-error` is the real FHIR code."""

    draft = "draft"
    active = "active"
    suspended = "suspended"
    cancelled = "cancelled"
    completed = "completed"
    entered_in_error = "entered-in-error"
    unknown = "unknown"
