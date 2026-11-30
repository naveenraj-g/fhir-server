from enum import Enum


class InvoiceStatus(str, Enum):
    """Invoice.status (InvoiceStatus, required) - stored by value, so `entered-in-error` is the
    real FHIR code."""

    draft = "draft"
    issued = "issued"
    balanced = "balanced"
    cancelled = "cancelled"
    entered_in_error = "entered-in-error"
