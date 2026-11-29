from enum import Enum


class AccountStatus(str, Enum):
    """Account.status (AccountStatus, required) - stored by value, so `entered-in-error` and
    `on-hold` are the real FHIR codes."""

    active = "active"
    inactive = "inactive"
    entered_in_error = "entered-in-error"
    on_hold = "on-hold"
    unknown = "unknown"
