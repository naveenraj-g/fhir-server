"""PaymentReconciliationModel row -> FHIR R4 PaymentReconciliation. The only
read-side mapper.

The resource is stored whole in PaymentReconciliationModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.payment_reconciliation import PaymentReconciliationModel


def to_fhir_payment_reconciliation(
    payment_reconciliation: PaymentReconciliationModel,
) -> dict:
    return content_resource(
        "PaymentReconciliation",
        payment_reconciliation.payment_reconciliation_id,
        payment_reconciliation,
    )
