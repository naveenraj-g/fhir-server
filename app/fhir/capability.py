"""
FHIR R4 CapabilityStatement (https://www.hl7.org/fhir/R4/capabilitystatement.html),
generated at request time — nothing is stored.

What a resource declares comes from its `SearchRegistry` (the same one that
drives parsing, SQL and the OpenAPI parameter list), so the statement can't
drift from what search actually accepts.

All 94 resources run on `app.fhir.search` and are listed (`SEARCH_REGISTRIES`
below), each when it is in `routes.enabled`. To add a resource: give it a
registry factory and add one line here.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from app.core.config import settings
from app.fhir.search import SearchParam, SearchRegistry
from app.fhir.versions import R4, R5, fhir_version, resources_in
from app.repository.account.search import account_search
from app.repository.activity_definition.search import activity_definition_search
from app.repository.adverse_event.search import adverse_event_search
from app.repository.allergy_intolerance.search import allergy_intolerance_search
from app.repository.appointment.search import appointment_search
from app.repository.appointment_response.search import appointment_response_search
from app.repository.audit_event.search import audit_event_search
from app.repository.basic.search import basic_search
from app.repository.body_structure.search import body_structure_search
from app.repository.care_plan.search import care_plan_search
from app.repository.care_team.search import care_team_search
from app.repository.charge_item.search import charge_item_search
from app.repository.charge_item_definition.search import (
    charge_item_definition_search,
)
from app.repository.claim.search import claim_search
from app.repository.claim_response.search import claim_response_search
from app.repository.clinical_impression.search import clinical_impression_search
from app.repository.communication.search import communication_search
from app.repository.communication_request.search import communication_request_search
from app.repository.composition.search import composition_search
from app.repository.condition.search import condition_search
from app.repository.consent.search import consent_search
from app.repository.contract.search import contract_search
from app.repository.coverage.search import coverage_search
from app.repository.coverage_eligibility_request.search import (
    coverage_eligibility_request_search,
)
from app.repository.coverage_eligibility_response.search import (
    coverage_eligibility_response_search,
)
from app.repository.detected_issue.search import detected_issue_search
from app.repository.device.search import device_search
from app.repository.device_definition.search import device_definition_search
from app.repository.device_metric.search import device_metric_search
from app.repository.device_request.search import device_request_search
from app.repository.device_use_statement.search import device_use_statement_search
from app.repository.diagnostic_report.search import diagnostic_report_search
from app.repository.document_manifest.search import document_manifest_search
from app.repository.document_reference.search import document_reference_search
from app.repository.encounter.search import encounter_search
from app.repository.endpoint.search import endpoint_search
from app.repository.episode_of_care.search import episode_of_care_search
from app.repository.explanation_of_benefit.search import explanation_of_benefit_search
from app.repository.family_member_history.search import family_member_history_search
from app.repository.flag.search import flag_search
from app.repository.goal.search import goal_search
from app.repository.group.search import group_search
from app.repository.healthcare_service.search import healthcare_service_search
from app.repository.imaging_study.search import imaging_study_search
from app.repository.immunization.search import immunization_search
from app.repository.immunization_evaluation.search import immunization_evaluation_search
from app.repository.immunization_recommendation.search import (
    immunization_recommendation_search,
)
from app.repository.insurance_plan.search import insurance_plan_search
from app.repository.invoice.search import invoice_search
from app.repository.library.search import library_search
from app.repository.linkage.search import linkage_search
from app.repository.list_resource.search import list_resource_search
from app.repository.location.search import location_search
from app.repository.measure.search import measure_search
from app.repository.measure_report.search import measure_report_search
from app.repository.media.search import media_search
from app.repository.medication.search import medication_search
from app.repository.medication_administration.search import (
    medication_administration_search,
)
from app.repository.medication_dispense.search import (
    medication_dispense_search,
)
from app.repository.medication_knowledge.search import medication_knowledge_search
from app.repository.medication_request.search import medication_request_search
from app.repository.medication_statement.search import medication_statement_search
from app.repository.message_header.search import message_header_search
from app.repository.nutrition_order.search import nutrition_order_search
from app.repository.observation.search import observation_search
from app.repository.observation_definition.search import observation_definition_search
from app.repository.organization.search import organization_search
from app.repository.organization_affiliation.search import (
    organization_affiliation_search,
)
from app.repository.patient.search import patient_search
from app.repository.payment_notice.search import payment_notice_search
from app.repository.payment_reconciliation.search import payment_reconciliation_search
from app.repository.person.search import person_search
from app.repository.plan_definition.search import plan_definition_search
from app.repository.practitioner.search import practitioner_search
from app.repository.practitioner_role.search import practitioner_role_search
from app.repository.procedure.search import procedure_search
from app.repository.provenance.search import provenance_search
from app.repository.questionnaire.search import questionnaire_search
from app.repository.questionnaire_response.search import questionnaire_response_search
from app.repository.related_person.search import related_person_search
from app.repository.request_group.search import request_group_search
from app.repository.research_study.search import research_study_search
from app.repository.research_subject.search import research_subject_search
from app.repository.risk_assessment.search import risk_assessment_search
from app.repository.schedule.search import schedule_search
from app.repository.service_request.search import service_request_search
from app.repository.slot.search import slot_search
from app.repository.specimen.search import specimen_search
from app.repository.specimen_definition.search import specimen_definition_search
from app.repository.subscription.search import subscription_search
from app.repository.substance.search import substance_search
from app.repository.supply_delivery.search import supply_delivery_search
from app.repository.supply_request.search import supply_request_search
from app.repository.task.search import task_search
from app.repository.vision_prescription.search import vision_prescription_search

# routes.enabled name -> registry factory.
SEARCH_REGISTRIES: dict[str, Callable[[], SearchRegistry]] = {
    "organization": organization_search,
    "location": location_search,
    "practitioner": practitioner_search,
    "healthcare_service": healthcare_service_search,
    "endpoint": endpoint_search,
    "practitioner_role": practitioner_role_search,
    "schedule": schedule_search,
    "care_plan": care_plan_search,
    "care_team": care_team_search,
    "document_reference": document_reference_search,
    "episode_of_care": episode_of_care_search,
    "medication_administration": medication_administration_search,
    "medication_dispense": medication_dispense_search,
    "medication_knowledge": medication_knowledge_search,
    "goal": goal_search,
    "flag": flag_search,
    "device": device_search,
    "substance": substance_search,
    "provenance": provenance_search,
    "composition": composition_search,
    "list_resource": list_resource_search,
    "audit_event": audit_event_search,
    "coverage": coverage_search,
    "claim": claim_search,
    "account": account_search,
    "basic": basic_search,
    "linkage": linkage_search,
    "contract": contract_search,
    "document_manifest": document_manifest_search,
    "message_header": message_header_search,
    "subscription": subscription_search,
    "research_subject": research_subject_search,
    "research_study": research_study_search,
    "library": library_search,
    "organization_affiliation": organization_affiliation_search,
    "person": person_search,
    "body_structure": body_structure_search,
    "vision_prescription": vision_prescription_search,
    "adverse_event": adverse_event_search,
    "supply_delivery": supply_delivery_search,
    "supply_request": supply_request_search,
    "request_group": request_group_search,
    "nutrition_order": nutrition_order_search,
    "device_metric": device_metric_search,
    "device_definition": device_definition_search,
    "device_use_statement": device_use_statement_search,
    "device_request": device_request_search,
    "media": media_search,
    "imaging_study": imaging_study_search,
    "payment_reconciliation": payment_reconciliation_search,
    "payment_notice": payment_notice_search,
    "insurance_plan": insurance_plan_search,
    "explanation_of_benefit": explanation_of_benefit_search,
    "invoice": invoice_search,
    "charge_item_definition": charge_item_definition_search,
    "charge_item": charge_item_search,
    "claim_response": claim_response_search,
    "coverage_eligibility_response": coverage_eligibility_response_search,
    "coverage_eligibility_request": coverage_eligibility_request_search,
    "consent": consent_search,
    "communication": communication_search,
    "activity_definition": activity_definition_search,
    "plan_definition": plan_definition_search,
    "observation_definition": observation_definition_search,
    "specimen_definition": specimen_definition_search,
    "measure": measure_search,
    "measure_report": measure_report_search,
    "communication_request": communication_request_search,
    "task": task_search,
    "medication_statement": medication_statement_search,
    "questionnaire": questionnaire_search,
    "questionnaire_response": questionnaire_response_search,
    "group": group_search,
    "medication": medication_search,
    "medication_request": medication_request_search,
    "service_request": service_request_search,
    "slot": slot_search,
    "specimen": specimen_search,
    "patient": patient_search,
    "appointment": appointment_search,
    "appointment_response": appointment_response_search,
    "encounter": encounter_search,
    "related_person": related_person_search,
    "allergy_intolerance": allergy_intolerance_search,
    "clinical_impression": clinical_impression_search,
    "condition": condition_search,
    "detected_issue": detected_issue_search,
    "diagnostic_report": diagnostic_report_search,
    "family_member_history": family_member_history_search,
    "immunization": immunization_search,
    "risk_assessment": risk_assessment_search,
    "immunization_evaluation": immunization_evaluation_search,
    "immunization_recommendation": immunization_recommendation_search,
    "observation": observation_search,
    "procedure": procedure_search,
}

# Interactions the Organization/Location/Practitioner/HealthcareService/Endpoint/PractitionerRole/Schedule routers implement.
# (No `update`/PUT, no `vread`, no history.)
_INTERACTIONS = ("read", "create", "patch", "delete", "search-type")
# Audit records are never changed or removed once written (R4 auditevent.html).
APPEND_ONLY_TYPES = frozenset({"AuditEvent"})
_APPEND_ONLY_INTERACTIONS = ("read", "create", "search-type")

_RESULT_PARAMS = (
    "_count (default %d, max %d; 0 = count only), _offset, _sort (multi-key, -desc), "
    "_total, _summary, _elements, _include / _revinclude (+ :iterate)"
)


def _param_documentation(param: SearchParam) -> str:
    doc = param.description
    mods = sorted(m for m in param.modifiers if m != "missing")
    if "missing" in param.modifiers:
        mods.append("missing")
    if mods:
        doc += " Modifiers: " + ", ".join(f":{m}" for m in mods) + "."
    if param.targets:
        doc += " Targets: " + ", ".join(param.targets) + "."
    if param.chain_targets:
        doc += f" Chaining: {param.name}.<param> on {', '.join(param.chain_targets)}."
    if param.sort is not None:
        doc += " Sortable."
    return doc


# Search parameters this server defines beyond what HL7 lists for the resource, on purpose.
#   ChargeItemDefinition.instance - R5 defines no search parameter for `instance`; finding the
#   definitions that apply to a given service, medication or device is what the element is for.
SERVER_DEFINED_PARAMETERS = frozenset({("ChargeItemDefinition", "instance")})


def _search_param(resource_type: str, param: SearchParam) -> dict:
    # Common (Resource-level) parameters carry the `Resource-` definition.
    owner = "Resource" if param.name in ("_id", "_lastUpdated") else resource_type
    base = (
        "https://fhir-server.dev/fhir/SearchParameter"
        if (resource_type, param.name) in SERVER_DEFINED_PARAMETERS
        else "http://hl7.org/fhir/SearchParameter"
    )
    return {
        "name": param.name,
        "definition": f"{base}/{owner}-{param.name.lstrip('_')}",
        "type": param.type,
        "documentation": _param_documentation(param),
    }


def _include_strings(targets) -> list[str]:
    return [f"{t.source}:{t.param}" for t in targets]


def _resource_entry(resource_type: str, registry: SearchRegistry) -> dict:
    version = fhir_version(resource_type)
    entry = {
        "type": resource_type,
        "profile": f"http://hl7.org/fhir/StructureDefinition/{resource_type}"
        + ("" if version == R4 else f"|{version}"),
        "interaction": [
            {"code": code}
            for code in (
                _APPEND_ONLY_INTERACTIONS
                if resource_type in APPEND_ONLY_TYPES
                else _INTERACTIONS
            )
        ],
        "versioning": "no-version",
        "conditionalCreate": False,
        "conditionalUpdate": False,
        "conditionalDelete": "not-supported",
        "searchParam": [
            _search_param(resource_type, p) for p in registry.params.values()
        ],
    }
    if version != R4:
        # `fhirVersion` above is R4's: a resource served in another release says so here.
        entry["documentation"] = (
            f"This resource is served in FHIR {version} (not the server's R4): its elements, "
            f"search parameters and validation follow that release's definition "
            f"(https://hl7.org/fhir/R{version[0]}/{resource_type.lower()}.html). Every "
            f"served instance names the release in meta.profile."
        )
    if registry.includes:
        entry["searchInclude"] = _include_strings(registry.includes)
    if registry.all_revincludes:
        entry["searchRevInclude"] = _include_strings(registry.all_revincludes)
    return entry


def build_capability_statement(base_url: str) -> dict:
    enabled = set(settings.routes.enabled)
    resources = []
    for name, factory in SEARCH_REGISTRIES.items():
        if name not in enabled:
            continue
        registry = factory()
        resources.append(_resource_entry(registry.resource_type, registry))
    resources.sort(key=lambda r: r["type"])

    return {
        "resourceType": "CapabilityStatement",
        "status": "active",
        "date": datetime.now(UTC).strftime("%Y-%m-%d"),
        "publisher": settings.app.title,
        "kind": "instance",
        "software": {"name": settings.app.title, "version": settings.app.version},
        "implementation": {"description": settings.app.title, "url": base_url},
        "fhirVersion": "4.0.1",
        "format": ["application/fhir+json"],
        "rest": [
            {
                "mode": "server",
                "documentation": (
                    "Search results parameters: "
                    + _RESULT_PARAMS
                    % (settings.pagination.default_limit, settings.pagination.max_limit)
                    + ". Unknown search parameters are ignored and reported in the Bundle "
                    "(400 with `Prefer: handling=strict`). Every resource this server has "
                    "enabled is listed, with all of its search parameters. The server speaks "
                    "FHIR R4 except for the resources whose entry below says otherwise "
                    f"({', '.join(resources_in(R5))}: R5)."
                ),
                "resource": resources,
            }
        ],
    }
