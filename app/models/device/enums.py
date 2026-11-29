from enum import Enum


class DeviceStatus(str, Enum):
    """Device.status (FHIRDeviceStatus, required) - stored by value, so `entered-in-error` is
    the real FHIR code."""

    active = "active"
    inactive = "inactive"
    entered_in_error = "entered-in-error"
    unknown = "unknown"
