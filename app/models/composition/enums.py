from enum import Enum


class CompositionStatus(str, Enum):
    """Composition.status (CompositionStatus, required) - stored by value, so
    `entered-in-error` is the real FHIR code."""

    preliminary = "preliminary"
    final = "final"
    amended = "amended"
    entered_in_error = "entered-in-error"


class CompositionConfidentiality(str, Enum):
    """Composition.confidentiality (required binding to v3 ConfidentialityClassification, the six
    codes of that value set)."""

    unrestricted = "U"
    low = "L"
    moderate = "M"
    normal = "N"
    restricted = "R"
    very_restricted = "V"
