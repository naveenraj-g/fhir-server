"""
Generic, resource-type-dynamic existence check for resolved `type`/`id`
Reference pairs (e.g. Patient.generalPractitioner, Patient.link.other) and for
plain resource-ID validation more broadly.

These flattened Reference fields can't have a real DB `ForeignKey` — the
target table varies per row depending on `{prefix}_type` — so nothing
previously confirmed a resolved `{prefix}_id` (the PUBLIC sequence ID, not the
internal PK — see app.fhir.mappers.patient.fhir._fhir_reference) actually
points at a real row. RESOURCE_REGISTRY relies on every resource already
following the same `<resource>_id`/`org_id`/`user_id` column convention (see
CLAUDE.md's Standard Columns), so one dynamic-dispatch function covers any
registered resource type instead of a hand-written check per resource.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.errors.domain import BusinessRuleViolationError
from app.models.account import AccountModel
from app.models.activity_definition import ActivityDefinitionModel
from app.models.adverse_event import AdverseEventModel
from app.models.allergy_intolerance import AllergyIntoleranceModel
from app.models.appointment import AppointmentModel
from app.models.appointment_response import AppointmentResponseModel
from app.models.audit_event import AuditEventModel
from app.models.body_structure import BodyStructureModel
from app.models.care_plan import CarePlanModel
from app.models.care_team import CareTeamModel
from app.models.charge_item import ChargeItemModel
from app.models.charge_item_definition import ChargeItemDefinitionModel
from app.models.claim import ClaimModel
from app.models.basic import BasicModel
from app.models.claim_response import ClaimResponseModel
from app.models.clinical_impression import ClinicalImpressionModel
from app.models.communication import CommunicationModel
from app.models.communication_request import CommunicationRequestModel
from app.models.composition import CompositionModel
from app.models.condition import ConditionModel
from app.models.consent import ConsentModel
from app.models.contract import ContractModel
from app.models.coverage import CoverageModel
from app.models.coverage_eligibility_request import CoverageEligibilityRequestModel
from app.models.coverage_eligibility_response import CoverageEligibilityResponseModel
from app.models.detected_issue import DetectedIssueModel
from app.models.device import DeviceModel
from app.models.device_definition import DeviceDefinitionModel
from app.models.device_metric import DeviceMetricModel
from app.models.device_request import DeviceRequestModel
from app.models.device_use_statement import DeviceUseStatementModel
from app.models.diagnostic_report import DiagnosticReportModel
from app.models.document_manifest import DocumentManifestModel
from app.models.document_reference import DocumentReferenceModel
from app.models.encounter import EncounterModel
from app.models.endpoint import EndpointModel
from app.models.episode_of_care import EpisodeOfCareModel
from app.models.explanation_of_benefit import ExplanationOfBenefitModel
from app.models.family_member_history import FamilyMemberHistoryModel
from app.models.flag import FlagModel
from app.models.goal import GoalModel
from app.models.group import GroupModel
from app.models.healthcare_service import HealthcareServiceModel
from app.models.imaging_study import ImagingStudyModel
from app.models.immunization import ImmunizationModel
from app.models.immunization_evaluation import ImmunizationEvaluationModel
from app.models.immunization_recommendation import (
    ImmunizationRecommendationModel,
)
from app.models.insurance_plan import InsurancePlanModel
from app.models.invoice import InvoiceModel
from app.models.library import LibraryModel
from app.models.linkage import LinkageModel
from app.models.list_resource import ListModel
from app.models.location import LocationModel
from app.models.measure import MeasureModel
from app.models.measure_report import MeasureReportModel
from app.models.media import MediaModel
from app.models.medication import MedicationModel
from app.models.medication_administration import MedicationAdministrationModel
from app.models.medication_dispense import MedicationDispenseModel
from app.models.medication_knowledge import MedicationKnowledgeModel
from app.models.medication_request import MedicationRequestModel
from app.models.medication_statement import MedicationStatementModel
from app.models.message_header import MessageHeaderModel
from app.models.nutrition_order import NutritionOrderModel
from app.models.observation import ObservationModel
from app.models.observation_definition import ObservationDefinitionModel
from app.models.organization import OrganizationModel
from app.models.organization_affiliation import OrganizationAffiliationModel
from app.models.patient import PatientModel
from app.models.payment_notice import PaymentNoticeModel
from app.models.payment_reconciliation import PaymentReconciliationModel
from app.models.person import PersonModel
from app.models.plan_definition import PlanDefinitionModel
from app.models.practitioner import PractitionerModel
from app.models.practitioner_role import PractitionerRoleModel
from app.models.procedure import ProcedureModel
from app.models.provenance import ProvenanceModel
from app.models.questionnaire import QuestionnaireModel
from app.models.questionnaire_response import QuestionnaireResponseModel
from app.models.related_person import RelatedPersonModel
from app.models.request_group import RequestGroupModel
from app.models.research_study import ResearchStudyModel
from app.models.research_subject import ResearchSubjectModel
from app.models.risk_assessment import RiskAssessmentModel
from app.models.schedule import ScheduleModel
from app.models.service_request import ServiceRequestModel
from app.models.slot import SlotModel
from app.models.specimen import SpecimenModel
from app.models.specimen_definition import SpecimenDefinitionModel
from app.models.subscription import SubscriptionModel
from app.models.substance import SubstanceModel
from app.models.supply_delivery import SupplyDeliveryModel
from app.models.supply_request import SupplyRequestModel
from app.models.task import TaskModel
from app.models.vision_prescription import VisionPrescriptionModel

logger = get_logger(__name__)

# Trimmed down to Organization/Location/HealthcareService/Practitioner/
# PractitionerRole/Schedule only — every other resource was deleted to
# rebuild from scratch; re-register a resource here as soon as something
# needs to reference into it again (e.g. Location.partOf needs its own
# Location entry so the self-referential existence check doesn't fail
# closed).
RESOURCE_REGISTRY: dict[str, tuple[type, str]] = {
    "Organization": (OrganizationModel, "organization_id"),
    # Location.partOf is self-referential, so this entry is what makes the
    # partOf existence check work at all — an unregistered type fails closed
    # (resource_exists returns False), which would 422 every valid partOf.
    # Note Location has no user_id column, so resource_exists' user_id filter
    # must never be passed for it — same as Organization.
    "Location": (LocationModel, "location_id"),
    "HealthcareService": (HealthcareServiceModel, "healthcare_service_id"),
    # Registered so a reference to an Endpoint (Organization/Location/
    # HealthcareService .endpoint) is existence-checked on write.
    "Endpoint": (EndpointModel, "endpoint_id"),
    # Registered so PractitionerRole.practitioner's existence check works —
    # Practitioner has a user_id column (see PractitionerModel's docstring),
    # but resource_exists() only applies that filter when the caller passes
    # user_id, which PractitionerRole's own reference validation never does.
    "Practitioner": (PractitionerModel, "practitioner_id"),
    # Registered so Schedule.actor's existence check works when the actor
    # is a PractitionerRole.
    "PractitionerRole": (PractitionerRoleModel, "practitioner_role_id"),
    # Registered so Slot.schedule's existence check works.
    "Schedule": (ScheduleModel, "schedule_id"),
    # Registered so Appointment.slot's existence check works.
    "Slot": (SlotModel, "slot_id"),
    # Registered so AppointmentResponse.appointment's existence check works.
    "Appointment": (AppointmentModel, "appointment_id"),
    # Registered so a reference to an AppointmentResponse is existence-checked on write.
    "AppointmentResponse": (AppointmentResponseModel, "appointment_response_id"),
    # Encounter.partOf is self-referential, so this entry is what makes
    # that existence check work at all — same reasoning as Location's own
    # self-referential partOf entry above. Also registered so
    # Encounter.appointment's existence check works the other way.
    "Encounter": (EncounterModel, "encounter_id"),
    # ServiceRequest.replaces is self-referential (same reasoning as
    # Location's/Encounter's own self-referential entries above) — also
    # registered so ServiceRequest.basedOn's ServiceRequest subset and
    # ServiceRequest's own org_id/tenant_id-scoped lookups work.
    "ServiceRequest": (ServiceRequestModel, "service_request_id"),
    # MedicationRequest.priorPrescription is self-referential — also
    # registered so MedicationRequest.basedOn's MedicationRequest subset
    # works.
    "MedicationRequest": (MedicationRequestModel, "medication_request_id"),
    # Registered so Observation.hasMember/.derivedFrom's QuestionnaireResponse
    # subset works.
    "QuestionnaireResponse": (QuestionnaireResponseModel, "questionnaire_response_id"),
    # A relative Questionnaire/<id> in any Reference (Reference(Any) elements) is existence-checked.
    "Questionnaire": (QuestionnaireModel, "questionnaire_id"),
    # Observation.hasMember/.derivedFrom are self-referential — this entry is
    # what makes that existence check work at all.
    "Observation": (ObservationModel, "observation_id"),
    # Patient.link.other is self-referential (Patient subset) — also registered
    # so other resources' Patient references (Appointment, Encounter, etc.) validate.
    "Patient": (PatientModel, "patient_id"),
    "Condition": (ConditionModel, "condition_id"),
    "Specimen": (SpecimenModel, "specimen_id"),
    "DocumentReference": (DocumentReferenceModel, "document_reference_id"),
    "CarePlan": (CarePlanModel, "care_plan_id"),
    "CareTeam": (CareTeamModel, "care_team_id"),
    "EpisodeOfCare": (EpisodeOfCareModel, "episode_of_care_id"),
    "ObservationDefinition": (ObservationDefinitionModel, "observation_definition_id"),
    "ActivityDefinition": (ActivityDefinitionModel, "activity_definition_id"),
    "PlanDefinition": (PlanDefinitionModel, "plan_definition_id"),
    "Procedure": (ProcedureModel, "procedure_id"),
    "DiagnosticReport": (DiagnosticReportModel, "diagnostic_report_id"),
    "Group": (GroupModel, "group_id"),
    "Consent": (ConsentModel, "consent_id"),
    "AllergyIntolerance": (AllergyIntoleranceModel, "allergy_intolerance_id"),
    "Flag": (FlagModel, "flag_id"),
    "Device": (DeviceModel, "device_id"),
    "Substance": (SubstanceModel, "substance_id"),
    "Provenance": (ProvenanceModel, "provenance_id"),
    "Composition": (CompositionModel, "composition_id"),
    "List": (ListModel, "list_resource_id"),
    "AuditEvent": (AuditEventModel, "audit_event_id"),
    "Coverage": (CoverageModel, "coverage_id"),
    "Claim": (ClaimModel, "claim_id"),
    "Account": (AccountModel, "account_id"),
    "Basic": (BasicModel, "basic_id"),
    "Linkage": (LinkageModel, "linkage_id"),
    "Contract": (ContractModel, "contract_id"),
    "DocumentManifest": (DocumentManifestModel, "document_manifest_id"),
    "MessageHeader": (MessageHeaderModel, "message_header_id"),
    "Subscription": (SubscriptionModel, "subscription_id"),
    "ResearchSubject": (ResearchSubjectModel, "research_subject_id"),
    "ResearchStudy": (ResearchStudyModel, "research_study_id"),
    "Library": (LibraryModel, "library_id"),
    "OrganizationAffiliation": (
        OrganizationAffiliationModel,
        "organization_affiliation_id",
    ),
    "Person": (PersonModel, "person_id"),
    "BodyStructure": (BodyStructureModel, "body_structure_id"),
    "VisionPrescription": (VisionPrescriptionModel, "vision_prescription_id"),
    "AdverseEvent": (AdverseEventModel, "adverse_event_id"),
    "SupplyDelivery": (SupplyDeliveryModel, "supply_delivery_id"),
    "SupplyRequest": (SupplyRequestModel, "supply_request_id"),
    "RequestGroup": (RequestGroupModel, "request_group_id"),
    "NutritionOrder": (NutritionOrderModel, "nutrition_order_id"),
    "DeviceMetric": (DeviceMetricModel, "device_metric_id"),
    "DeviceDefinition": (DeviceDefinitionModel, "device_definition_id"),
    "DeviceUseStatement": (DeviceUseStatementModel, "device_use_statement_id"),
    "DeviceRequest": (DeviceRequestModel, "device_request_id"),
    "Media": (MediaModel, "media_id"),
    "ImagingStudy": (ImagingStudyModel, "imaging_study_id"),
    "PaymentReconciliation": (PaymentReconciliationModel, "payment_reconciliation_id"),
    "PaymentNotice": (PaymentNoticeModel, "payment_notice_id"),
    "InsurancePlan": (InsurancePlanModel, "insurance_plan_id"),
    "ExplanationOfBenefit": (ExplanationOfBenefitModel, "explanation_of_benefit_id"),
    "Invoice": (InvoiceModel, "invoice_id"),
    "ChargeItemDefinition": (
        ChargeItemDefinitionModel,
        "charge_item_definition_id",
    ),
    "ChargeItem": (ChargeItemModel, "charge_item_id"),
    "ClaimResponse": (ClaimResponseModel, "claim_response_id"),
    "CoverageEligibilityResponse": (
        CoverageEligibilityResponseModel,
        "coverage_eligibility_response_id",
    ),
    "CoverageEligibilityRequest": (
        CoverageEligibilityRequestModel,
        "coverage_eligibility_request_id",
    ),
    "RelatedPerson": (RelatedPersonModel, "related_person_id"),
    "Task": (TaskModel, "task_id"),
    "Goal": (GoalModel, "goal_id"),
    "CommunicationRequest": (CommunicationRequestModel, "communication_request_id"),
    "Communication": (CommunicationModel, "communication_id"),
    "FamilyMemberHistory": (FamilyMemberHistoryModel, "family_member_history_id"),
    "MedicationStatement": (MedicationStatementModel, "medication_statement_id"),
    "Immunization": (ImmunizationModel, "immunization_id"),
    "ImmunizationEvaluation": (
        ImmunizationEvaluationModel,
        "immunization_evaluation_id",
    ),
    "ImmunizationRecommendation": (
        ImmunizationRecommendationModel,
        "immunization_recommendation_id",
    ),
    "RiskAssessment": (RiskAssessmentModel, "risk_assessment_id"),
    "ClinicalImpression": (ClinicalImpressionModel, "clinical_impression_id"),
    "DetectedIssue": (DetectedIssueModel, "detected_issue_id"),
    "SpecimenDefinition": (SpecimenDefinitionModel, "specimen_definition_id"),
    "Measure": (MeasureModel, "measure_id"),
    "MeasureReport": (MeasureReportModel, "measure_report_id"),
    "Medication": (
        MedicationModel,
        "medication_id",
    ),
    "MedicationAdministration": (
        MedicationAdministrationModel,
        "medication_administration_id",
    ),
    "MedicationDispense": (
        MedicationDispenseModel,
        "medication_dispense_id",
    ),
    "MedicationKnowledge": (
        MedicationKnowledgeModel,
        "medication_knowledge_id",
    ),
}


async def resource_exists(
    session: AsyncSession,
    resource_type: str,
    resource_id: int,
    *,
    org_id: str | None = None,
    user_id: str | None = None,
) -> bool:
    """Generic existence check for any resource in RESOURCE_REGISTRY,
    dynamically dispatched by resource_type (e.g. "Organization"). org_id/
    user_id are optional tenant/ownership filters — pass either, both, or
    neither. An unregistered resource_type fails closed (returns False).

    resource_type may be a plain str or a `(str, Enum)` member (every
    resource-reference-type enum in this codebase is one) — normalized via
    `.value` since Python 3.11+ Enum.__format__ no longer defers to the str
    mixin, which would otherwise leak "SomeEnum.Organization" into error
    messages instead of "Organization"."""
    resource_type = getattr(resource_type, "value", resource_type)
    entry = RESOURCE_REGISTRY.get(resource_type)
    if entry is None:
        return False
    model, id_column = entry
    stmt = select(model.id).where(getattr(model, id_column) == resource_id)
    if org_id is not None:
        # Every registered model's tenant-scoping column is org_id, except
        # OrganizationModel — renamed to tenant_id to avoid the column
        # literally being named the same thing as the Organization entity
        # itself (see app/models/shared/tenant_audit.py's docstring).
        org_column = "tenant_id" if hasattr(model, "tenant_id") else "org_id"
        stmt = stmt.where(getattr(model, org_column) == org_id)
    if user_id is not None:
        if not hasattr(model, "user_id"):
            raise ValueError(
                f"{resource_type} has no user_id column — caller must not pass user_id"
            )
        stmt = stmt.where(model.user_id == user_id)
    return (await session.execute(stmt)).scalar_one_or_none() is not None


async def ensure_resource_exists(
    session: AsyncSession,
    resource_type: str,
    resource_id: int,
    *,
    org_id: str | None = None,
    user_id: str | None = None,
    field_name: str | None = None,
) -> None:
    """Raises BusinessRuleViolationError (422) if the reference doesn't
    resolve — the convenience wrapper repository call sites use, so each call
    site is a single line instead of an if/raise repeated everywhere."""
    resource_type = getattr(resource_type, "value", resource_type)
    if not await resource_exists(
        session, resource_type, resource_id, org_id=org_id, user_id=user_id
    ):
        # A real business event: the caller pointed at something that isn't
        # there (or isn't theirs). The 422 tells them; this tells us, with the
        # tenant context attached, which is how you tell "typo'd id" apart
        # from "cross-org reference attempt".
        logger.warning(
            "Reference does not resolve",
            extra={
                "event": "reference.unresolved",
                "resource_type": resource_type,
                "resource_id": resource_id,
                "field": field_name,
                "scoped_org_id": org_id,
                "scoped_user_id": user_id,
            },
        )
        raise BusinessRuleViolationError(
            f"{field_name or resource_type}: referenced {resource_type}/{resource_id} does not exist"
        )
