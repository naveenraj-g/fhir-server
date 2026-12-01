from enum import Enum


class NutritionOrderStatus(str, Enum):
    """NutritionOrder.status (RequestStatus, required) - stored by value, so `on-hold` and
    `entered-in-error` are the real FHIR codes."""

    draft = "draft"
    active = "active"
    on_hold = "on-hold"
    revoked = "revoked"
    completed = "completed"
    entered_in_error = "entered-in-error"
    unknown = "unknown"
