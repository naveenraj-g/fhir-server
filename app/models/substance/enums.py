from enum import Enum


class SubstanceStatus(str, Enum):
    """Substance.status (FHIRSubstanceStatus, required) - stored by value, so
    `entered-in-error` is the real FHIR code."""

    active = "active"
    inactive = "inactive"
    entered_in_error = "entered-in-error"
