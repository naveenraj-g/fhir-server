from enum import Enum


class ContractStatus(str, Enum):
    """Contract.status (ContractResourceStatusCodes, required) - stored by value, so
    `entered-in-error` is the real FHIR code."""

    amended = "amended"
    appended = "appended"
    cancelled = "cancelled"
    disputed = "disputed"
    entered_in_error = "entered-in-error"
    executable = "executable"
    executed = "executed"
    negotiable = "negotiable"
    offered = "offered"
    policy = "policy"
    rejected = "rejected"
    renewed = "renewed"
    revoked = "revoked"
    resolved = "resolved"
    terminated = "terminated"
