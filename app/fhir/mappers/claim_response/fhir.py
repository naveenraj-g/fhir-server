"""ClaimResponseModel row -> FHIR R4 ClaimResponse. The only
read-side mapper.

The resource is stored whole in ClaimResponseModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.claim_response import ClaimResponseModel


def to_fhir_claim_response(claim_response: ClaimResponseModel) -> dict:
    return content_resource(
        "ClaimResponse", claim_response.claim_response_id, claim_response
    )
