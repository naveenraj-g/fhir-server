"""ContractModel row -> FHIR R4 Contract. The only
read-side mapper.

The resource is stored whole in ContractModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.contract import ContractModel


def to_fhir_contract(contract: ContractModel) -> dict:
    return content_resource(
        "Contract",
        contract.contract_id,
        contract,
    )
