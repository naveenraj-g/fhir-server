from enum import Enum


class CoverageEligibilityResponseStatus(str, Enum):
    """CoverageEligibilityResponse.status (FinancialResourceStatusCodes, required) - stored by
    value, so `entered-in-error` is the real FHIR code."""

    active = "active"
    cancelled = "cancelled"
    draft = "draft"
    entered_in_error = "entered-in-error"


class CoverageEligibilityResponseOutcome(str, Enum):
    """CoverageEligibilityResponse.outcome (RemittanceOutcome, required)."""

    queued = "queued"
    complete = "complete"
    error = "error"
    partial = "partial"
