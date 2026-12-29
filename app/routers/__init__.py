import inspect
import sys

from fastapi import APIRouter

# Every resource router module this server can mount. Every module is always
# imported (cheap, no side effects) — only *mounting* is conditional on
# configs/routes.yaml, resolved via discover_routers() at startup (see
# app/main.py's lifespan). Adding a new resource means adding one more
# `<name>,` entry below — nothing else to register (mirrors txtai's
# api/routers/__init__.py + api/application.py's apirouters() pattern).
#
# Trimmed down to Organization/Location/HealthcareService only — every other
# resource was deleted to rebuild from scratch against the now-settled
# tenant_id/coding-list/location_pk-style conventions, one resource at a
# time, rather than carrying forward drifted code. See git history for the
# deleted implementations if a past version is ever needed for reference.
from . import account as account
from . import activity_definition as activity_definition
from . import adverse_event as adverse_event
from . import allergy_intolerance as allergy_intolerance
from . import appointment as appointment
from . import appointment_response as appointment_response
from . import audit_event as audit_event
from . import body_structure as body_structure
from . import care_plan as care_plan
from . import care_team as care_team
from . import charge_item as charge_item
from . import charge_item_definition as charge_item_definition
from . import claim as claim
from . import basic as basic
from . import claim_response as claim_response
from . import clinical_impression as clinical_impression
from . import communication as communication
from . import communication_request as communication_request
from . import composition as composition
from . import condition as condition
from . import consent as consent
from . import contract as contract
from . import coverage as coverage
from . import coverage_eligibility_request as coverage_eligibility_request
from . import coverage_eligibility_response as coverage_eligibility_response
from . import detected_issue as detected_issue
from . import device as device
from . import device_definition as device_definition
from . import device_metric as device_metric
from . import device_request as device_request
from . import device_use_statement as device_use_statement
from . import diagnostic_report as diagnostic_report
from . import document_manifest as document_manifest
from . import document_reference as document_reference
from . import encounter as encounter
from . import endpoint as endpoint
from . import episode_of_care as episode_of_care
from . import explanation_of_benefit as explanation_of_benefit
from . import family_member_history as family_member_history
from . import fhir_profile as fhir_profile
from . import flag as flag
from . import goal as goal
from . import group as group
from . import healthcare_service as healthcare_service
from . import imaging_study as imaging_study
from . import immunization as immunization
from . import immunization_evaluation as immunization_evaluation
from . import immunization_recommendation as immunization_recommendation
from . import insurance_plan as insurance_plan
from . import invoice as invoice
from . import library as library
from . import linkage as linkage
from . import list_resource as list_resource
from . import location as location
from . import measure as measure
from . import measure_report as measure_report
from . import media as media
from . import medication as medication
from . import medication_administration as medication_administration
from . import medication_dispense as medication_dispense
from . import medication_knowledge as medication_knowledge
from . import medication_request as medication_request
from . import medication_statement as medication_statement
from . import message_header as message_header
from . import nutrition_order as nutrition_order
from . import observation as observation
from . import observation_definition as observation_definition
from . import organization as organization
from . import organization_affiliation as organization_affiliation
from . import patient as patient
from . import payment_notice as payment_notice
from . import payment_reconciliation as payment_reconciliation
from . import person as person
from . import plan_definition as plan_definition
from . import practitioner as practitioner
from . import practitioner_role as practitioner_role
from . import procedure as procedure
from . import provenance as provenance
from . import questionnaire as questionnaire
from . import questionnaire_response as questionnaire_response
from . import related_person as related_person
from . import request_group as request_group
from . import research_study as research_study
from . import research_subject as research_subject
from . import risk_assessment as risk_assessment
from . import schedule as schedule
from . import service_request as service_request
from . import slot as slot
from . import specimen as specimen
from . import specimen_definition as specimen_definition
from . import subscription as subscription
from . import substance as substance
from . import supply_delivery as supply_delivery
from . import supply_request as supply_request
from . import task as task
from . import vision_prescription as vision_prescription

__all__ = [
    "account",
    "basic",
    "activity_definition",
    "adverse_event",
    "allergy_intolerance",
    "appointment",
    "appointment_response",
    "audit_event",
    "body_structure",
    "care_plan",
    "care_team",
    "charge_item",
    "charge_item_definition",
    "claim",
    "claim_response",
    "clinical_impression",
    "communication",
    "communication_request",
    "composition",
    "condition",
    "consent",
    "contract",
    "coverage",
    "coverage_eligibility_request",
    "coverage_eligibility_response",
    "detected_issue",
    "device",
    "device_definition",
    "device_metric",
    "device_request",
    "device_use_statement",
    "diagnostic_report",
    "discover_routers",
    "document_manifest",
    "document_reference",
    "encounter",
    "endpoint",
    "episode_of_care",
    "explanation_of_benefit",
    "family_member_history",
    "fhir_profile",
    "flag",
    "goal",
    "group",
    "healthcare_service",
    "imaging_study",
    "immunization",
    "immunization_evaluation",
    "immunization_recommendation",
    "insurance_plan",
    "invoice",
    "library",
    "linkage",
    "list_resource",
    "location",
    "measure",
    "measure_report",
    "media",
    "medication",
    "medication_administration",
    "medication_dispense",
    "medication_knowledge",
    "medication_request",
    "medication_statement",
    "message_header",
    "nutrition_order",
    "observation",
    "observation_definition",
    "organization",
    "organization_affiliation",
    "patient",
    "payment_notice",
    "payment_reconciliation",
    "person",
    "plan_definition",
    "practitioner",
    "practitioner_role",
    "procedure",
    "provenance",
    "questionnaire",
    "questionnaire_response",
    "related_person",
    "request_group",
    "research_study",
    "research_subject",
    "risk_assessment",
    "schedule",
    "service_request",
    "slot",
    "specimen",
    "specimen_definition",
    "subscription",
    "substance",
    "supply_delivery",
    "supply_request",
    "task",
    "vision_prescription",
]


def discover_routers() -> dict[str, APIRouter]:
    """Returns the module-level `router: APIRouter` for every name in this
    module's own `__all__` — mirrors txtai's api/application.py::apirouters().
    Each router already carries its own prefix/tags (set at construction in
    the resource's own module/package), so mounting is just
    `app.include_router(router)` — no separate prefix/tag table to keep in
    sync.

    Deliberately NOT a blanket `inspect.getmembers(here, inspect.ismodule)`
    scan of this package's whole namespace, even though that looks
    equivalent at first glance — Python's import machinery binds ANY
    submodule anyone imports anywhere (e.g. main.py's
    `from app.routers.terminology import router as ...`) onto this package
    object as a side effect, regardless of whether it's re-exported here.
    A blanket scan would see those too, and if a name like "terminology"
    ever also appeared in configs/config.yaml's routes.enabled (exactly
    what making it independently toggleable requires), this function would
    hand it back to mount_routers() for a SECOND, duplicate mount on top of
    its own separate app.include_router() call in main.py — confirmed the
    hard way via duplicate-operation-id warnings at startup. Restricting to
    __all__ is what actually keeps this scoped to the resources meant to be
    mounted together under one shared /api/fhir/v1 prefix."""
    here = sys.modules[__name__]
    result: dict[str, APIRouter] = {}
    for name in __all__:
        if name == "discover_routers":
            continue
        mod = getattr(here, name, None)
        if inspect.ismodule(mod) and isinstance(
            getattr(mod, "router", None), APIRouter
        ):
            result[name] = mod.router
    return result
