"""AccountModel row -> FHIR R4 Account. The only
read-side mapper.

The resource is stored whole in AccountModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.account import AccountModel


def to_fhir_account(account: AccountModel) -> dict:
    return content_resource("Account", account.account_id, account)
