"""CoverageEligibilityRequestModel row -> FHIR R4 CoverageEligibilityRequest. The only
read-side mapper.

The resource is stored whole in CoverageEligibilityRequestModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.coverage_eligibility_request import CoverageEligibilityRequestModel


def to_fhir_coverage_eligibility_request(
    coverage_eligibility_request: CoverageEligibilityRequestModel,
) -> dict:
    return content_resource(
        "CoverageEligibilityRequest",
        coverage_eligibility_request.coverage_eligibility_request_id,
        coverage_eligibility_request,
    )
