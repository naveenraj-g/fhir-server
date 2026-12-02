"""OrganizationAffiliationModel row -> FHIR R4 OrganizationAffiliation. The only
read-side mapper.

The resource is stored whole in OrganizationAffiliationModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.organization_affiliation import OrganizationAffiliationModel


def to_fhir_organization_affiliation(
    organization_affiliation: OrganizationAffiliationModel,
) -> dict:
    return content_resource(
        "OrganizationAffiliation",
        organization_affiliation.organization_affiliation_id,
        organization_affiliation,
    )
