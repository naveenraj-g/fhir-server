"""GET /api/fhir/v1/metadata — the generated CapabilityStatement."""

import pytest

from app.core.config import settings
from app.fhir.capability import APPEND_ONLY_TYPES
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

URL = "/api/fhir/v1/metadata"


async def _statement(client) -> dict:
    r = await client.get(URL)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/fhir+json")
    return r.json()


async def test_statement_basics(client):
    cs = await _statement(client)
    assert cs["resourceType"] == "CapabilityStatement"
    assert cs["fhirVersion"] == "4.0.1"
    assert cs["kind"] == "instance"
    assert cs["status"] == "active"
    assert cs["rest"][0]["mode"] == "server"


async def test_search_params_match_registries(client):
    cs = await _statement(client)
    by_type = {r["type"]: r for r in cs["rest"][0]["resource"]}
    expected = {
        "organization": ("Organization", organization_search()),
        "location": ("Location", location_search()),
        "practitioner": ("Practitioner", practitioner_search()),
        "healthcare_service": ("HealthcareService", healthcare_service_search()),
        "endpoint": ("Endpoint", endpoint_search()),
        "practitioner_role": ("PractitionerRole", practitioner_role_search()),
        "schedule": ("Schedule", schedule_search()),
        "care_plan": ("CarePlan", care_plan_search()),
        "care_team": ("CareTeam", care_team_search()),
        "document_reference": ("DocumentReference", document_reference_search()),
        "episode_of_care": ("EpisodeOfCare", episode_of_care_search()),
        "medication_administration": (
            "MedicationAdministration",
            medication_administration_search(),
        ),
        "medication_dispense": (
            "MedicationDispense",
            medication_dispense_search(),
        ),
        "goal": ("Goal", goal_search()),
        "flag": ("Flag", flag_search()),
        "device": ("Device", device_search()),
        "substance": ("Substance", substance_search()),
        "provenance": ("Provenance", provenance_search()),
        "composition": ("Composition", composition_search()),
        "list_resource": ("List", list_resource_search()),
        "coverage": ("Coverage", coverage_search()),
        "claim": ("Claim", claim_search()),
        "account": ("Account", account_search()),
        "message_header": ("MessageHeader", message_header_search()),
        "document_manifest": ("DocumentManifest", document_manifest_search()),
        "contract": ("Contract", contract_search()),
        "linkage": ("Linkage", linkage_search()),
        "basic": ("Basic", basic_search()),
        "subscription": ("Subscription", subscription_search()),
        "research_subject": ("ResearchSubject", research_subject_search()),
        "research_study": ("ResearchStudy", research_study_search()),
        "library": ("Library", library_search()),
        "organization_affiliation": (
            "OrganizationAffiliation",
            organization_affiliation_search(),
        ),
        "person": ("Person", person_search()),
        "body_structure": ("BodyStructure", body_structure_search()),
        "vision_prescription": ("VisionPrescription", vision_prescription_search()),
        "adverse_event": ("AdverseEvent", adverse_event_search()),
        "supply_delivery": ("SupplyDelivery", supply_delivery_search()),
        "supply_request": ("SupplyRequest", supply_request_search()),
        "request_group": ("RequestGroup", request_group_search()),
        "nutrition_order": ("NutritionOrder", nutrition_order_search()),
        "device_metric": ("DeviceMetric", device_metric_search()),
        "device_definition": ("DeviceDefinition", device_definition_search()),
        "device_use_statement": ("DeviceUseStatement", device_use_statement_search()),
        "device_request": ("DeviceRequest", device_request_search()),
        "media": ("Media", media_search()),
        "imaging_study": ("ImagingStudy", imaging_study_search()),
        "payment_reconciliation": (
            "PaymentReconciliation",
            payment_reconciliation_search(),
        ),
        "payment_notice": ("PaymentNotice", payment_notice_search()),
        "insurance_plan": ("InsurancePlan", insurance_plan_search()),
        "explanation_of_benefit": (
            "ExplanationOfBenefit",
            explanation_of_benefit_search(),
        ),
        "invoice": ("Invoice", invoice_search()),
        "charge_item_definition": (
            "ChargeItemDefinition",
            charge_item_definition_search(),
        ),
        "charge_item": ("ChargeItem", charge_item_search()),
        "claim_response": ("ClaimResponse", claim_response_search()),
        "coverage_eligibility_response": (
            "CoverageEligibilityResponse",
            coverage_eligibility_response_search(),
        ),
        "coverage_eligibility_request": (
            "CoverageEligibilityRequest",
            coverage_eligibility_request_search(),
        ),
        "audit_event": ("AuditEvent", audit_event_search()),
        "consent": ("Consent", consent_search()),
        "communication": ("Communication", communication_search()),
        "activity_definition": (
            "ActivityDefinition",
            activity_definition_search(),
        ),
        "plan_definition": ("PlanDefinition", plan_definition_search()),
        "observation_definition": (
            "ObservationDefinition",
            observation_definition_search(),
        ),
        "specimen_definition": (
            "SpecimenDefinition",
            specimen_definition_search(),
        ),
        "measure": ("Measure", measure_search()),
        "measure_report": ("MeasureReport", measure_report_search()),
        "communication_request": (
            "CommunicationRequest",
            communication_request_search(),
        ),
        "task": ("Task", task_search()),
        "medication_knowledge": (
            "MedicationKnowledge",
            medication_knowledge_search(),
        ),
        "medication_statement": ("MedicationStatement", medication_statement_search()),
        "questionnaire": ("Questionnaire", questionnaire_search()),
        "questionnaire_response": (
            "QuestionnaireResponse",
            questionnaire_response_search(),
        ),
        "group": ("Group", group_search()),
        "medication": ("Medication", medication_search()),
        "medication_request": ("MedicationRequest", medication_request_search()),
        "service_request": ("ServiceRequest", service_request_search()),
        "slot": ("Slot", slot_search()),
        "specimen": ("Specimen", specimen_search()),
        "patient": ("Patient", patient_search()),
        "appointment": ("Appointment", appointment_search()),
        "appointment_response": ("AppointmentResponse", appointment_response_search()),
        "encounter": ("Encounter", encounter_search()),
        "related_person": ("RelatedPerson", related_person_search()),
        "allergy_intolerance": ("AllergyIntolerance", allergy_intolerance_search()),
        "clinical_impression": ("ClinicalImpression", clinical_impression_search()),
        "condition": ("Condition", condition_search()),
        "detected_issue": ("DetectedIssue", detected_issue_search()),
        "diagnostic_report": ("DiagnosticReport", diagnostic_report_search()),
        "family_member_history": (
            "FamilyMemberHistory",
            family_member_history_search(),
        ),
        "immunization": ("Immunization", immunization_search()),
        "risk_assessment": ("RiskAssessment", risk_assessment_search()),
        "immunization_evaluation": (
            "ImmunizationEvaluation",
            immunization_evaluation_search(),
        ),
        "immunization_recommendation": (
            "ImmunizationRecommendation",
            immunization_recommendation_search(),
        ),
        "observation": ("Observation", observation_search()),
        "procedure": ("Procedure", procedure_search()),
    }
    enabled = {k: v for k, v in expected.items() if k in settings.routes.enabled}
    assert set(by_type) == {t for t, _ in enabled.values()}  # only what is mounted
    for rtype, registry in enabled.values():
        entry = by_type[rtype]
        assert {p["name"] for p in entry["searchParam"]} == set(registry.params)
        interactions = {"read", "create", "patch", "delete", "search-type"}
        if rtype in APPEND_ONLY_TYPES:
            interactions -= {"patch", "delete"}
        assert interactions == {i["code"] for i in entry["interaction"]}


async def test_includes_and_param_types(client):
    cs = await _statement(client)
    by_type = {r["type"]: r for r in cs["rest"][0]["resource"]}
    assert "Organization:partof" in by_type["Organization"]["searchInclude"]
    assert "Location:organization" in by_type["Organization"]["searchRevInclude"]
    if "location" not in settings.routes.enabled:
        pytest.skip("location router not enabled in configs/config.yaml")
    loc = {p["name"]: p for p in by_type["Location"]["searchParam"]}
    assert loc["near"]["type"] == "special"
    assert loc["_id"]["definition"] == "http://hl7.org/fhir/SearchParameter/Resource-id"
    assert loc["address-city"]["definition"].endswith("/Location-address-city")


async def test_resource_served_in_r5_says_so(client):
    """ChargeItemDefinition is the one resource served in FHIR R5; the statement's own
    `fhirVersion` is R4's, so the resource's entry names its release."""
    if "charge_item_definition" not in settings.routes.enabled:
        pytest.skip("charge_item_definition router not enabled in configs/config.yaml")
    cs = await _statement(client)
    by_type = {r["type"]: r for r in cs["rest"][0]["resource"]}
    entry = by_type["ChargeItemDefinition"]
    assert (
        entry["profile"]
        == "http://hl7.org/fhir/StructureDefinition/ChargeItemDefinition|5.0.0"
    )
    assert "FHIR 5.0.0" in entry["documentation"]
    assert "R5" in cs["rest"][0]["documentation"]
    params = {p["name"]: p for p in entry["searchParam"]}
    # `instance` is this server's own parameter, so it points at this server's definition
    assert params["instance"]["definition"].startswith("https://fhir-server.dev/")
    assert params["effective"]["definition"].startswith("http://hl7.org/fhir/")
    assert "ChargeItemDefinition:instance" in entry["searchInclude"]
    assert "documentation" not in by_type["Organization"]
    assert by_type["Organization"]["profile"].endswith("/Organization")
    # the seven resources an instance can name declare the reverse include
    for target in (
        "Medication",
        "Substance",
        "Device",
        "DeviceDefinition",
        "ActivityDefinition",
        "PlanDefinition",
        "HealthcareService",
    ):
        if target in by_type:
            assert (
                "ChargeItemDefinition:instance" in by_type[target]["searchRevInclude"]
            )
