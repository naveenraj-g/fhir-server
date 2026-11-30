from enum import Enum


class InsurancePlanStatus(str, Enum):
    """InsurancePlan.status (PublicationStatus, required) - stored by value."""

    draft = "draft"
    active = "active"
    retired = "retired"
    unknown = "unknown"
