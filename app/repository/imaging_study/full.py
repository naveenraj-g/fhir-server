from sqlalchemy import select

from app.core.logging import get_logger
from app.models.imaging_study import ImagingStudyModel
from app.repository._reference_check import validate_local_references

from ._indexer import index_columns, index_rows
from ._shared import INDEX_RELATIONSHIPS, _with_relationships

logger = get_logger(__name__)

# Never stored in `content` — stamped on at read time from the row.
_SERVER_MANAGED = ("resourceType", "id", "meta")


def _storable(document: dict) -> dict:
    return {k: v for k, v in document.items() if k not in _SERVER_MANAGED}


class _FullMixin:
    """Writes. Both take the full, already-validated FHIR ImagingStudy
    document: it is stored verbatim in `content`, and the search index is
    rebuilt from it (see _indexer.py)."""

    async def create_full(
        self,
        document: dict,
        org_id: str,
        created_by: str | None = None,
    ) -> ImagingStudyModel:
        async with self.session_factory() as session:
            await validate_local_references(session, org_id, document)
            imaging_study = ImagingStudyModel(
                tenant_id=org_id,
                created_by=created_by,
                content=_storable(document),
                **index_columns(document),
                **index_rows(document),
            )
            session.add(imaging_study)
            try:
                await session.commit()
                await session.refresh(imaging_study)
            except Exception:
                await session.rollback()
                raise
            return imaging_study

    async def patch_full(
        self,
        imaging_study_id: int,
        document: dict,
        updated_by: str | None = None,
    ) -> ImagingStudyModel | None:
        """`document` is the resource as it should look *after* the patch
        (the service merges the patch onto the current content and validates
        the result). The stored content is replaced and every index row
        rebuilt."""
        async with self.session_factory() as session:
            stmt = _with_relationships(
                select(ImagingStudyModel).where(
                    ImagingStudyModel.imaging_study_id == imaging_study_id
                )
            )
            imaging_study = (await session.execute(stmt)).scalars().first()
            if not imaging_study:
                return None

            await validate_local_references(session, imaging_study.tenant_id, document)

            imaging_study.content = _storable(document)
            for column, value in index_columns(document).items():
                setattr(imaging_study, column, value)
            rows = index_rows(document)
            for rel in INDEX_RELATIONSHIPS:
                setattr(imaging_study, rel, rows[rel])
            if updated_by is not None:
                imaging_study.updated_by = updated_by

            try:
                await session.commit()
                await session.refresh(imaging_study)
            except Exception:
                await session.rollback()
                raise
            return imaging_study
