from enum import Enum


class ChargeItemDefinitionStatus(str, Enum):
    """ChargeItemDefinition.status (PublicationStatus, required) - stored by value."""

    draft = "draft"
    active = "active"
    retired = "retired"
    unknown = "unknown"
