"""CoverageModel row -> FHIR R4 Coverage. The only
read-side mapper.

The resource is stored whole in CoverageModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.coverage import CoverageModel


def to_fhir_coverage(coverage: CoverageModel) -> dict:
    return content_resource("Coverage", coverage.coverage_id, coverage)
