from enum import Enum


class CoverageStatus(str, Enum):
    """Coverage.status (FinancialResourceStatusCodes, required) - stored by value, so
    `entered-in-error` is the real FHIR code."""

    active = "active"
    cancelled = "cancelled"
    draft = "draft"
    entered_in_error = "entered-in-error"
