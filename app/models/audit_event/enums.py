from enum import Enum


class AuditEventAction(str, Enum):
    """AuditEvent.action (AuditEventAction, required) - stored by value."""

    create = "C"
    read = "R"
    update = "U"
    delete = "D"
    execute = "E"


class AuditEventOutcome(str, Enum):
    """AuditEvent.outcome (AuditEventOutcome, required) - stored by value."""

    success = "0"
    minor_failure = "4"
    serious_failure = "8"
    major_failure = "12"
