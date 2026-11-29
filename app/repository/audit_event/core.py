from sqlalchemy.future import select

from app.core.logging import get_logger
from app.fhir.search import SearchContext, SearchRequest
from app.fhir.search.execute import execute_search
from app.models.audit_event import AuditEventModel

from .search import audit_event_search

logger = get_logger(__name__)

_M = AuditEventModel


class _CoreMixin:
    """Reads and search. Every read loads only the audit_event
    row itself — the response is served from `content`, so the search-index
    child tables are never eager-loaded here."""

    async def get_by_audit_event_id(self, audit_event_id: int) -> _M | None:
        async with self.session_factory() as session:
            stmt = select(_M).where(_M.audit_event_id == audit_event_id)
            return (await session.execute(stmt)).scalars().first()

    async def get_by_audit_event_id_in_org(
        self, audit_event_id: int, org_id: str
    ) -> _M | None:
        """Lookup scoped to org_id — returns None unless the audit_event
        exists AND belongs to org_id."""
        async with self.session_factory() as session:
            stmt = select(_M).where(
                _M.audit_event_id == audit_event_id, _M.tenant_id == org_id
            )
            return (await session.execute(stmt)).scalars().first()

    async def audit_event_belongs_to_org(
        self, audit_event_id: int, org_id: str
    ) -> bool:
        """Lightweight existence check (no eager-loading) for tenant-ownership
        gates — True iff the audit_event exists AND
        belongs to org_id."""
        async with self.session_factory() as session:
            stmt = select(_M.id).where(
                _M.audit_event_id == audit_event_id, _M.tenant_id == org_id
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
                registry=audit_event_search(),
                request=request,
                ctx=ctx,
                tiebreak=_M.audit_event_id,
            )
        logger.debug(
            "AuditEvents searched",
            extra={
                "event": "audit_event.searched",
                "returned": len(rows),
                "included": len(included),
                "total": total,
                "count": request.count,
                "offset": request.offset,
                "params": sorted({c.key for c in request.clauses}),
            },
        )
        return rows, total, included
