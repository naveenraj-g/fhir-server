from enum import Enum


class DocumentManifestStatus(str, Enum):
    """DocumentManifest.status (DocumentReferenceStatus, required) - stored by value, so
    `entered-in-error` is the real FHIR code."""

    current = "current"
    superseded = "superseded"
    entered_in_error = "entered-in-error"
