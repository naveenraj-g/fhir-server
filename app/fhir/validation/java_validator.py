"""Validation backend that delegates to the HL7 FHIR validator sidecar
(docker/fhir-validator/): hapifhir/org.hl7.fhir.validator-wrapper, a REST
wrapper around HL7's own validator core. It replaced the older
inferno-framework wrapper, which asked tx.fhir.org in a request style that
server now refuses (every coded field failed with "cache-id is no longer
supported"). See docs/fhir-validator-migration-report.md for the trial that
led here and docs/structure-definitions/12-three-layer-validation-architecture.md
for what this backend trades off against `base_r4.py`'s native path.

How the new wrapper differs, and what this module does about it:

* There is no `POST /profiles`. Profiles are loaded as "igs" (here: individual
  StructureDefinition files in a folder both this app and the validator can
  read) when a validation *session* is created, and are NOT re-read on an
  existing session. So this module writes each profile to `profiles_dir`,
  and derives the session id from exactly the set of profile files (and their
  content) it has registered: a new or edited profile changes the id, which
  makes the validator build a fresh engine that reads the files again. An id
  the validator doesn't know is simply created from the request, so a
  restarted validator recovers by itself, because every request carries the
  full context.
* One engine holds the base R4 definitions, the country profile and every
  organization profile; each request names the profile it wants in
  `profiles`. That is one engine (about 1 GiB) rather than one per tenant.
* A configuration mistake and an outage are both HTTP 500, with an empty or
  plain-text body. After a 500 this module asks the validator for its version:
  if it answers, the reason is logged as a request the validator could not
  run (still a system error, so the caller's fallback applies), otherwise it
  is an outage.

Profile registration reads a country layer's StructureDefinition from the
fhir_profile DB table (behind FhirProfileService's cache-aside layer,
app/services/fhir_profile/core.py); dispatch.py resolves which
structure_definition (if any) applies and passes it in here."""

import asyncio
import hashlib
import json
import os
import re
import uuid
from pathlib import Path

import httpx

from app.core.config import settings
from app.core.logging import get_logger
from app.errors.fhir_codes import IssueType
from app.fhir.versions import R4, RESOURCE_VERSIONS, fhir_version

logger = get_logger(__name__)

# The validator already ships every base R4 definition, so a profile under
# this namespace is never written to disk or loaded.
_HL7_BASE_PREFIX = "http://hl7.org/fhir/StructureDefinition/"

# url slug -> (sha256 of the stored document, path of that file as the
# *validator* sees it). One entry per profile this process has registered. The
# validator's session id and its `igs` list are both derived from it, so what
# is registered here is exactly what a request asks the validator to load.
_registered: dict[str, tuple[str, str]] = {}

# Our key for a set of profiles (see _session_id) -> the session id the
# *validator* issued for it. The validator ignores a session id it did not
# issue and builds a new engine (about 1 GiB, 3-13 s), so the id from each
# response has to be sent back on the next request. A validator that restarts,
# or drops an idle session, simply answers with a new id, which replaces the
# stale one here.
_sessions: dict[str, str] = {}
# One lock per key: a burst of requests arriving before the engine exists would
# otherwise each ask the validator to build its own. Only the first builds; the
# rest wait for it and then reuse it.
_session_locks: dict[str, asyncio.Lock] = {}


class JavaValidatorUnavailable(Exception):
    """The sidecar could not be *used* — unreachable, timed out, dropped the
    connection, answered 5xx, or returned a body that isn't JSON. A
    system-level failure, deliberately distinct from a resource that was
    validated and found invalid (that is an ordinary list of errors returned
    by validate_via_java()). dispatch.validate_resource() falls back to the
    native validator on this exception and on nothing else."""


# The wrapper reports an issue's type as a bare upper-case word
# (CODEINVALID), where FHIR spells the code with a hyphen (code-invalid).
_ISSUE_TYPES = {t.value.replace("-", "").upper(): t for t in IssueType}


def _client() -> httpx.AsyncClient:
    cfg = settings.fhir_validation.java_validator
    return httpx.AsyncClient(
        base_url=cfg.base_url,
        timeout=httpx.Timeout(cfg.timeout_seconds, connect=cfg.connect_timeout_seconds),
    )


def _slug(url: str) -> str:
    """A file-name stem made from a profile's canonical URL (which is unique
    per profile), so two layers of one resource type never share a file."""
    return re.sub(r"[^A-Za-z0-9._]+", "_", url).strip("_")[:160]


def _file_name(url: str, digest: str) -> str:
    """`<url slug>-<first 12 hex of the content digest>.json`."""
    return f"{_slug(url)}-{digest[:12]}.json"


def _digest(structure_definition: dict) -> str:
    canonical = json.dumps(structure_definition, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _write_profile(directory: Path, file_name: str, document: dict) -> None:
    """Write atomically (temp file, then replace), so the validator — or
    another API worker writing the same profile — never reads half a file.

    The file name carries the document's digest and is never overwritten, so
    an edited profile is a new file next to the old one (an open file cannot
    be replaced on Windows, which is where a bind-mounted folder is read by
    the container while the API on the host writes it). Older versions of the
    same profile are removed afterwards, best effort."""
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / file_name
    if not target.exists():
        temporary = directory / f".{file_name}.{uuid.uuid4().hex}.tmp"
        temporary.write_text(json.dumps(document), encoding="utf-8")
        os.replace(temporary, target)
    prefix = file_name.rsplit("-", 1)[0] + "-"
    for old in directory.glob(prefix + "*.json"):
        if old.name != file_name:
            try:
                old.unlink()
            except OSError:
                pass  # still open by the validator; removed next time


def _session_id(extra: dict[str, tuple[str, str]] | None = None) -> str:
    """The id of the validator session holding exactly the registered profile
    files (plus `extra`, for a profile that is only being checked)."""
    entries = {**_registered, **(extra or {})}
    if not entries:
        return "fhir-server-base"
    joined = "|".join(
        f"{name}:{digest}" for name, (digest, _) in sorted(entries.items())
    )
    return "fhir-server-" + hashlib.sha256(joined.encode("utf-8")).hexdigest()[:20]


def _version_session_id(version: str) -> str:
    """The session of a resource served in another FHIR version than the profiles' R4: base
    definitions only (a country / organization profile derives from the R4 base, so it cannot
    be loaded next to R5)."""
    return f"fhir-server-base-{version}"


def _igs(extra: dict[str, tuple[str, str]] | None = None) -> list[str]:
    entries = {**_registered, **(extra or {})}
    return [path for _, (_, path) in sorted(entries.items())]


def _tx_server(version: str | None) -> str | None:
    """The terminology server for a validation in `version`: a terminology server answers for
    one FHIR version, so a resource served in R5 needs the R5 address."""
    cfg = settings.fhir_validation.java_validator
    if version is None or version == cfg.fhir_version:
        return cfg.tx_server
    if cfg.tx_server_r5:
        return cfg.tx_server_r5
    if cfg.tx_server and cfg.tx_server.rstrip("/").endswith("/r4"):
        return cfg.tx_server.rstrip("/")[: -len("/r4")] + "/r5"
    return cfg.tx_server


def _validation_context(
    profile_url: str, igs: list[str], version: str | None = None
) -> dict:
    cfg = settings.fhir_validation.java_validator
    context = {
        "sv": version or cfg.fhir_version,
        "igs": igs,
        "profiles": [profile_url],
        "txServer": _tx_server(version),
        "displayWarnings": cfg.display_warnings,
    }
    return context


async def _ensure_registered(
    resource_type: str, layer: str, structure_definition: dict
) -> None:
    """Make `structure_definition` available to the validator: write it to the
    shared folder and remember it, which also moves the session id on so the
    validator reads it. Nothing happens when the same document is already
    registered, so calling this on every request costs one dict lookup."""
    url = structure_definition.get("url")
    if not url:
        raise ValueError("structure_definition.url is required")
    if url.startswith(_HL7_BASE_PREFIX):
        return
    cfg = settings.fhir_validation.java_validator
    key = _slug(url)
    digest = _digest(structure_definition)
    file_name = _file_name(url, digest)
    if _registered.get(key, ("", ""))[0] == digest:
        return
    try:
        _write_profile(Path(cfg.profiles_dir), file_name, structure_definition)
    except OSError as exc:
        # Not writable: the validator cannot be given the profile. A system
        # failure, so the caller's fallback decides what happens next.
        raise JavaValidatorUnavailable(
            f"Cannot write validator profile folder {cfg.profiles_dir!r}: {exc}"
        ) from exc
    _registered[key] = (
        digest,
        f"{cfg.validator_profiles_dir.rstrip('/')}/{file_name}",
    )
    logger.info(
        "Registered profile with the FHIR validator",
        extra={
            "event": "fhir_validation.profile_registered",
            "resource_type": resource_type,
            "layer": layer,
            "url": url,
        },
    )


async def ensure_profile_registered(
    resource_type: str, layer: str, structure_definition: dict
) -> None:
    """Public entrypoint onto _ensure_registered() above, for a caller
    that wants to register a profile outside the normal per-request
    validate_via_java() path — app.fhir.validation.dispatch's startup
    preload, and an organization profile's country parent."""
    await _ensure_registered(resource_type, layer, structure_definition)


def _issue_to_error(issue: dict) -> dict:
    """One validator issue -> this project's own {"field", "message",
    "issue_type"} shape (the one FhirValidationError's `errors` list expects),
    so callers never need to know which backend produced it."""
    error = {
        "field": issue.get("location") or "(root)",
        "message": issue.get("message") or "",
    }
    issue_type = _ISSUE_TYPES.get(str(issue.get("type") or "").upper())
    if issue_type is not None:
        error["issue_type"] = issue_type
    return error


def _issues_to_errors(response_body: dict) -> list[dict]:
    """Converts the validator's `outcomes[].issues[]` into this project's
    error shape. Only ERROR and FATAL become failures; warnings and
    information (e.g. the base spec's own "should have narrative" rule, or a
    wrong display text when `display_warnings` is on) are logged, not
    surfaced as validation failures."""
    errors = []
    for outcome in response_body.get("outcomes", []):
        for issue in outcome.get("issues", []):
            level = str(issue.get("level") or "").upper()
            if level in ("ERROR", "FATAL"):
                errors.append(_issue_to_error(issue))
            elif level == "WARNING":
                logger.info(
                    "FHIR validator warning (not a validation failure)",
                    extra={
                        "event": "fhir_validation.java_warning",
                        "detail": issue.get("message") or "",
                    },
                )
    return errors


async def _explain_server_error(response: httpx.Response) -> str:
    """The wrapper answers a bad request (unknown profile, unreachable
    terminology server, ...) with the same 500 as a crash. Ask it for its
    version: an answer means it is alive and the request was the problem."""
    detail = response.text.strip()[:500] or "empty response body"
    try:
        async with _client() as client:
            alive = (await client.get("/validator/version")).status_code == 200
    except httpx.HTTPError:
        alive = False
    if alive:
        logger.error(
            "FHIR validator is up but could not run this validation",
            extra={
                "event": "fhir_validation.validator_rejected_request",
                "detail": detail,
            },
        )
        return f"FHIR validator could not run the validation: {detail}"
    return f"FHIR validator returned HTTP {response.status_code}"


async def _post_validate(
    resource: dict,
    profile_url: str,
    session_key: str,
    igs: list[str],
    version: str | None = None,
) -> dict:
    """POST one resource to /validate and return the response body. The
    engine for `session_key` is built by one request at a time (see
    _session_locks)."""

    async def send() -> dict:
        body = {
            "validationContext": _validation_context(profile_url, igs, version),
            "filesToValidate": [
                {
                    "fileName": "resource.json",
                    "fileContent": json.dumps(resource),
                    "fileType": "json",
                }
            ],
        }
        if session_key in _sessions:
            body["sessionId"] = _sessions[session_key]
        async with _client() as client:
            response = await client.post("/validate", json=body)
        if response.status_code >= 500:
            raise JavaValidatorUnavailable(await _explain_server_error(response))
        # A 4xx is a bad request (our bug or config), not an outage — never
        # masked by a fallback.
        response.raise_for_status()
        result = response.json()
        if result.get("sessionId"):
            _sessions[session_key] = result["sessionId"]
        return result

    try:
        if session_key in _sessions:
            return await send()
        async with _session_locks.setdefault(session_key, asyncio.Lock()):
            return await send()
    except httpx.TransportError as exc:
        # ConnectError, ConnectTimeout, ReadTimeout, NetworkError, ProtocolError…
        raise JavaValidatorUnavailable(
            f"FHIR validator unreachable: {type(exc).__name__}"
        ) from exc
    except ValueError as exc:
        # response.json() on a 2xx that isn't JSON — the sidecar is misbehaving.
        raise JavaValidatorUnavailable(
            "FHIR validator returned a non-JSON response"
        ) from exc


async def warm_up() -> None:
    """Build the validation session for the profiles registered so far, so the
    first real request does not pay the 12-30 s engine load. Best effort."""
    profile_url = _HL7_BASE_PREFIX + "Basic"
    try:
        await _post_validate(
            {"resourceType": "Basic"}, profile_url, _session_id(), _igs()
        )
    except (JavaValidatorUnavailable, httpx.HTTPError) as exc:
        logger.warning(
            "FHIR validator warm-up failed — the first validation will build the engine",
            extra={"event": "fhir_validation.warm_up_failed", "reason": str(exc)},
        )
    # A resource served in another FHIR version has its own engine (its own core package).
    for version in {fhir_version(t) for t in RESOURCE_VERSIONS} - {R4}:
        try:
            await _post_validate(
                {"resourceType": "Basic"},
                profile_url,
                _version_session_id(version),
                [],
                version,
            )
        except (JavaValidatorUnavailable, httpx.HTTPError) as exc:
            logger.warning(
                "FHIR validator warm-up failed for FHIR %s — the first validation will "
                "build the engine",
                version,
                extra={"event": "fhir_validation.warm_up_failed", "reason": str(exc)},
            )


async def check_profile_registers(
    structure_definition: dict, parent: dict | None = None
) -> list[dict]:
    """Loads a candidate profile into a throwaway session and validates a
    minimal resource against it, to surface what the validator objects to in
    the profile itself (an unresolvable parent, a differential it cannot build
    a snapshot from) — used by the profile authoring write path to reject a
    candidate before it is persisted. `parent` is the candidate's own parent
    StructureDefinition when that is not a base R4 one, so the check does not
    fail for a parent this process has not registered yet.

    Best effort, not a guarantee: the candidate is only checked as far as the
    validator goes. Problems with the *minimal resource* (it lacks the
    elements the profile requires) are expected and ignored; only failures to
    build or resolve the profile count."""
    url = structure_definition.get("url")
    if not url:
        return [{"field": "(root)", "message": "structure_definition.url is required"}]
    cfg = settings.fhir_validation.java_validator
    resource_type = structure_definition.get("type") or "Basic"

    # Candidate (and parent) files live apart from the registered ones, so a
    # rejected profile never ends up in the real session.
    check_dir = Path(cfg.profiles_dir) / "candidates"
    extra: dict[str, tuple[str, str]] = {}
    documents = [structure_definition]
    if parent is not None and not str(parent.get("url", "")).startswith(
        _HL7_BASE_PREFIX
    ):
        documents.insert(0, parent)
    try:
        for document in documents:
            digest = _digest(document)
            name = "candidate-" + _file_name(document["url"], digest)
            _write_profile(check_dir, name, document)
            extra["candidate-" + _slug(document["url"])] = (
                digest,
                f"{cfg.validator_profiles_dir.rstrip('/')}/candidates/{name}",
            )
    except OSError as exc:
        raise JavaValidatorUnavailable(
            f"Cannot write validator profile folder {cfg.profiles_dir!r}: {exc}"
        ) from exc

    # Registered files that share a canonical URL with a candidate would give
    # the validator two definitions of one profile: leave those out.
    candidate_urls = {d["url"] for d in documents}
    own = {
        key: entry
        for key, entry in _registered.items()
        if key not in {_slug(u) for u in candidate_urls}
    }
    entries = {**own, **extra}
    session_id = (
        "fhir-server-check-"
        + hashlib.sha256(
            "|".join(f"{n}:{d}" for n, (d, _) in sorted(entries.items())).encode()
        ).hexdigest()[:20]
    )
    igs = [path for _, (_, path) in sorted(entries.items())]

    try:
        body = await _post_validate(
            {"resourceType": resource_type}, url, session_id, igs
        )
    except JavaValidatorUnavailable as exc:
        message = str(exc)
        # "could not run the validation: ..." means the validator is up and
        # refused the profile (unknown parent, no snapshot): the candidate is
        # at fault. An outage is not the candidate's fault.
        if "could not run" in message:
            return [{"field": "(root)", "message": message}]
        raise

    errors = []
    for error in _issues_to_errors(body):
        text = error["message"].lower()
        if any(
            word in text for word in ("snapshot", "unable to", "could not be resolved")
        ):
            errors.append(error)
    return errors


async def validate_via_java(
    resource_type: str,
    fhir_resource: dict,
    *,
    profile_url: str,
    layer: str | None = None,
    structure_definition: dict | None = None,
    version: str | None = None,
) -> list[dict]:
    """Validates `fhir_resource` (true FHIR JSON, same shape validate_base_r4()
    takes) against `profile_url` via the FHIR validator sidecar.

    `version` is the FHIR version of a resource served in a version other than the
    configured one (see app/fhir/versions.py): it is validated against that version's base
    definition in its own session, with no country / organization profile.

    `layer=None` (the default) means "plain base R4" — every base R4
    definition ships with the validator itself, so nothing needs registering
    first; this is also the only way validation can work at all for a
    resource_type this project hasn't authored a country profile for.

    Pass an actual `layer` (e.g. "country_in") together with
    `structure_definition` (the real StructureDefinition dict, already
    resolved by dispatch.py from FhirProfileService) only for a profile this
    project authored itself: it is written to the shared profile folder first
    if this process hasn't already."""
    if version is not None:
        body = await _post_validate(
            fhir_resource, profile_url, _version_session_id(version), [], version
        )
        return _issues_to_errors(body)
    if layer is not None and structure_definition is None:
        raise ValueError("structure_definition is required when layer is set")
    if layer is not None:
        await _ensure_registered(resource_type, layer, structure_definition)
    body = await _post_validate(fhir_resource, profile_url, _session_id(), _igs())
    return _issues_to_errors(body)
