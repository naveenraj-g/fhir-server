"""HL7 validator sidecar: which failures are "system errors" (fall back to
native) and which are not, how its answers map to our error shape, and how
profiles reach it (a shared folder + one validator session per profile set)."""

import json

import httpx
import pytest

from app.core.config import settings
from app.errors.fhir_codes import IssueType
from app.errors.infrastructure import ValidatorUnavailableError
from app.fhir.validation import dispatch, java_validator
from app.fhir.validation.java_validator import JavaValidatorUnavailable

_DOC = {"resourceType": "Organization", "name": "X"}
_NATIVE = [{"field": "native", "message": "from native"}]
_JAVA_INVALID = [{"field": "name", "message": "java says no"}]
_PROFILE = "http://hl7.org/fhir/StructureDefinition/Organization"


def _outcome(*issues):
    """The wrapper's /validate answer for one file."""
    return {"outcomes": [{"fileInfo": {}, "issues": list(issues)}]}


def _sidecar(monkeypatch, handler):
    monkeypatch.setattr(
        java_validator,
        "_client",
        lambda: httpx.AsyncClient(
            base_url="http://sidecar", transport=httpx.MockTransport(handler)
        ),
    )


async def _validate():
    return await java_validator.validate_via_java(
        "Organization", _DOC, profile_url=_PROFILE
    )


# -- classification (java_validator.validate_via_java) -------------------------


async def test_connect_error_is_unavailable(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("refused")

    _sidecar(monkeypatch, handler)
    with pytest.raises(JavaValidatorUnavailable):
        await _validate()


async def test_timeout_is_unavailable(monkeypatch):
    def handler(request):
        raise httpx.ReadTimeout("slow")

    _sidecar(monkeypatch, handler)
    with pytest.raises(JavaValidatorUnavailable):
        await _validate()


async def test_5xx_is_unavailable(monkeypatch):
    _sidecar(monkeypatch, lambda request: httpx.Response(503))
    with pytest.raises(JavaValidatorUnavailable):
        await _validate()


async def test_non_json_200_is_unavailable(monkeypatch):
    _sidecar(monkeypatch, lambda request: httpx.Response(200, text="<html>"))
    with pytest.raises(JavaValidatorUnavailable):
        await _validate()


async def test_4xx_is_not_unavailable(monkeypatch):
    _sidecar(monkeypatch, lambda request: httpx.Response(400, json={}))
    with pytest.raises(httpx.HTTPStatusError):
        await _validate()


async def test_validation_errors_are_returned_not_raised(monkeypatch):
    outcome = _outcome(
        {"level": "ERROR", "type": "INVARIANT", "location": "Organization", "message": "org-1 failed"},
        {"level": "WARNING", "type": "INFORMATIONAL", "location": "Organization", "message": "just a hint"},
        {"level": "ERROR", "type": "CODEINVALID", "location": "Organization.type[0]", "message": "bad code"},
        {"level": "FATAL", "type": "SOMETHINGNEW", "message": "odd"},
    )
    _sidecar(monkeypatch, lambda request: httpx.Response(200, json=outcome))
    errors = await _validate()
    assert [e["message"] for e in errors] == ["org-1 failed", "bad code", "odd"]
    assert errors[0]["issue_type"] == IssueType.INVARIANT
    assert errors[1]["field"] == "Organization.type[0]"
    assert errors[1]["issue_type"] == IssueType.CODE_INVALID
    # An issue type this project has no member for is left out, not an error,
    # and a missing location is the root.
    assert "issue_type" not in errors[2] and errors[2]["field"] == "(root)"


async def test_server_error_with_live_validator_names_the_reason(monkeypatch):
    """The wrapper answers a bad request (unknown profile, ...) with a bare 500
    too: when it still answers /validator/version, say what it complained about."""

    def handler(request):
        if request.url.path == "/validator/version":
            return httpx.Response(200, json={})
        return httpx.Response(500, text="Unable to resolve profile")

    _sidecar(monkeypatch, handler)
    with pytest.raises(JavaValidatorUnavailable, match="Unable to resolve profile"):
        await _validate()


async def test_request_envelope_and_session_reuse(monkeypatch):
    """The request names the profile, the FHIR version and the terminology
    server, and the session id the validator issues is sent back on the next
    request (it ignores an id it did not issue and rebuilds its engine)."""
    monkeypatch.setattr(java_validator, "_sessions", {})
    seen = []

    def handler(request):
        body = json.loads(request.content)
        seen.append(body)
        return httpx.Response(200, json={**_outcome(), "sessionId": "issued-by-validator"})

    _sidecar(monkeypatch, handler)
    await _validate()
    await _validate()
    first, second = seen
    context = first["validationContext"]
    assert context["profiles"] == [_PROFILE] and context["sv"] == "4.0.1"
    assert "txServer" in context and "displayWarnings" in context
    assert json.loads(first["filesToValidate"][0]["fileContent"]) == _DOC
    assert "sessionId" not in first
    assert second["sessionId"] == "issued-by-validator"


async def test_profile_is_written_and_moves_the_session(monkeypatch, tmp_path):
    """A registered profile becomes a file the validator is told to load; an
    edit is a new file (the old one goes) and a different session key, which is
    what makes the validator read it again."""
    cfg = settings.fhir_validation.java_validator
    monkeypatch.setattr(cfg, "profiles_dir", str(tmp_path))
    monkeypatch.setattr(cfg, "validator_profiles_dir", "/profiles")
    monkeypatch.setattr(java_validator, "_registered", {})
    monkeypatch.setattr(java_validator, "_sessions", {})
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={**_outcome(), "sessionId": "s"})

    _sidecar(monkeypatch, handler)
    sd = {"resourceType": "StructureDefinition", "url": "https://x.test/sd/org", "v": 1}
    base_key = java_validator._session_id()
    await java_validator.validate_via_java(
        "Organization", _DOC, profile_url=sd["url"], layer="country_in", structure_definition=sd
    )
    (written,) = list(tmp_path.glob("*.json"))
    assert json.loads(written.read_text()) == sd
    assert sent[-1]["validationContext"]["igs"] == [f"/profiles/{written.name}"]
    first_key = java_validator._session_id()
    assert first_key != base_key

    sd2 = {**sd, "v": 2}
    await java_validator.ensure_profile_registered("Organization", "country_in", sd2)
    (rewritten,) = list(tmp_path.glob("*.json"))
    assert rewritten.name != written.name and json.loads(rewritten.read_text()) == sd2
    assert java_validator._session_id() not in (base_key, first_key)

    # A base R4 profile is built into the validator: nothing is written.
    await java_validator.ensure_profile_registered(
        "Organization", "base", {"url": _PROFILE}
    )
    assert len(list(tmp_path.glob("*.json"))) == 1


# -- dispatch.validate_resource --------------------------------------------------


@pytest.fixture
def java_backend(monkeypatch):
    cfg = settings.fhir_validation
    monkeypatch.setattr(cfg, "enabled", True)
    monkeypatch.setattr(cfg, "backend", "java_validator")
    monkeypatch.setattr(cfg, "country", None)  # no profile lookups -> no DB
    monkeypatch.setattr(cfg.java_validator, "fallback_to_native", True)
    monkeypatch.setattr(dispatch, "validate_base_r4", lambda rt, doc: _NATIVE)
    return cfg


def _java_raises(monkeypatch):
    async def boom(*a, **k):
        raise JavaValidatorUnavailable("down")

    monkeypatch.setattr(dispatch, "validate_via_java", boom)


async def test_system_error_falls_back_to_native(monkeypatch, java_backend):
    _java_raises(monkeypatch)
    assert await dispatch.validate_resource("Organization", _DOC) == _NATIVE


async def test_system_error_without_fallback_is_503(monkeypatch, java_backend):
    monkeypatch.setattr(java_backend.java_validator, "fallback_to_native", False)
    _java_raises(monkeypatch)
    with pytest.raises(ValidatorUnavailableError) as exc:
        await dispatch.validate_resource("Organization", _DOC)
    assert exc.value.status_code == 503


async def test_validation_failure_never_falls_back(monkeypatch, java_backend):
    async def invalid(*a, **k):
        return _JAVA_INVALID

    monkeypatch.setattr(dispatch, "validate_via_java", invalid)
    assert await dispatch.validate_resource("Organization", _DOC) == _JAVA_INVALID


async def test_4xx_from_sidecar_propagates_not_fallback(monkeypatch, java_backend):
    async def bad_request(*a, **k):
        raise httpx.HTTPStatusError(
            "bad",
            request=httpx.Request("POST", "http://s"),
            response=httpx.Response(400),
        )

    monkeypatch.setattr(dispatch, "validate_via_java", bad_request)
    with pytest.raises(httpx.HTTPStatusError):
        await dispatch.validate_resource("Organization", _DOC)


async def test_master_switch_off_skips_everything(monkeypatch, java_backend):
    monkeypatch.setattr(java_backend, "enabled", False)

    async def must_not_run(*a, **k):
        raise AssertionError("validator was called")

    monkeypatch.setattr(dispatch, "validate_via_java", must_not_run)
    monkeypatch.setattr(dispatch, "validate_base_r4", must_not_run)
    assert await dispatch.validate_resource("Organization", _DOC) == []


async def test_native_backend_unaffected(monkeypatch, java_backend):
    monkeypatch.setattr(java_backend, "backend", "native")
    assert await dispatch.validate_resource("Organization", _DOC) == _NATIVE


def test_validate_resource_strips_server_managed_elements(monkeypatch):
    """A patch is merged onto the served form, whose meta.extension is the
    server's own bookkeeping; the validator must never see it."""
    import asyncio

    from app.core.config import settings
    from app.fhir.validation import dispatch

    seen = {}

    def fake_base(resource_type, resource):
        seen.update(resource)
        return []

    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")
    monkeypatch.setattr(dispatch, "validate_base_r4", fake_base)
    served = {
        "resourceType": "Location",
        "id": "230001",
        "meta": {"extension": [{"url": "https://fhir-server.dev/x/org-id"}]},
        "name": "A",
    }
    asyncio.run(dispatch.validate_resource("Location", served))
    assert seen == {"resourceType": "Location", "name": "A"}
