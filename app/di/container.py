from dependency_injector import containers, providers

from app.di.core import CoreContainer
from app.di.modules import (
    AccountContainer,
    ActivityDefinitionContainer,
    AdverseEventContainer,
    AllergyIntoleranceContainer,
    AppointmentContainer,
    AppointmentResponseContainer,
    AuditEventContainer,
    BasicContainer,
    BodyStructureContainer,
    CarePlanContainer,
    CareTeamContainer,
    ChargeItemContainer,
    ChargeItemDefinitionContainer,
    ClaimContainer,
    ClaimResponseContainer,
    ClinicalImpressionContainer,
    CommunicationContainer,
    CommunicationRequestContainer,
    CompositionContainer,
    ConditionContainer,
    ConsentContainer,
    ContractContainer,
    CoverageContainer,
    CoverageEligibilityRequestContainer,
    CoverageEligibilityResponseContainer,
    DetectedIssueContainer,
    DeviceContainer,
    DeviceDefinitionContainer,
    DeviceMetricContainer,
    DeviceRequestContainer,
    DeviceUseStatementContainer,
    DiagnosticReportContainer,
    DocumentManifestContainer,
    DocumentReferenceContainer,
    EncounterContainer,
    EndpointContainer,
    EpisodeOfCareContainer,
    ExplanationOfBenefitContainer,
    FamilyMemberHistoryContainer,
    FhirProfileContainer,
    FlagContainer,
    GoalContainer,
    GroupContainer,
    HealthcareServiceContainer,
    ImagingStudyContainer,
    ImmunizationContainer,
    ImmunizationEvaluationContainer,
    ImmunizationRecommendationContainer,
    InsurancePlanContainer,
    InvoiceContainer,
    LibraryContainer,
    LinkageContainer,
    ListContainer,
    LocationContainer,
    MeasureContainer,
    MeasureReportContainer,
    MediaContainer,
    MedicationAdministrationContainer,
    MedicationContainer,
    MedicationDispenseContainer,
    MedicationKnowledgeContainer,
    MedicationRequestContainer,
    MedicationStatementContainer,
    MessageHeaderContainer,
    NutritionOrderContainer,
    ObservationContainer,
    ObservationDefinitionContainer,
    OrganizationAffiliationContainer,
    OrganizationContainer,
    PatientContainer,
    PaymentNoticeContainer,
    PaymentReconciliationContainer,
    PersonContainer,
    PlanDefinitionContainer,
    PractitionerContainer,
    PractitionerRoleContainer,
    ProcedureContainer,
    ProvenanceContainer,
    QuestionnaireContainer,
    QuestionnaireResponseContainer,
    RelatedPersonContainer,
    RequestGroupContainer,
    ResearchStudyContainer,
    ResearchSubjectContainer,
    RiskAssessmentContainer,
    ScheduleContainer,
    ServiceRequestContainer,
    SlotContainer,
    SpecimenContainer,
    SpecimenDefinitionContainer,
    SubscriptionContainer,
    SubstanceContainer,
    SupplyDeliveryContainer,
    SupplyRequestContainer,
    TaskContainer,
    TerminologyContainer,
    VisionPrescriptionContainer,
)


class Container(containers.DeclarativeContainer):
    wiring_config = containers.WiringConfiguration(packages=["app"])

    core = providers.Container(CoreContainer)

    activity_definition = providers.Container(
        ActivityDefinitionContainer,
        core=core,
    )

    allergy_intolerance = providers.Container(
        AllergyIntoleranceContainer,
        core=core,
    )

    appointment = providers.Container(
        AppointmentContainer,
        core=core,
    )

    appointment_response = providers.Container(
        AppointmentResponseContainer,
        core=core,
    )

    care_plan = providers.Container(
        CarePlanContainer,
        core=core,
    )

    care_team = providers.Container(
        CareTeamContainer,
        core=core,
    )

    condition = providers.Container(
        ConditionContainer,
        core=core,
    )

    consent = providers.Container(
        ConsentContainer,
        core=core,
    )

    detected_issue = providers.Container(
        DetectedIssueContainer,
        core=core,
    )

    encounter = providers.Container(
        EncounterContainer,
        core=core,
    )

    episode_of_care = providers.Container(
        EpisodeOfCareContainer,
        core=core,
    )

    family_member_history = providers.Container(
        FamilyMemberHistoryContainer,
        core=core,
    )

    group = providers.Container(
        GroupContainer,
        core=core,
    )

    organization = providers.Container(
        OrganizationContainer,
        core=core,
    )

    location = providers.Container(
        LocationContainer,
        core=core,
    )

    measure = providers.Container(
        MeasureContainer,
        core=core,
    )

    measure_report = providers.Container(
        MeasureReportContainer,
        core=core,
    )

    medication = providers.Container(
        MedicationContainer,
        core=core,
    )

    medication_administration = providers.Container(
        MedicationAdministrationContainer,
        core=core,
    )

    medication_dispense = providers.Container(
        MedicationDispenseContainer,
        core=core,
    )

    medication_knowledge = providers.Container(
        MedicationKnowledgeContainer,
        core=core,
    )

    healthcare_service = providers.Container(
        HealthcareServiceContainer,
        core=core,
    )

    endpoint = providers.Container(
        EndpointContainer,
        core=core,
    )

    immunization = providers.Container(
        ImmunizationContainer,
        core=core,
    )

    immunization_evaluation = providers.Container(
        ImmunizationEvaluationContainer,
        core=core,
    )

    immunization_recommendation = providers.Container(
        ImmunizationRecommendationContainer,
        core=core,
    )

    risk_assessment = providers.Container(
        RiskAssessmentContainer,
        core=core,
    )

    clinical_impression = providers.Container(
        ClinicalImpressionContainer,
        core=core,
    )

    patient = providers.Container(
        PatientContainer,
        core=core,
    )

    plan_definition = providers.Container(
        PlanDefinitionContainer,
        core=core,
    )

    practitioner = providers.Container(
        PractitionerContainer,
        core=core,
    )

    practitioner_role = providers.Container(
        PractitionerRoleContainer,
        core=core,
    )

    procedure = providers.Container(
        ProcedureContainer,
        core=core,
    )

    observation = providers.Container(
        ObservationContainer,
        core=core,
    )

    observation_definition = providers.Container(
        ObservationDefinitionContainer,
        core=core,
    )

    diagnostic_report = providers.Container(
        DiagnosticReportContainer,
        core=core,
    )

    document_reference = providers.Container(
        DocumentReferenceContainer,
        core=core,
    )

    medication_request = providers.Container(
        MedicationRequestContainer,
        core=core,
    )

    medication_statement = providers.Container(
        MedicationStatementContainer,
        core=core,
    )

    questionnaire = providers.Container(
        QuestionnaireContainer,
        core=core,
    )

    questionnaire_response = providers.Container(
        QuestionnaireResponseContainer,
        core=core,
    )

    schedule = providers.Container(
        ScheduleContainer,
        core=core,
    )

    service_request = providers.Container(
        ServiceRequestContainer,
        core=core,
    )

    slot = providers.Container(
        SlotContainer,
        core=core,
    )

    specimen = providers.Container(
        SpecimenContainer,
        core=core,
    )

    specimen_definition = providers.Container(
        SpecimenDefinitionContainer,
        core=core,
    )

    terminology = providers.Container(
        TerminologyContainer,
        core=core,
    )

    related_person = providers.Container(
        RelatedPersonContainer,
        core=core,
    )

    list_resource = providers.Container(
        ListContainer,
        core=core,
    )

    audit_event = providers.Container(
        AuditEventContainer,
        core=core,
    )

    coverage = providers.Container(
        CoverageContainer,
        core=core,
    )

    coverage_eligibility_request = providers.Container(
        CoverageEligibilityRequestContainer,
        core=core,
    )

    coverage_eligibility_response = providers.Container(
        CoverageEligibilityResponseContainer,
        core=core,
    )

    claim = providers.Container(
        ClaimContainer,
        core=core,
    )

    claim_response = providers.Container(
        ClaimResponseContainer,
        core=core,
    )

    account = providers.Container(
        AccountContainer,
        core=core,
    )

    charge_item = providers.Container(
        ChargeItemContainer,
        core=core,
    )

    charge_item_definition = providers.Container(
        ChargeItemDefinitionContainer,
        core=core,
    )

    invoice = providers.Container(
        InvoiceContainer,
        core=core,
    )

    explanation_of_benefit = providers.Container(
        ExplanationOfBenefitContainer,
        core=core,
    )

    insurance_plan = providers.Container(
        InsurancePlanContainer,
        core=core,
    )

    payment_notice = providers.Container(
        PaymentNoticeContainer,
        core=core,
    )

    payment_reconciliation = providers.Container(
        PaymentReconciliationContainer,
        core=core,
    )

    imaging_study = providers.Container(
        ImagingStudyContainer,
        core=core,
    )

    media = providers.Container(
        MediaContainer,
        core=core,
    )

    device_request = providers.Container(
        DeviceRequestContainer,
        core=core,
    )

    device_use_statement = providers.Container(
        DeviceUseStatementContainer,
        core=core,
    )

    device_metric = providers.Container(
        DeviceMetricContainer,
        core=core,
    )

    device_definition = providers.Container(
        DeviceDefinitionContainer,
        core=core,
    )

    nutrition_order = providers.Container(
        NutritionOrderContainer,
        core=core,
    )

    request_group = providers.Container(
        RequestGroupContainer,
        core=core,
    )

    supply_request = providers.Container(
        SupplyRequestContainer,
        core=core,
    )

    supply_delivery = providers.Container(
        SupplyDeliveryContainer,
        core=core,
    )

    adverse_event = providers.Container(
        AdverseEventContainer,
        core=core,
    )

    vision_prescription = providers.Container(
        VisionPrescriptionContainer,
        core=core,
    )

    body_structure = providers.Container(
        BodyStructureContainer,
        core=core,
    )

    person = providers.Container(
        PersonContainer,
        core=core,
    )

    organization_affiliation = providers.Container(
        OrganizationAffiliationContainer,
        core=core,
    )

    library = providers.Container(
        LibraryContainer,
        core=core,
    )

    research_study = providers.Container(
        ResearchStudyContainer,
        core=core,
    )

    research_subject = providers.Container(
        ResearchSubjectContainer,
        core=core,
    )

    subscription = providers.Container(
        SubscriptionContainer,
        core=core,
    )

    message_header = providers.Container(
        MessageHeaderContainer,
        core=core,
    )

    document_manifest = providers.Container(
        DocumentManifestContainer,
        core=core,
    )

    contract = providers.Container(
        ContractContainer,
        core=core,
    )

    linkage = providers.Container(
        LinkageContainer,
        core=core,
    )

    basic = providers.Container(
        BasicContainer,
        core=core,
    )

    composition = providers.Container(
        CompositionContainer,
        core=core,
    )

    provenance = providers.Container(
        ProvenanceContainer,
        core=core,
    )

    substance = providers.Container(
        SubstanceContainer,
        core=core,
    )

    device = providers.Container(
        DeviceContainer,
        core=core,
    )

    flag = providers.Container(
        FlagContainer,
        core=core,
    )

    fhir_profile = providers.Container(
        FhirProfileContainer,
        core=core,
    )

    task = providers.Container(
        TaskContainer,
        core=core,
    )

    goal = providers.Container(
        GoalContainer,
        core=core,
    )

    communication = providers.Container(
        CommunicationContainer,
        core=core,
    )

    communication_request = providers.Container(
        CommunicationRequestContainer,
        core=core,
    )


# The one process-wide Container instance. Lives here, not in app/main.py,
# specifically so non-request-scoped internal modules (e.g.
# app/fhir/validation/java_validator.py, which isn't wired through FastAPI's
# Depends chain at all) can import this exact instance directly —
# `from app.di.container import container` — without reaching through
# app.main and creating a circular import (app.main already imports deep
# into app.routers -> ... -> java_validator.py). app/main.py imports this
# same object rather than constructing its own, so there is still only ever
# one Container (and therefore one core.database Singleton) per process;
# tests rely on that too (tests/conftest.py's `container.core.database.override(...)`
# must override the exact instance every code path actually reads from).
container = Container()
