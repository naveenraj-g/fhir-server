from sqlalchemy import select

from app.core.logging import get_logger
from app.models.payment_reconciliation import PaymentReconciliationModel
from app.repository._reference_check import validate_local_references

from ._indexer import index_columns, index_rows
from ._shared import INDEX_RELATIONSHIPS, _with_relationships

logger = get_logger(__name__)

# Never stored in `content` — stamped on at read time from the row.
_SERVER_MANAGED = ("resourceType", "id", "meta")


def _storable(document: dict) -> dict:
    return {k: v for k, v in document.items() if k not in _SERVER_MANAGED}


class _FullMixin:
    """Writes. Both take the full, already-validated FHIR PaymentReconciliation
    document: it is stored verbatim in `content`, and the search index is
    rebuilt from it (see _indexer.py)."""

    async def create_full(
        self,
        document: dict,
        org_id: str,
        created_by: str | None = None,
    ) -> PaymentReconciliationModel:
        async with self.session_factory() as session:
            await validate_local_references(session, org_id, document)
            payment_reconciliation = PaymentReconciliationModel(
                tenant_id=org_id,
                created_by=created_by,
                content=_storable(document),
                **index_columns(document),
                **index_rows(document),
            )
            session.add(payment_reconciliation)
            try:
                await session.commit()
                await session.refresh(payment_reconciliation)
            except Exception:
                await session.rollback()
                raise
            return payment_reconciliation

    async def patch_full(
        self,
        payment_reconciliation_id: int,
        document: dict,
        updated_by: str | None = None,
    ) -> PaymentReconciliationModel | None:
        """`document` is the resource as it should look *after* the patch
        (the service merges the patch onto the current content and validates
        the result). The stored content is replaced and every index row
        rebuilt."""
        async with self.session_factory() as session:
            stmt = _with_relationships(
                select(PaymentReconciliationModel).where(
                    PaymentReconciliationModel.payment_reconciliation_id
                    == payment_reconciliation_id
                )
            )
            payment_reconciliation = (await session.execute(stmt)).scalars().first()
            if not payment_reconciliation:
                return None

            await validate_local_references(
                session, payment_reconciliation.tenant_id, document
            )

            payment_reconciliation.content = _storable(document)
            for column, value in index_columns(document).items():
                setattr(payment_reconciliation, column, value)
            rows = index_rows(document)
            for rel in INDEX_RELATIONSHIPS:
                setattr(payment_reconciliation, rel, rows[rel])
            if updated_by is not None:
                payment_reconciliation.updated_by = updated_by

            try:
                await session.commit()
                await session.refresh(payment_reconciliation)
            except Exception:
                await session.rollback()
                raise
            return payment_reconciliation
