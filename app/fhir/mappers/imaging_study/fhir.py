"""ImagingStudyModel row -> FHIR R4 ImagingStudy. The only
read-side mapper.

The resource is stored whole in ImagingStudyModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.imaging_study import ImagingStudyModel


def to_fhir_imaging_study(imaging_study: ImagingStudyModel) -> dict:
    return content_resource(
        "ImagingStudy", imaging_study.imaging_study_id, imaging_study
    )
