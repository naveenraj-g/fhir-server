from enum import Enum


class ClaimResponseStatus(str, Enum):
    """ClaimResponse.status (FinancialResourceStatusCodes, required) - stored by value, so
    `entered-in-error` is the real FHIR code."""

    active = "active"
    cancelled = "cancelled"
    draft = "draft"
    entered_in_error = "entered-in-error"


class ClaimResponseUse(str, Enum):
    """ClaimResponse.use (Use, required)."""

    claim = "claim"
    preauthorization = "preauthorization"
    predetermination = "predetermination"


class ClaimResponseOutcome(str, Enum):
    """ClaimResponse.outcome (RemittanceOutcome, required)."""

    queued = "queued"
    complete = "complete"
    error = "error"
    partial = "partial"
