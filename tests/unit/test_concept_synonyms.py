"""The terminology concept response carries the concept's synonyms (needed by AI retrieval)."""

from types import SimpleNamespace

from app.services.terminology._shared import _concept_response

CS = SimpleNamespace(canonical_url="http://loinc.org", name="LOINC")


def concept(**extra):
    base = {"id": 1, "code": "24325-3", "display": "Hepatic function panel", "definition": "Liver blood tests.", "active": True}
    return SimpleNamespace(**base, **extra)


def test_synonyms_are_listed_sorted_and_without_duplicates():
    c = concept(synonyms=[SimpleNamespace(synonym="LFT"), SimpleNamespace(synonym="Liver function test"), SimpleNamespace(synonym="LFT")])
    response = _concept_response(c, CS)
    assert response.synonyms == ["LFT", "Liver function test"]
    assert response.definition == "Liver blood tests."


def test_a_concept_without_loaded_synonyms_answers_an_empty_list():
    # The relationship was not loaded (a lazy load would fail outside the await): never an error.
    assert _concept_response(concept(), CS).synonyms == []
