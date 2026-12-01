from sqlalchemy.future import select

from app.core.logging import get_logger
from app.fhir.search import SearchContext, SearchRequest
from app.fhir.search.execute import execute_search
from app.models.request_group import RequestGroupModel

from .search import request_group_search

logger = get_logger(__name__)

_M = RequestGroupModel


class _CoreMixin:
    """Reads, search and delete. Every read loads only the request_group
    row itself — the response is served from `content`, so the search-index
    child tables are never eager-loaded here."""

    async def get_by_request_group_id(self, request_group_id: int) -> _M | None:
        async with self.session_factory() as session:
            stmt = select(_M).where(_M.request_group_id == request_group_id)
            return (await session.execute(stmt)).scalars().first()

    async def get_by_request_group_id_in_org(
        self, request_group_id: int, org_id: str
    ) -> _M | None:
        """Lookup scoped to org_id — returns None unless the request_group
        exists AND belongs to org_id."""
        async with self.session_factory() as session:
            stmt = select(_M).where(
                _M.request_group_id == request_group_id,
                _M.tenant_id == org_id,
            )
            return (await session.execute(stmt)).scalars().first()

    async def request_group_belongs_to_org(
        self, request_group_id: int, org_id: str
    ) -> bool:
        """Lightweight existence check (no eager-loading) for tenant-ownership
        gates on write routes — True iff the request_group exists AND
        belongs to org_id."""
        async with self.session_factory() as session:
            stmt = select(_M.id).where(
                _M.request_group_id == request_group_id,
                _M.tenant_id == org_id,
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
                registry=request_group_search(),
                request=request,
                ctx=ctx,
                tiebreak=_M.request_group_id,
            )
        logger.debug(
            "RequestGroups searched",
            extra={
                "event": "request_group.searched",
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

    async def delete(self, request_group_id: int) -> bool:
        async with self.session_factory() as session:
            stmt = select(_M).where(_M.request_group_id == request_group_id)
            request_group = (await session.execute(stmt)).scalars().first()
            if not request_group:
                return False
            try:
                await session.delete(request_group)
                await session.commit()
                return True
            except Exception:
                await session.rollback()
                raise
