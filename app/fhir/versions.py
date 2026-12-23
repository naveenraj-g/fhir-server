"""Which FHIR version each resource is served in.

The server speaks FHIR R4 (4.0.1) everywhere except the resources listed here, which are served in
the FHIR version named beside them. A resource served in another version is not a profile of the R4
one: its elements, search parameters, validation and generated request/response schemas all come
from that version's own definitions (`app/fhir/spec/<version>/`, built by
`scripts/build_r5_spec.py`), and everything that is checked against HL7's R4 definitions skips it.

Moving a resource here is a deliberate, per-resource decision, and it is one-way for its stored
documents: `content` then holds that version's document, and the migration that moves it converts
the R4 documents already stored.
"""

from __future__ import annotations

R4 = "4.0.1"
R5 = "5.0.0"

# resource type -> the FHIR version it is served in (absent = R4)
RESOURCE_VERSIONS: dict[str, str] = {
    # R5 gives `instance` a proper set of targets (adds DeviceDefinition, ActivityDefinition,
    # PlanDefinition and HealthcareService), a structured `applicability`, MonetaryComponent price
    # components and the canonical-resource metadata (name, versionAlgorithm[x], copyrightLabel).
    "ChargeItemDefinition": R5,
}

# the spec folder under app/fhir/spec/ that holds a version's definitions
SPEC_FOLDERS: dict[str, str] = {R5: "r5"}

# the `fhirVersion` media-type parameter / the short form clients use (`5.0`)
SHORT_VERSIONS: dict[str, str] = {R4: "4.0", R5: "5.0"}


def fhir_version(resource_type: str) -> str:
    """The FHIR version `resource_type` is served in."""
    return RESOURCE_VERSIONS.get(resource_type, R4)


def is_r4(resource_type: str) -> bool:
    return fhir_version(resource_type) == R4


def resources_in(version: str) -> list[str]:
    """Every resource type served in `version`."""
    return sorted(t for t in RESOURCE_VERSIONS if RESOURCE_VERSIONS[t] == version)
