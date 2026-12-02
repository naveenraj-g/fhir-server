from sqlalchemy.future import select

from app.core.logging import get_logger
from app.fhir.search import SearchContext, SearchRequest
from app.fhir.search.execute import execute_search
from app.models.subscription import SubscriptionModel

from .search import subscription_search

logger = get_logger(__name__)

_M = SubscriptionModel


class _CoreMixin:
    """Reads, search and delete. Every read loads only the subscription
    row itself — the response is served from `content`, so the search-index
    child tables are never eager-loaded here."""

    async def get_by_subscription_id(self, subscription_id: int) -> _M | None:
        async with self.session_factory() as session:
            stmt = select(_M).where(_M.subscription_id == subscription_id)
            return (await session.execute(stmt)).scalars().first()

    async def get_by_subscription_id_in_org(
        self, subscription_id: int, org_id: str
    ) -> _M | None:
        """Lookup scoped to org_id — returns None unless the subscription
        exists AND belongs to org_id."""
        async with self.session_factory() as session:
            stmt = select(_M).where(
                _M.subscription_id == subscription_id,
                _M.tenant_id == org_id,
            )
            return (await session.execute(stmt)).scalars().first()

    async def subscription_belongs_to_org(
        self, subscription_id: int, org_id: str
    ) -> bool:
        """Lightweight existence check (no eager-loading) for tenant-ownership
        gates on write routes — True iff the subscription exists AND
        belongs to org_id."""
        async with self.session_factory() as session:
            stmt = select(_M.id).where(
                _M.subscription_id == subscription_id,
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
                registry=subscription_search(),
                request=request,
                ctx=ctx,
                tiebreak=_M.subscription_id,
            )
        logger.debug(
            "Subscriptions searched",
            extra={
                "event": "subscription.searched",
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

    async def delete(self, subscription_id: int) -> bool:
        async with self.session_factory() as session:
            stmt = select(_M).where(_M.subscription_id == subscription_id)
            subscription = (await session.execute(stmt)).scalars().first()
            if not subscription:
                return False
            try:
                await session.delete(subscription)
                await session.commit()
                return True
            except Exception:
                await session.rollback()
                raise
