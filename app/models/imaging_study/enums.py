from enum import Enum


class ImagingStudyStatus(str, Enum):
    """ImagingStudy.status (ImagingStudyStatus, required) - stored by value, so
    `entered-in-error` is the real FHIR code."""

    registered = "registered"
    available = "available"
    cancelled = "cancelled"
    entered_in_error = "entered-in-error"
    unknown = "unknown"
