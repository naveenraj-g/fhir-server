OPENAPI_TAGS: list[dict] = [
    # ── Clinical ──────────────────────────────────────────────────────────────
    {
        "name": "AllergyIntolerances",
        "description": (
            "FHIR R4 AllergyIntolerance resources — risk of harmful or undesirable, "
            "physiological response unique to an individual and resulting from exposure to a substance."
        ),
    },
    {
        "name": "Patients",
        "description": (
            "FHIR R4 Patient resources — individuals receiving care. "
            "Stores demographics, identifiers, contacts, and communication preferences."
        ),
    },
    {
        "name": "Encounters",
        "description": (
            "FHIR R4 Encounter resources — clinical interactions between patients and providers "
            "(office visits, hospital admissions, telehealth). Links to practitioners, locations, "
            "and diagnoses."
        ),
    },
    {
        "name": "Conditions",
        "description": (
            "FHIR R4 Condition resources — clinical diagnoses, problems, and health concerns "
            "associated with a patient. Supports clinical status, verification status, severity, "
            "and onset/abatement dates."
        ),
    },
    {
        "name": "Devices",
        "description": (
            "FHIR R4 Device resources — medical equipment, implants and software: type, names, "
            "identifiers, UDI, manufacturer, owner, location and the patient a device is used on."
        ),
    },
    {
        "name": "Substances",
        "description": (
            "FHIR R4 Substance resources — drug ingredients, allergens, chemicals and materials: "
            "category, code, ingredients and package instances with quantity and expiry."
        ),
    },
    {
        "name": "Provenances",
        "description": (
            "FHIR R4 Provenance resources — who did what to which resources, when, where and from "
            "which sources. Ask for them with any search: `_revinclude=Provenance:target`."
        ),
    },
    {
        "name": "Compositions",
        "description": (
            "FHIR R4 Composition resources — the header and sections of a clinical document: "
            "type, subject, authors, attesters, events and the data each section refers to."
        ),
    },
    {
        "name": "Lists",
        "description": (
            "FHIR R4 List resources — curated collections of resources such as problem lists, "
            "medication lists and worklists, with the entries and their flags."
        ),
    },
    {
        "name": "Observations",
        "description": (
            "FHIR R4 Observation resources — measurements and clinical findings such as vital signs, "
            "lab results, imaging results, and clinical assessments. Supports coded values, "
            "quantities, and component observations."
        ),
    },
    {
        "name": "ObservationDefinitions",
        "description": (
            "FHIR R4 ObservationDefinition resources — definitions of observations, cataloguing "
            "allowable data types, normal/critical qualified intervals, and units for lab and clinical measurements."
        ),
    },
    {
        "name": "ActivityDefinitions",
        "description": (
            "FHIR R4 ActivityDefinition resources — definitional descriptions of activities to be performed, "
            "such as orders for medications, lab tests, appointments, or procedures, with details on timing, dosage, and requirements."
        ),
    },
    {
        "name": "PlanDefinitions",
        "description": (
            "FHIR R4 PlanDefinition resources — pre-defined templates for clinical decision support rules, "
            "order sets, and protocols/pathways defining multi-step healthcare workflows."
        ),
    },
    {
        "name": "Procedures",
        "description": (
            "FHIR R4 Procedure resources — clinical actions performed on or for a patient, "
            "including surgical procedures, diagnostic procedures, and therapeutic interventions."
        ),
    },
    {
        "name": "Consents",
        "description": (
            "FHIR R4 Consent resources — record of a healthcare consumer's choices, "
            "which permits or denies identified recipient(s) or recipient role(s) to perform "
            "actions within a given policy context."
        ),
    },
    {
        "name": "Groups",
        "description": (
            "FHIR R4 Group resources — defined collections of entities (persons, animals, devices, etc.) "
            "for administrative or clinical purposes, with support for member inclusion and characteristic criteria."
        ),
    },
    {
        "name": "DiagnosticReports",
        "description": (
            "FHIR R4 DiagnosticReport resources — findings and interpretation of diagnostic tests "
            "including laboratory, pathology, radiology, and cardiology reports. Links to "
            "Observations and Specimens."
        ),
    },
    {
        "name": "AllergyIntolerances",
        "description": (
            "FHIR R4 AllergyIntolerance resources — risk of harmful or undesirable physiological "
            "responses to a substance. Captures substance, reaction, criticality, and clinical status."
        ),
    },
    {
        "name": "Immunizations",
        "description": (
            "FHIR R4 Immunization resources — administration of a vaccine or immunological product "
            "to a patient. Records vaccine code, lot number, site, route, and performer."
        ),
    },
    {
        "name": "ImmunizationEvaluations",
        "description": (
            "FHIR R4 ImmunizationEvaluation resources — evaluation results of a vaccine administration "
            "event against published recommendations or protocols."
        ),
    },
    {
        "name": "ImmunizationRecommendations",
        "description": (
            "FHIR R4 ImmunizationRecommendation resources — guidance on which vaccines are due, "
            "recommended or contraindicated for a patient, with the dates and series that govern them."
        ),
    },
    {
        "name": "FamilyMemberHistories",
        "description": (
            "FHIR R4 FamilyMemberHistory resources — significant health conditions of a person related "
            "to the patient (relationship, sex, age / birth / death, and the conditions they had)."
        ),
    },
    {
        "name": "ClinicalImpressions",
        "description": (
            "FHIR R4 ClinicalImpression resources — a clinician's assessment of a patient's condition: the "
            "problems considered, the investigations done, the findings and the prognosis."
        ),
    },
    {
        "name": "DetectedIssues",
        "description": (
            "FHIR R4 DetectedIssue resources — an actual or potential clinical problem detected for a patient, "
            "such as a drug interaction or duplicate therapy, with its evidence and mitigation."
        ),
    },
    {
        "name": "RiskAssessments",
        "description": (
            "FHIR R4 RiskAssessment resources — an assessment of the likely outcome(s) for a patient or "
            "other subject, with the probability of each (a decimal or a range, and a qualitative risk)."
        ),
    },
    {
        "name": "Specimens",
        "description": (
            "FHIR R4 Specimen resources — biological material collected from a patient for "
            "laboratory analysis. Captures collection method, body site, container, and processing."
        ),
    },
    # ── Medications ───────────────────────────────────────────────────────────
    {
        "name": "Medications",
        "description": (
            "FHIR R4 Medication resources — drug definitions including code, form, ingredients, "
            "and manufacturer. Referenced by MedicationRequest and MedicationAdministration."
        ),
    },
    {
        "name": "MedicationKnowledge",
        "description": (
            "FHIR R4 MedicationKnowledge resources — information about a medication that is used "
            "to support knowledge, clinical decision support, and medication catalog definitions."
        ),
    },
    {
        "name": "MedicationRequests",
        "description": (
            "FHIR R4 MedicationRequest resources — prescriptions and medication orders for patients. "
            "Captures drug, dose, route, frequency, prescriber, and dispense instructions."
        ),
    },
    # ── Scheduling ────────────────────────────────────────────────────────────
    {
        "name": "Appointments",
        "description": (
            "FHIR R4 Appointment resources — scheduled healthcare events between patients and "
            "practitioners at a specific date and time. Manages booking, cancellation, and rescheduling."
        ),
    },
    {
        "name": "Schedules",
        "description": (
            "FHIR R4 Schedule resources — availability windows for practitioners, locations, or "
            "devices. Acts as a container for Slots."
        ),
    },
    {
        "name": "Slots",
        "description": (
            "FHIR R4 Slot resources — individual time blocks within a Schedule that can be booked "
            "for an Appointment. Tracks free/busy status."
        ),
    },
    # ── Practitioners & Organizations ─────────────────────────────────────────
    {
        "name": "Practitioners",
        "description": (
            "FHIR R4 Practitioner resources — licensed healthcare providers including physicians, "
            "nurses, pharmacists, and therapists. Stores qualifications, identifiers, and contact info."
        ),
    },
    {
        "name": "PractitionerRoles",
        "description": (
            "FHIR R4 PractitionerRole resources — the role a practitioner performs at an organization "
            "or location. Links specialty, available times, and telecom to a specific context."
        ),
    },
    {
        "name": "Organizations",
        "description": (
            "FHIR R4 Organization resources — formally or informally recognized groups of people "
            "including hospitals, clinics, insurance companies, and departments."
        ),
    },
    {
        "name": "Endpoints",
        "description": (
            "FHIR R4 Endpoint resources — the technical details of an endpoint that can be used for electronic "
            "services (a FHIR API, a messaging gateway, a document-exchange interface)."
        ),
    },
    {
        "name": "HealthcareServices",
        "description": (
            "FHIR R4 HealthcareService resources — services offered by an organization at a location, "
            "such as cardiology consultations, lab tests, or mental health programs."
        ),
    },
    {
        "name": "Locations",
        "description": (
            "FHIR R4 Location resources — physical places where services are provided, including "
            "hospitals, clinics, wards, rooms, and vehicles. Stores address, coordinates, and mode."
        ),
    },
    {
        "name": "RelatedPersons",
        "description": (
            "FHIR R4 RelatedPerson resources — individuals with a personal or non-healthcare "
            "professional relationship to a patient, such as a spouse, guardian, or emergency contact."
        ),
    },
    # ── Care Management ───────────────────────────────────────────────────────
    {
        "name": "CarePlans",
        "description": (
            "FHIR R4 CarePlan resources — descriptions of planned and ongoing care for a patient. "
            "Captures goals, activities, and the care team involved."
        ),
    },
    {
        "name": "CareTeams",
        "description": (
            "FHIR R4 CareTeam resources — all the people and organizations who plan to participate "
            "in the coordination and delivery of care for a patient."
        ),
    },
    {
        "name": "EpisodeOfCares",
        "description": (
            "FHIR R4 EpisodeOfCare resources — an association between a patient and an organization "
            "over a period of time for a set of healthcare-related purposes (e.g. a chronic disease "
            "management program)."
        ),
    },
    {
        "name": "ServiceRequests",
        "description": (
            "FHIR R4 ServiceRequest resources — orders or proposals for clinical actions including "
            "lab tests, imaging, referrals, procedures, and nursing interventions."
        ),
    },
    {
        "name": "DeviceRequests",
        "description": (
            "FHIR R4 DeviceRequest resources — orders for the use of a medical device by a patient, "
            "such as a wheelchair, CPAP machine, or insulin pump."
        ),
    },
    {
        "name": "DeviceUseStatements",
        "description": (
            "FHIR R4 DeviceUseStatement resources — reports of a patient's use of a "
            "medical device, such as a hearing aid, pacemaker, or walking frame."
        ),
    },
    {
        "name": "DeviceDefinitions",
        "description": (
            "FHIR R4 DeviceDefinition resources — the catalogue entry for a kind of device: "
            "UDI identifiers, manufacturer, names, model, type, capabilities and properties. "
            "A Device is one physical instance of a definition."
        ),
    },
    {
        "name": "DeviceMetrics",
        "description": (
            "FHIR R4 DeviceMetric resources — the measurement, setting and calculation "
            "capabilities of a medical device, with their units and calibrations."
        ),
    },
    {
        "name": "NutritionOrders",
        "description": (
            "FHIR R4 NutritionOrder resources — orders for a patient's diet, nutritional "
            "supplements, and enteral or infant formula."
        ),
    },
    {
        "name": "RequestGroups",
        "description": (
            "FHIR R4 RequestGroup resources — groups of related requests, such as the "
            "actions of an order set or a decision-support recommendation."
        ),
    },
    {
        "name": "SupplyRequests",
        "description": (
            "FHIR R4 SupplyRequest resources — requests for a medication, substance "
            "or device to be supplied."
        ),
    },
    {
        "name": "SupplyDeliveries",
        "description": (
            "FHIR R4 SupplyDelivery resources — records of medications, substances "
            "or devices that were supplied."
        ),
    },
    {
        "name": "AdverseEvents",
        "description": (
            "FHIR R4 AdverseEvent resources — actual or potential events that caused "
            "or could have caused harm to a person."
        ),
    },
    {
        "name": "VisionPrescriptions",
        "description": (
            "FHIR R4 VisionPrescription resources — prescriptions for glasses and "
            "contact lenses."
        ),
    },
    {
        "name": "BodyStructures",
        "description": (
            "FHIR R4 BodyStructure resources — tracked anatomical sites of a patient."
        ),
    },
    {
        "name": "Persons",
        "description": (
            "FHIR R4 Person resources — an individual, linked to their records "
            "in each healthcare role."
        ),
    },
    {
        "name": "OrganizationAffiliations",
        "description": (
            "FHIR R4 OrganizationAffiliation resources — relationships between "
            "organizations."
        ),
    },
    {
        "name": "Libraries",
        "description": (
            "FHIR R4 Library resources — clinical decision support logic and "
            "data definitions."
        ),
    },
    {
        "name": "ResearchStudies",
        "description": (
            "FHIR R4 ResearchStudy resources — planned and executed research studies."
        ),
    },
    {
        "name": "ResearchSubjects",
        "description": (
            "FHIR R4 ResearchSubject resources — participants in research studies."
        ),
    },
    {
        "name": "Subscriptions",
        "description": (
            "FHIR R4 Subscription resources — requests to be notified of "
            "resource changes."
        ),
    },
    {
        "name": "MessageHeaders",
        "description": (
            "FHIR R4 MessageHeader resources — the headers of messages "
            "exchanged between systems."
        ),
    },
    {
        "name": "DocumentManifests",
        "description": (
            "FHIR R4 DocumentManifest resources - collections of documents "
            "compiled for a purpose."
        ),
    },
    {
        "name": "Contracts",
        "description": ("FHIR R4 Contract resources - legal and policy agreements."),
    },
    {
        "name": "Linkages",
        "description": (
            "FHIR R4 Linkage resources - links between records of the same thing."
        ),
    },
    {
        "name": "Basics",
        "description": (
            "FHIR R4 Basic resources - generic records for concepts that have no "
            "resource of their own."
        ),
    },
    {
        "name": "Tasks",
        "description": (
            "FHIR R4 Task resources — activities to be performed as part of a workflow. Used for "
            "care coordination, tracking action items, and workflow automation."
        ),
    },
    # ── Financial ─────────────────────────────────────────────────────────────
    {
        "name": "Claims",
        "description": (
            "FHIR R4 Claim resources — requests to an insurer for reimbursement of healthcare "
            "products and services. Captures diagnosis, procedures, items, and costs."
        ),
    },
    {
        "name": "ClaimResponses",
        "description": (
            "FHIR R4 ClaimResponse resources — adjudication decisions from an insurer in response "
            "to a Claim. Returns paid amounts, adjustments, denials, and remittance advice."
        ),
    },
    {
        "name": "Coverages",
        "description": (
            "FHIR R4 Coverage resources — insurance or medical plan details for a patient including "
            "payer, plan, subscriber, and coverage period."
        ),
    },
    {
        "name": "CoverageEligibilityRequests",
        "description": (
            "FHIR R4 CoverageEligibilityRequest resources — questions to an insurer about a "
            "patient's cover: validity, benefits and prior-authorization requirements."
        ),
    },
    {
        "name": "CoverageEligibilityResponses",
        "description": (
            "FHIR R4 CoverageEligibilityResponse resources — an insurer's answers to "
            "eligibility requests: outcome, cover in force and benefits."
        ),
    },
    {
        "name": "Accounts",
        "description": (
            "FHIR R4 Account resources — buckets that charges are collected against: the "
            "subjects covered, service period, coverage, owner and guarantors."
        ),
    },
    {
        "name": "ChargeItems",
        "description": (
            "FHIR R4 ChargeItem resources — single billable lines: the service or product, "
            "patient, performers, quantity, price overrides and accounts."
        ),
    },
    {
        "name": "ChargeItemDefinitions",
        "description": (
            "FHIR R4 ChargeItemDefinition resources — pricing rules for charges: applicability "
            "and price components."
        ),
    },
    {
        "name": "ExplanationOfBenefits",
        "description": (
            "FHIR R4 ExplanationOfBenefit resources — claim and adjudication details: items, "
            "benefits, totals and payment."
        ),
    },
    {
        "name": "Media",
        "description": (
            "FHIR R4 Media resources — photos, videos and audio recordings: their subject, "
            "operator, type and attachment."
        ),
    },
    {
        "name": "ImagingStudies",
        "description": (
            "FHIR R4 ImagingStudy resources — DICOM studies: their series, instances, "
            "subject, order and the people involved."
        ),
    },
    {
        "name": "PaymentReconciliations",
        "description": (
            "FHIR R4 PaymentReconciliation resources — bulk payments: issuer, requestor, "
            "amount and the lines they settle."
        ),
    },
    {
        "name": "PaymentNotices",
        "description": (
            "FHIR R4 PaymentNotice resources — the status of a payment: what it pays for, the "
            "payee, the recipient and the amount."
        ),
    },
    {
        "name": "InsurancePlans",
        "description": (
            "FHIR R4 InsurancePlan resources — health insurance products: owners, networks, "
            "coverages, benefits and plan costs."
        ),
    },
    {
        "name": "Invoices",
        "description": (
            "FHIR R4 Invoice resources — bills: who is billed, the issuer and account, the line "
            "items with their price components and the net and gross totals."
        ),
    },
    # ── Documents & Provenance ────────────────────────────────────────────────
    {
        "name": "DocumentReferences",
        "description": (
            "FHIR R4 DocumentReference resources — references to clinical documents such as "
            "discharge summaries, referral letters, imaging reports, and consent forms."
        ),
    },
    {
        "name": "Provenances",
        "description": (
            "FHIR R4 Provenance resources — information about the creation, revision, and authorship "
            "of other resources. Used for audit trails and data lineage."
        ),
    },
    {
        "name": "AuditEvents",
        "description": (
            "FHIR R4 AuditEvent resources — records of security-relevant events such as login, "
            "data access, and resource modifications. Append-only: created, read and searched, never changed or deleted."
        ),
    },
    # ── Forms ─────────────────────────────────────────────────────────────────
    {
        "name": "Questionnaires",
        "description": (
            "FHIR R4 Questionnaire resources - structured sets of questions that guide the collection of "
            "answers. The whole resource, including the nested item tree, is stored as sent; searchable by "
            "url, name, title, status, version, date, effective period, jurisdiction, use context and more."
        ),
    },
    {
        "name": "QuestionnaireResponses",
        "description": (
            "FHIR R4 QuestionnaireResponse resources — structured sets of answers to a Questionnaire. "
            "Supports nested items and all FHIR R4 answer value types (string, integer, boolean, "
            "Coding, date, etc.)."
        ),
    },
    # ── Quality Reporting ─────────────────────────────────────────────────────
    {
        "name": "Measures",
        "description": (
            "FHIR R4 Measure resources — quality measure or clinical quality measure definitions."
        ),
    },
    {
        "name": "MeasureReports",
        "description": (
            "FHIR R4 MeasureReport resources — results of the calculation of quality measures."
        ),
    },
    {
        "name": "MedicationStatements",
        "description": (
            "FHIR R4 MedicationStatement resources - records of a medication that is being consumed, has been "
            "consumed, or may be taken by a patient. Searchable by status, medication code, subject, context, "
            "effective date and more."
        ),
    },
    {
        "name": "MedicationAdministrations",
        "description": (
            "FHIR R4 MedicationAdministration resources — event of a patient consuming or being administered a medication."
        ),
    },
    {
        "name": "MedicationDispenses",
        "description": (
            "FHIR R4 MedicationDispense resources — supply of a medication to a patient or consumer, along with instructions for use."
        ),
    },
    # ── Terminology ───────────────────────────────────────────────────────────
    {
        "name": "Terminology",
        "description": (
            "Medical terminology lookup and validation — ICD-10-CM, LOINC, RxNorm, SNOMED CT, "
            "and FHIR R4 built-in code systems. Supports concept search, value set expansion, "
            "field binding validation, code translation, and org-specific custom concepts."
        ),
    },
    # ── Infrastructure ────────────────────────────────────────────────────────
    {
        "name": "Capability",
        "description": (
            "GET /api/fhir/v1/metadata — FHIR R4 CapabilityStatement generated from the search "
            "registries: supported resources, interactions, search parameters and includes."
        ),
    },
    {
        "name": "Health",
        "description": (
            "Server liveness and readiness probes. No authentication required. "
            "GET /health — process alive check. GET /health/ready — DB + Redis reachability check."
        ),
    },
]
