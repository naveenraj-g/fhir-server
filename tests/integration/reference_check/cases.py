"""One minimal, valid create body per rebuilt resource - the table the generic reference-check
tests run over.

Adding a resource to the server means adding a row here: `test_every_checkable_type_has_a_case`
fails until it has one, so a new resource cannot ship without being covered by the generic
dangling-reference test.

Each entry is (route, async factory(client) -> body). Most bodies point their required references
at absolute URLs (not existence-checked); the few that need a real row (a Slot's Schedule) create it.
"""

import re

from tests.integration.account.support import account_body
from tests.integration.activity_definition.support import (
    activity_definition_body,
)
from tests.integration.adverse_event.support import event_body as adverse_event_body
from tests.integration.allergy_intolerance.support import allergy_body
from tests.integration.appointment.support import appointment_body
from tests.integration.appointment_response.support import response_body
from tests.integration.audit_event.support import audit_event_body
from tests.integration.basic.support import basic_body
from tests.integration.body_structure.support import body_structure_body
from tests.integration.care_plan.support import care_plan_body
from tests.integration.care_team.support import care_team_body
from tests.integration.charge_item.support import charge_item_body
from tests.integration.charge_item_definition.support import definition_body
from tests.integration.claim.support import claim_body
from tests.integration.claim_response.support import claim_response_body
from tests.integration.clinical_impression.support import impression_body
from tests.integration.communication.support import communication_body
from tests.integration.communication_request.support import (
    communication_request_body,
)
from tests.integration.composition.support import composition_body
from tests.integration.condition.support import condition_body
from tests.integration.consent.support import consent_body
from tests.integration.contract.support import contract_body
from tests.integration.coverage.support import coverage_body
from tests.integration.coverage_eligibility_request.support import request_body
from tests.integration.coverage_eligibility_response.support import (
    response_body as eligibility_response_body,
)
from tests.integration.detected_issue.support import issue_body
from tests.integration.device.support import device_body
from tests.integration.device_definition.support import (
    definition_body as device_definition_body,
)
from tests.integration.device_metric.support import metric_body as device_metric_body
from tests.integration.device_request.support import request_body as device_request_body
from tests.integration.device_use_statement.support import (
    statement_body as device_use_statement_body,
)
from tests.integration.diagnostic_report.support import report_body
from tests.integration.document_manifest.support import (
    manifest_body as document_manifest_body,
)
from tests.integration.document_reference.support import document_body
from tests.integration.encounter.support import encounter_body
from tests.integration.endpoint.support import MINIMAL as ENDPOINT
from tests.integration.episode_of_care.support import episode_body
from tests.integration.explanation_of_benefit.support import eob_body
from tests.integration.family_member_history.support import history_body
from tests.integration.flag.support import flag_body
from tests.integration.goal.support import goal_body
from tests.integration.group.support import group_body
from tests.integration.healthcare_service.support import MINIMAL as HEALTHCARE_SERVICE
from tests.integration.imaging_study.support import study_body
from tests.integration.immunization.support import immunization_body
from tests.integration.immunization_evaluation.support import evaluation_body
from tests.integration.immunization_recommendation.support import recommendation_body
from tests.integration.insurance_plan.support import plan_body
from tests.integration.invoice.support import invoice_body
from tests.integration.library.support import library_body
from tests.integration.linkage.support import linkage_body
from tests.integration.list_resource.support import list_body
from tests.integration.location.support import MINIMAL as LOCATION
from tests.integration.measure.support import measure_body
from tests.integration.measure_report.support import measure_report_body
from tests.integration.media.support import media_body
from tests.integration.medication.support import medication_body
from tests.integration.medication_administration.support import (
    medication_administration_body,
)
from tests.integration.medication_dispense.support import (
    medication_dispense_body,
)
from tests.integration.medication_knowledge.support import (
    medication_knowledge_body,
)
from tests.integration.medication_request.support import medication_request_body
from tests.integration.medication_statement.support import (
    medication_statement_body,
)
from tests.integration.message_header.support import header_body as message_header_body
from tests.integration.nutrition_order.support import order_body as nutrition_order_body
from tests.integration.observation.support import observation_body
from tests.integration.observation_definition.support import (
    observation_definition_body,
)
from tests.integration.organization.support import MINIMAL as ORGANIZATION
from tests.integration.organization_affiliation.support import affiliation_body
from tests.integration.patient.support import MINIMAL as PATIENT
from tests.integration.payment_notice.support import notice_body
from tests.integration.payment_reconciliation.support import reconciliation_body
from tests.integration.person.support import person_body
from tests.integration.plan_definition.support import plan_definition_body
from tests.integration.practitioner.support import MINIMAL as PRACTITIONER
from tests.integration.practitioner_role.support import MINIMAL as PRACTITIONER_ROLE
from tests.integration.procedure.support import procedure_body
from tests.integration.provenance.support import provenance_body
from tests.integration.questionnaire_response.support import questionnaire_response_body
from tests.integration.related_person.support import related_person_body
from tests.integration.request_group.support import group_body as request_group_body
from tests.integration.research_study.support import (
    study_body as research_study_body,
)
from tests.integration.research_subject.support import (
    subject_body as research_subject_body,
)
from tests.integration.risk_assessment.support import assessment_body
from tests.integration.schedule.support import create_schedule
from tests.integration.service_request.support import service_request_body
from tests.integration.slot.support import slot_body
from tests.integration.specimen.support import specimen_body
from tests.integration.specimen_definition.support import (
    specimen_definition_body,
)
from tests.integration.subscription.support import subscription_body
from tests.integration.substance.support import substance_body
from tests.integration.supply_delivery.support import (
    delivery_body as supply_delivery_body,
)
from tests.integration.supply_request.support import supply_body as supply_request_body
from tests.integration.task.support import task_body
from tests.integration.vision_prescription.support import (
    prescription_body as vision_prescription_body,
)

API = "/api/fhir/v1"
EXTERNAL_ACTOR = {"reference": "https://other.example.org/fhir/Patient/1"}


def _fixed(body):
    async def make(client):
        return dict(body() if callable(body) else body)

    return make


async def _slot(client):
    return slot_body(await create_schedule(client))


CASES = {
    "AllergyIntolerance": (f"{API}/allergy-intolerances", _fixed(allergy_body)),
    "Appointment": (f"{API}/appointments", _fixed(appointment_body)),
    "AppointmentResponse": (f"{API}/appointment-responses", _fixed(response_body)),
    "CarePlan": (f"{API}/care-plans", _fixed(care_plan_body)),
    "CareTeam": (f"{API}/care-teams", _fixed(care_team_body)),
    "ClinicalImpression": (f"{API}/clinical-impressions", _fixed(impression_body)),
    "Condition": (f"{API}/conditions", _fixed(condition_body)),
    "DetectedIssue": (f"{API}/detected-issues", _fixed(issue_body)),
    "DiagnosticReport": (f"{API}/diagnostic-reports", _fixed(report_body)),
    "DocumentReference": (f"{API}/document-references", _fixed(document_body)),
    "Encounter": (f"{API}/encounters", _fixed(encounter_body)),
    "Endpoint": (f"{API}/endpoints", _fixed(ENDPOINT)),
    "EpisodeOfCare": (f"{API}/episodes-of-care", _fixed(episode_body)),
    "FamilyMemberHistory": (f"{API}/family-member-histories", _fixed(history_body)),
    "Group": (f"{API}/groups", _fixed(group_body)),
    "HealthcareService": (f"{API}/healthcare-services", _fixed(HEALTHCARE_SERVICE)),
    "Immunization": (f"{API}/immunizations", _fixed(immunization_body)),
    "ImmunizationEvaluation": (
        f"{API}/immunization-evaluations",
        _fixed(evaluation_body),
    ),
    "ImmunizationRecommendation": (
        f"{API}/immunization-recommendations",
        _fixed(recommendation_body),
    ),
    "Location": (f"{API}/locations", _fixed(LOCATION)),
    "Medication": (f"{API}/medications", _fixed(medication_body)),
    "MedicationRequest": (
        f"{API}/medication-requests",
        _fixed(medication_request_body),
    ),
    "Observation": (f"{API}/observations", _fixed(observation_body)),
    "Organization": (f"{API}/organizations", _fixed(ORGANIZATION)),
    "Patient": (f"{API}/patients", _fixed(PATIENT)),
    "Practitioner": (f"{API}/practitioners", _fixed(PRACTITIONER)),
    "PractitionerRole": (f"{API}/practitioner-roles", _fixed(PRACTITIONER_ROLE)),
    "Procedure": (f"{API}/procedures", _fixed(procedure_body)),
    "Questionnaire": (f"{API}/questionnaires", _fixed({"status": "draft"})),
    "MedicationDispense": (
        f"{API}/medication-dispenses",
        _fixed(medication_dispense_body),
    ),
    "MedicationAdministration": (
        f"{API}/medication-administrations",
        _fixed(medication_administration_body),
    ),
    "Goal": (f"{API}/goals", _fixed(goal_body)),
    "Flag": (f"{API}/flags", _fixed(flag_body)),
    "Device": (f"{API}/devices", _fixed(device_body)),
    "Substance": (f"{API}/substances", _fixed(substance_body)),
    "Provenance": (f"{API}/provenances", _fixed(provenance_body)),
    "Composition": (f"{API}/compositions", _fixed(composition_body)),
    "List": (f"{API}/lists", _fixed(list_body)),
    "Coverage": (f"{API}/coverages", _fixed(coverage_body)),
    "CoverageEligibilityRequest": (
        f"{API}/coverage-eligibility-requests",
        _fixed(request_body),
    ),
    "AuditEvent": (f"{API}/audit-events", _fixed(audit_event_body)),
    "Consent": (f"{API}/consents", _fixed(consent_body)),
    "Measure": (f"{API}/measures", _fixed(measure_body)),
    "MeasureReport": (f"{API}/measure-reports", _fixed(measure_report_body)),
    "SpecimenDefinition": (
        f"{API}/specimen-definitions",
        _fixed(specimen_definition_body),
    ),
    "ObservationDefinition": (
        f"{API}/observation-definitions",
        _fixed(observation_definition_body),
    ),
    "PlanDefinition": (
        f"{API}/plan-definitions",
        _fixed(plan_definition_body),
    ),
    "ActivityDefinition": (
        f"{API}/activity-definitions",
        _fixed(activity_definition_body),
    ),
    "Communication": (f"{API}/communications", _fixed(communication_body)),
    "CommunicationRequest": (
        f"{API}/communication-requests",
        _fixed(communication_request_body),
    ),
    "Task": (f"{API}/tasks", _fixed(task_body)),
    "MedicationKnowledge": (
        f"{API}/medication-knowledge",
        _fixed(medication_knowledge_body),
    ),
    "MedicationStatement": (
        f"{API}/medication-statements",
        _fixed(medication_statement_body),
    ),
    "QuestionnaireResponse": (
        f"{API}/questionnaire-responses",
        _fixed(questionnaire_response_body),
    ),
    "RelatedPerson": (f"{API}/related-persons", _fixed(related_person_body)),
    "RiskAssessment": (f"{API}/risk-assessments", _fixed(assessment_body)),
    "Schedule": (
        f"{API}/schedules",
        _fixed({"active": True, "actor": [EXTERNAL_ACTOR]}),
    ),
    "CoverageEligibilityResponse": (
        f"{API}/coverage-eligibility-responses",
        _fixed(eligibility_response_body),
    ),
    "Claim": (f"{API}/claims", _fixed(claim_body)),
    "ClaimResponse": (f"{API}/claim-responses", _fixed(claim_response_body)),
    "Account": (f"{API}/accounts", _fixed(account_body)),
    "ChargeItem": (f"{API}/charge-items", _fixed(charge_item_body)),
    "ChargeItemDefinition": (
        f"{API}/charge-item-definitions",
        _fixed(definition_body),
    ),
    "Invoice": (f"{API}/invoices", _fixed(invoice_body)),
    "ExplanationOfBenefit": (
        f"{API}/explanation-of-benefits",
        _fixed(eob_body),
    ),
    "InsurancePlan": (f"{API}/insurance-plans", _fixed(plan_body)),
    "PaymentNotice": (f"{API}/payment-notices", _fixed(notice_body)),
    "PaymentReconciliation": (
        f"{API}/payment-reconciliations",
        _fixed(reconciliation_body),
    ),
    "ImagingStudy": (f"{API}/imaging-studies", _fixed(study_body)),
    "Media": (f"{API}/media", _fixed(media_body)),
    "DeviceRequest": (f"{API}/device-requests", _fixed(device_request_body)),
    "DeviceUseStatement": (
        f"{API}/device-use-statements",
        _fixed(device_use_statement_body),
    ),
    "DeviceMetric": (f"{API}/device-metrics", _fixed(device_metric_body)),
    "DeviceDefinition": (
        f"{API}/device-definitions",
        _fixed(device_definition_body),
    ),
    "NutritionOrder": (f"{API}/nutrition-orders", _fixed(nutrition_order_body)),
    "RequestGroup": (f"{API}/request-groups", _fixed(request_group_body)),
    "SupplyDelivery": (f"{API}/supply-deliveries", _fixed(supply_delivery_body)),
    "AdverseEvent": (f"{API}/adverse-events", _fixed(adverse_event_body)),
    "VisionPrescription": (
        f"{API}/vision-prescriptions",
        _fixed(vision_prescription_body),
    ),
    "BodyStructure": (f"{API}/body-structures", _fixed(body_structure_body)),
    "Person": (f"{API}/persons", _fixed(person_body)),
    "OrganizationAffiliation": (
        f"{API}/organization-affiliations",
        _fixed(affiliation_body),
    ),
    "Library": (f"{API}/libraries", _fixed(library_body)),
    "ResearchStudy": (f"{API}/research-studies", _fixed(research_study_body)),
    "ResearchSubject": (
        f"{API}/research-subjects",
        _fixed(research_subject_body),
    ),
    "Subscription": (f"{API}/subscriptions", _fixed(subscription_body)),
    "MessageHeader": (f"{API}/message-headers", _fixed(message_header_body)),
    "Contract": (f"{API}/contracts", _fixed(contract_body)),
    "Linkage": (f"{API}/linkages", _fixed(linkage_body)),
    "Basic": (f"{API}/basics", _fixed(basic_body)),
    "DocumentManifest": (
        f"{API}/document-manifests",
        _fixed(document_manifest_body),
    ),
    "SupplyRequest": (f"{API}/supply-requests", _fixed(supply_request_body)),
    "ServiceRequest": (f"{API}/service-requests", _fixed(service_request_body)),
    "Slot": (f"{API}/slots", _slot),
    "Specimen": (f"{API}/specimens", _fixed(specimen_body)),
}


def permission_name(resource_type: str) -> str:
    """`CarePlan` -> `care_plan` (the RBAC resource name)."""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", resource_type).lower()
