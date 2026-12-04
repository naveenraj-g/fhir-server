# FHIR R4 resource implementation checklist

Every resource of the HL7 FHIR R4 resource index (https://hl7.org/fhir/R4/resourcelist.html), in HL7's own grouping and categories. `[x]` = built and served by this server, `[ ]` = not built yet.

**94 of 146 resources implemented (52 not yet).**

| Group | Implemented | Total |
|---|---|---|
| Foundation | 10 | 30 |
| Base | 24 | 26 |
| Clinical | 37 | 39 |
| Financial | 14 | 16 |
| Specialized | 9 | 35 |

## Foundation

### Conformance

- [ ] CapabilityStatement
- [ ] StructureDefinition
- [ ] ImplementationGuide
- [ ] SearchParameter
- [ ] MessageDefinition
- [ ] OperationDefinition
- [ ] CompartmentDefinition
- [ ] StructureMap
- [ ] GraphDefinition
- [ ] ExampleScenario

### Terminology

- [ ] CodeSystem
- [ ] ValueSet
- [ ] ConceptMap
- [ ] NamingSystem
- [ ] TerminologyCapabilities

### Security

- [x] Provenance
- [x] AuditEvent
- [x] Consent

### Documents

- [x] Composition
- [x] DocumentManifest
- [x] DocumentReference
- [ ] CatalogEntry

### Other

- [x] Basic
- [ ] Binary
- [ ] Bundle
- [x] Linkage
- [x] MessageHeader
- [ ] OperationOutcome
- [ ] Parameters
- [x] Subscription

## Base

### Individuals

- [x] Patient
- [x] Practitioner
- [x] PractitionerRole
- [x] RelatedPerson
- [x] Person
- [x] Group

### Entities #1

- [x] Organization
- [x] OrganizationAffiliation
- [x] HealthcareService
- [x] Endpoint
- [x] Location

### Entities #2

- [x] Substance
- [ ] BiologicallyDerivedProduct
- [x] Device
- [x] DeviceMetric

### Workflow

- [x] Task
- [x] Appointment
- [x] AppointmentResponse
- [x] Schedule
- [x] Slot
- [ ] VerificationResult

### Management

- [x] Encounter
- [x] EpisodeOfCare
- [x] Flag
- [x] List
- [x] Library

## Clinical

### Summary

- [x] AllergyIntolerance
- [x] AdverseEvent
- [x] Condition
- [x] Procedure
- [x] FamilyMemberHistory
- [x] ClinicalImpression
- [x] DetectedIssue

### Diagnostics

- [x] Observation
- [x] Media
- [x] DiagnosticReport
- [x] Specimen
- [x] BodyStructure
- [x] ImagingStudy
- [x] QuestionnaireResponse
- [ ] MolecularSequence

### Medications

- [x] MedicationRequest
- [x] MedicationAdministration
- [x] MedicationDispense
- [x] MedicationStatement
- [x] Medication
- [x] MedicationKnowledge
- [x] Immunization
- [x] ImmunizationEvaluation
- [x] ImmunizationRecommendation

### Care Provision

- [x] CarePlan
- [x] CareTeam
- [x] Goal
- [x] ServiceRequest
- [x] NutritionOrder
- [x] VisionPrescription
- [x] RiskAssessment
- [x] RequestGroup

### Request & Response

- [x] Communication
- [x] CommunicationRequest
- [x] DeviceRequest
- [x] DeviceUseStatement
- [ ] GuidanceResponse
- [x] SupplyRequest
- [x] SupplyDelivery

## Financial

### Support

- [x] Coverage
- [x] CoverageEligibilityRequest
- [x] CoverageEligibilityResponse
- [ ] EnrollmentRequest
- [ ] EnrollmentResponse

### Billing

- [x] Claim
- [x] ClaimResponse
- [x] Invoice

### Payment

- [x] PaymentNotice
- [x] PaymentReconciliation

### General

- [x] Account
- [x] ChargeItem
- [x] ChargeItemDefinition
- [x] Contract
- [x] ExplanationOfBenefit
- [x] InsurancePlan

## Specialized

### Public Health & Research

- [x] ResearchStudy
- [x] ResearchSubject

### Definitional Artifacts

- [x] ActivityDefinition
- [ ] DeviceDefinition
- [ ] EventDefinition
- [x] ObservationDefinition
- [x] PlanDefinition
- [x] Questionnaire
- [x] SpecimenDefinition

### Evidence-Based Medicine

- [ ] ResearchDefinition
- [ ] ResearchElementDefinition
- [ ] Evidence
- [ ] EvidenceVariable
- [ ] EffectEvidenceSynthesis
- [ ] RiskEvidenceSynthesis

### Quality Reporting & Testing

- [x] Measure
- [x] MeasureReport
- [ ] TestScript
- [ ] TestReport

### Medication Definition

- [ ] MedicinalProduct
- [ ] MedicinalProductAuthorization
- [ ] MedicinalProductContraindication
- [ ] MedicinalProductIndication
- [ ] MedicinalProductIngredient
- [ ] MedicinalProductInteraction
- [ ] MedicinalProductManufactured
- [ ] MedicinalProductPackaged
- [ ] MedicinalProductPharmaceutical
- [ ] MedicinalProductUndesirableEffect
- [ ] SubstanceNucleicAcid
- [ ] SubstancePolymer
- [ ] SubstanceProtein
- [ ] SubstanceReferenceInformation
- [ ] SubstanceSpecification
- [ ] SubstanceSourceMaterial

---

## Resources we do not need to build as an API and database schema

This is a proposal, made from how this server works; change it as you see fit. These resources are not clinical or administrative records that clients create, search and update. They are either protocol machinery, handled by another part of the server, or specialised content that nothing here needs. Building a `content` table, search index and CRUD routes for them would add code without adding a feature.

### Protocol and transport (never stored as a resource)

| Resource | Why no API / table |
|---|---|
| Bundle | A container for transport: the search engine already returns `searchset` Bundles. Batch / transaction handling would be an engine feature, not a stored resource. |
| OperationOutcome | The error and warning format. Every error already comes back as an OperationOutcome; nobody creates or searches one. |
| Parameters | The input / output wrapper of `$operations`. It exists only inside an operation call. |
| CapabilityStatement | Served read-only at `GET /metadata`, generated from the search registries. It is not stored. |
| Binary | Raw file content, not a FHIR-structured record. On hold for now (storage and download design are undecided). |

### Handled by another part of the server

| Resource | Where it is handled |
|---|---|
| StructureDefinition | The `fhir-profiles` routes hold the profiles used for validation. |
| CodeSystem, ValueSet, ConceptMap | The terminology service (`/api/v1/terminology`). |
| NamingSystem, TerminologyCapabilities | Terminology metadata; not needed beyond the terminology service. |

### Conformance and tooling definitions (skip unless a client needs them)

| Resource | Why skip |
|---|---|
| SearchParameter, OperationDefinition, CompartmentDefinition | They describe the server's own behaviour, which is fixed in code. |
| ImplementationGuide, MessageDefinition, GraphDefinition, StructureMap, ExampleScenario | Authoring and publishing artefacts for specification writers, not application data. |
| TestScript, TestReport | Test tooling for conformance testing, not clinical data. |

### Specialised content (skip unless a use case appears)

| Resource group | Why skip |
|---|---|
| MedicinalProduct* (10) and Substance* (6: NucleicAcid, Polymer, Protein, ReferenceInformation, Specification, SourceMaterial) | Regulatory product and substance definitions (IDMP), used by drug regulators and manufacturers, not by a care-delivery application. |
| Evidence, EvidenceVariable, EffectEvidenceSynthesis, RiskEvidenceSynthesis, ResearchDefinition, ResearchElementDefinition | Evidence-based-medicine research content. |
| MolecularSequence, BiologicallyDerivedProduct, VerificationResult | Genomics, biologics and data-verification specialities. |

### Not decided

These are ordinary resources that are simply not built yet; they are not part of the "skip" list: CatalogEntry, DeviceDefinition, EventDefinition, EnrollmentRequest, EnrollmentResponse, GuidanceResponse.

_Source of truth for what is built: `docs/resource-status.md`. Regenerate this list when a resource is added._
