"""InvoiceModel row -> FHIR R4 Invoice. The only
read-side mapper.

The resource is stored whole in InvoiceModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.invoice import InvoiceModel


def to_fhir_invoice(invoice: InvoiceModel) -> dict:
    return content_resource("Invoice", invoice.invoice_id, invoice)
