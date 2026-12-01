"""Request schemas: the FHIR R4 resource as the caller sends it (generated; see
scripts/generate_fhir_resources.py). The models are in app/schemas/fhir_resources/.
"""

from __future__ import annotations

from pydantic import ConfigDict

from app.schemas.fhir_resources.person import Person, PersonPatch

_CREATE_EXAMPLE = {
    "resourceType": "Person",
    "identifier": [
        {
            "system": "https://fhir-server.dev/fhir/identifier-system/person",
            "value": "P-1",
        }
    ],
    "name": [{"family": "Chalmers", "given": ["Peter", "James"]}],
    "telecom": [{"system": "phone", "value": "555-9988", "use": "mobile"}],
    "gender": "male",
    "birthDate": "1974-12-25",
    "address": [
        {
            "use": "home",
            "line": ["534 Erewhon St"],
            "city": "PleasantVille",
            "state": "Vic",
            "postalCode": "3999",
        }
    ],
    "managingOrganization": {"type": "Organization", "display": "Example organization"},
    "active": True,
    "link": [
        {
            "target": {"type": "Patient", "display": "Example patient"},
            "assurance": "level2",
        }
    ],
}

_PATCH_EXAMPLE = {"active": False}


class PersonCreateSchema(Person):
    "POST body - a FHIR R4 Person resource. The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body. The example can be sent as it is: where it points at another record it gives only `type` and `display`. Add `reference` (`Type/<id>`) to link a record that exists; it is checked on write."

    model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


class PersonPatchSchema(PersonPatch):
    "PATCH body - a partial FHIR R4 Person (merge-patch on top-level elements). Only supplied elements are written; a supplied element replaces the stored value wholesale (a list, even [], replaces every entry; null clears it). The body is validated as sent against base FHIR R4 and stored whole, so any valid R4 element is kept, including ones nothing searches on. `id` and `meta` are server-managed and ignored if sent. The organization and the audit fields come from the verified token, never the body."

    model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
