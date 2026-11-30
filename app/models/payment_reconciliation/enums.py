from enum import Enum


class PaymentReconciliationStatus(str, Enum):
    """PaymentReconciliation.status (FinancialResourceStatusCodes, required) - stored by
    value, so `entered-in-error` is the real FHIR code."""

    active = "active"
    cancelled = "cancelled"
    draft = "draft"
    entered_in_error = "entered-in-error"


class PaymentReconciliationOutcome(str, Enum):
    """PaymentReconciliation.outcome (RemittanceOutcome, required)."""

    queued = "queued"
    complete = "complete"
    error = "error"
    partial = "partial"
