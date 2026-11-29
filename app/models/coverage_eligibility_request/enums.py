from enum import Enum


class CoverageEligibilityRequestStatus(str, Enum):
    """CoverageEligibilityRequest.status (FinancialResourceStatusCodes, required) - stored by
    value, so `entered-in-error` is the real FHIR code."""

    active = "active"
    cancelled = "cancelled"
    draft = "draft"
    entered_in_error = "entered-in-error"
