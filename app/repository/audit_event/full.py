from app.core.logging import get_logger
from app.models.audit_event import AuditEventModel
from app.repository._reference_check import validate_local_references

from ._indexer import index_columns, index_rows

logger = get_logger(__name__)

# Never stored in `content` — stamped on at read time from the row.
_SERVER_MANAGED = ("resourceType", "id", "meta")


def _storable(document: dict) -> dict:
    return {k: v for k, v in document.items() if k not in _SERVER_MANAGED}


class _FullMixin:
    """The only write: AuditEvent is append-only. It takes the full, already-validated FHIR
    AuditEvent document, stores it verbatim in `content` and builds the search index from it
    (see _indexer.py)."""

    async def create_full(
        self,
        document: dict,
        org_id: str,
        created_by: str | None = None,
    ) -> AuditEventModel:
        async with self.session_factory() as session:
            await validate_local_references(session, org_id, document)
            audit_event = AuditEventModel(
                tenant_id=org_id,
                created_by=created_by,
                content=_storable(document),
                **index_columns(document),
                **index_rows(document),
            )
            session.add(audit_event)
            try:
                await session.commit()
                await session.refresh(audit_event)
            except Exception:
                await session.rollback()
                raise
            return audit_event
