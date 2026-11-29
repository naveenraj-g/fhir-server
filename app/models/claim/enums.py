from enum import Enum


class ClaimStatus(str, Enum):
    """Claim.status (FinancialResourceStatusCodes, required) - stored by value, so
    `entered-in-error` is the real FHIR code."""

    active = "active"
    cancelled = "cancelled"
    draft = "draft"
    entered_in_error = "entered-in-error"


class ClaimUse(str, Enum):
    """Claim.use (Use, required)."""

    claim = "claim"
    preauthorization = "preauthorization"
    predetermination = "predetermination"
