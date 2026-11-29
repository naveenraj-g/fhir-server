"""Response schemas for CoverageEligibilityResponse (generated; see scripts/generate_fhir_resources.py)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import FHIRBundle
from app.schemas.common.examples import bundle_example, served_example
from app.schemas.common.searchset import FHIRBundleEntrySearch, FHIRBundleLink
from app.schemas.coverage_eligibility_response.input.core import _CREATE_EXAMPLE
from app.schemas.fhir_datatypes import Meta
from app.schemas.fhir_resources.coverage_eligibility_response import (
    CoverageEligibilityResponse,
)

_EXAMPLE = served_example("CoverageEligibilityResponse", "680000", _CREATE_EXAMPLE)


class FHIRCoverageEligibilityResponseSchema(CoverageEligibilityResponse):
    "A FHIR R4 CoverageEligibilityResponse as served: the stored document with `id` and `meta` stamped on."

    model_config = ConfigDict(json_schema_extra={"example": _EXAMPLE})

    resourceType: str = Field(
        "CoverageEligibilityResponse",
        description="Always 'CoverageEligibilityResponse'.",
    )
    id: str = Field(
        ..., description="Public coverage_eligibility_response_id as a string."
    )
    meta: Meta | None = Field(
        None,
        description="Infrastructure-maintained resource metadata - lastUpdated, plus this server's org_id/created_by/updated_by/created_at as extensions (FHIR R4's Meta has no native field for those). Response-only.",
    )


class FHIRCoverageEligibilityResponseBundleEntry(BaseModel):
    fullUrl: str | None = Field(
        None, description="Absolute URL of the resource (absent on an outcome entry)."
    )
    resource: FHIRCoverageEligibilityResponseSchema | dict = Field(
        ...,
        description="A CoverageEligibilityResponse (match; possibly subsetted by _summary/_elements and then tagged SUBSETTED), an included resource (from _include or _revinclude), or an OperationOutcome (outcome).",
    )
    search: FHIRBundleEntrySearch


class FHIRCoverageEligibilityResponseBundle(FHIRBundle):
    model_config = ConfigDict(
        json_schema_extra={
            "example": bundle_example("/coverage-eligibility-responses", _EXAMPLE)
        }
    )

    total: int | None = Field(
        None,
        description="Number of matches across all pages (not counting included resources). Omitted with _total=none.",
    )
    link: list[FHIRBundleLink] = Field(
        ..., description="Paging links: self, first, previous, next, last."
    )
    entry: list[FHIRCoverageEligibilityResponseBundleEntry] | None = None
