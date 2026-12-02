"""Response schemas for OrganizationAffiliation (generated; see scripts/generate_fhir_resources.py)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import FHIRBundle
from app.schemas.common.examples import bundle_example, served_example
from app.schemas.common.searchset import FHIRBundleEntrySearch, FHIRBundleLink
from app.schemas.fhir_datatypes import Meta
from app.schemas.fhir_resources.organization_affiliation import OrganizationAffiliation
from app.schemas.organization_affiliation.input.core import _CREATE_EXAMPLE

_EXAMPLE = served_example("OrganizationAffiliation", "870000", _CREATE_EXAMPLE)


class FHIROrganizationAffiliationSchema(OrganizationAffiliation):
    "A FHIR R4 OrganizationAffiliation as served: the stored document with `id` and `meta` stamped on."

    model_config = ConfigDict(json_schema_extra={"example": _EXAMPLE})

    resourceType: str = Field(
        "OrganizationAffiliation", description="Always 'OrganizationAffiliation'."
    )
    id: str = Field(..., description="Public organization_affiliation_id as a string.")
    meta: Meta | None = Field(
        None,
        description="Infrastructure-maintained resource metadata - lastUpdated, plus this server's org_id/created_by/updated_by/created_at as extensions (FHIR R4's Meta has no native field for those). Response-only.",
    )


class FHIROrganizationAffiliationBundleEntry(BaseModel):
    fullUrl: str | None = Field(
        None, description="Absolute URL of the resource (absent on an outcome entry)."
    )
    resource: FHIROrganizationAffiliationSchema | dict = Field(
        ...,
        description="A OrganizationAffiliation (match; possibly subsetted by _summary/_elements and then tagged SUBSETTED), an included resource (from _include or _revinclude), or an OperationOutcome (outcome).",
    )
    search: FHIRBundleEntrySearch


class FHIROrganizationAffiliationBundle(FHIRBundle):
    model_config = ConfigDict(
        json_schema_extra={
            "example": bundle_example("/organization-affiliations", _EXAMPLE)
        }
    )

    total: int | None = Field(
        None,
        description="Number of matches across all pages (not counting included resources). Omitted with _total=none.",
    )
    link: list[FHIRBundleLink] = Field(
        ..., description="Paging links: self, first, previous, next, last."
    )
    entry: list[FHIROrganizationAffiliationBundleEntry] | None = None
