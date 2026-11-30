from sqlalchemy.future import select

from app.core.logging import get_logger
from app.fhir.search import SearchContext, SearchRequest
from app.fhir.search.execute import execute_search
from app.models.imaging_study import ImagingStudyModel

from .search import imaging_study_search

logger = get_logger(__name__)

_M = ImagingStudyModel


class _CoreMixin:
    """Reads, search and delete. Every read loads only the imaging_study
    row itself — the response is served from `content`, so the search-index
    child tables are never eager-loaded here."""

    async def get_by_imaging_study_id(self, imaging_study_id: int) -> _M | None:
        async with self.session_factory() as session:
            stmt = select(_M).where(_M.imaging_study_id == imaging_study_id)
            return (await session.execute(stmt)).scalars().first()

    async def get_by_imaging_study_id_in_org(
        self, imaging_study_id: int, org_id: str
    ) -> _M | None:
        """Lookup scoped to org_id — returns None unless the imaging_study
        exists AND belongs to org_id."""
        async with self.session_factory() as session:
            stmt = select(_M).where(
                _M.imaging_study_id == imaging_study_id, _M.tenant_id == org_id
            )
            return (await session.execute(stmt)).scalars().first()

    async def imaging_study_belongs_to_org(
        self, imaging_study_id: int, org_id: str
    ) -> bool:
        """Lightweight existence check (no eager-loading) for tenant-ownership
        gates on write routes — True iff the imaging_study exists AND
        belongs to org_id."""
        async with self.session_factory() as session:
            stmt = select(_M.id).where(
                _M.imaging_study_id == imaging_study_id, _M.tenant_id == org_id
            )
            return (await session.execute(stmt)).scalar_one_or_none() is not None

    # ── Search ────────────────────────────────────────────────────────────
    # FHIR R4 search — every parameter, modifier and result parameter is
    # declared in search.py's registry and run by app.fhir.search.

    async def search(self, request: SearchRequest, ctx: SearchContext):
        """(matches for this page, total or None, included (type, row)
        pairs). Always scoped to ctx.tenant_id."""
        async with self.session_factory() as session:
            rows, total, included = await execute_search(
                session,
                model=_M,
                registry=imaging_study_search(),
                request=request,
                ctx=ctx,
                tiebreak=_M.imaging_study_id,
            )
        logger.debug(
            "ImagingStudies searched",
            extra={
                "event": "imaging_study.searched",
                "returned": len(rows),
                "included": len(included),
                "total": total,
                "count": request.count,
                "offset": request.offset,
                "params": sorted({c.key for c in request.clauses}),
            },
        )
        return rows, total, included

    # ── Delete ────────────────────────────────────────────────────────────────
    # create_full()/patch_full() live in full.py.

    async def delete(self, imaging_study_id: int) -> bool:
        async with self.session_factory() as session:
            stmt = select(_M).where(_M.imaging_study_id == imaging_study_id)
            imaging_study = (await session.execute(stmt)).scalars().first()
            if not imaging_study:
                return False
            try:
                await session.delete(imaging_study)
                await session.commit()
                return True
            except Exception:
                await session.rollback()
                raise
