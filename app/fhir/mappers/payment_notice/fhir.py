"""PaymentNoticeModel row -> FHIR R4 PaymentNotice. The only
read-side mapper.

The resource is stored whole in PaymentNoticeModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.payment_notice import PaymentNoticeModel


def to_fhir_payment_notice(payment_notice: PaymentNoticeModel) -> dict:
    return content_resource(
        "PaymentNotice", payment_notice.payment_notice_id, payment_notice
    )
