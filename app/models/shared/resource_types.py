"""The R4 resource type names, for `Reference(Any)` search parameters.

A `Reference(Any)` element (DetectedIssue.implicated, Observation.focus, ...) may name any
resource type, so its `SearchParam.targets` is this whole list - the spec's own, not a
hand-typed guess. A plain reference search (`implicated=Foo/5`) then accepts any valid R4 type
and rejects a made-up one; chaining and `_include` are limited to the types that are rebuilt on
this server (`SearchParam.chain_targets`), whatever the list says.
"""

from app.models.questionnaire.enums import QuestionnaireSubjectType

# HL7's closed `resource-types` code system (148 codes in R4), already held as an enum for
# Questionnaire.subjectType. As a *code list* it is complete.
RESOURCE_TYPE_CODES: tuple[str, ...] = tuple(t.value for t in QuestionnaireSubjectType)

# Codes in that list that no search parameter may target: `Resource` and `DomainResource` are
# abstract, and HL7 leaves `Parameters` out of the target list of every Reference(Any) search
# parameter (checked by scripts/audit_hl7_live.py).
_NOT_REFERENCE_TARGETS = frozenset({"Resource", "DomainResource", "Parameters"})

# What a Reference(Any) search parameter accepts (145 types).
ANY_RESOURCE_TYPES: tuple[str, ...] = tuple(
    t for t in RESOURCE_TYPE_CODES if t not in _NOT_REFERENCE_TARGETS
)


def is_any(targets: tuple[str, ...]) -> bool:
    """True for the target list of a Reference(Any) parameter."""
    return targets is ANY_RESOURCE_TYPES
