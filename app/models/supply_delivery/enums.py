from enum import Enum


class SupplyDeliveryStatus(str, Enum):
    """SupplyDelivery.status (SupplyDeliveryStatus, required) - stored by value, so `in-progress`
    and `entered-in-error` are the real FHIR codes."""

    in_progress = "in-progress"
    completed = "completed"
    abandoned = "abandoned"
    entered_in_error = "entered-in-error"
