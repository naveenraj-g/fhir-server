# FHIR validator sidecar

[`hapifhir/org.hl7.fhir.validator-wrapper`](https://github.com/hapifhir/org.hl7.fhir.validator-wrapper) —
a REST wrapper around HL7's own validator core, run from the published image
`markiantorno/validator-wrapper` (pinned to a version and a digest in the compose files; bump both together).
It replaced the older `inferno-framework/fhir-validator-wrapper`, which asked `tx.fhir.org` in a request style that
server now refuses (every coded field failed with *"the parameter 'cache-id' is no longer supported"*).
The analysis behind the move is in [`docs/fhir-validator-migration-report.md`](../../docs/fhir-validator-migration-report.md).

There is nothing to build: this folder only holds `presets.json` (an empty preset list, so the container does not
preload several engines and fill its memory) and this note.

## Running it

```
docker compose -f docker-compose.dev.yml up -d fhir-validator     # API on the host, validator on :3500
curl http://localhost:3500/validator/version
```

In `docker-compose.yml` / `docker-compose.prod.yml` the API reaches it by service name
(`FHIR_VALIDATION__JAVA_VALIDATOR__BASE_URL=http://fhir-validator:3500`, already set there).

## How the app uses it (`app/fhir/validation/java_validator.py`)

* `POST /validate` with a JSON envelope: the resource, the profile URL, the FHIR version, the terminology server and
  the profile files to load. The answer is `outcomes[].issues[]`; `ERROR` / `FATAL` become the app's errors (a 422),
  warnings are logged.
* **There is no "register a profile" endpoint.** Country and organization StructureDefinitions are written by the app
  to `fhir_validation.java_validator.profiles_dir` (a folder shared with the container as `/profiles`) and named in
  the request. The validator reads them only when it builds an engine, so the app keeps one engine per *set* of
  profiles: an edited or newly activated profile is a new file and a new session. The validator issues the session id;
  the app sends back the one it was given. A restarted validator just answers with a new id.
* One engine holds base R4, the country profile and every organization profile (about 1 GiB). The first request after a
  change takes 4-13 s; after that a validation takes about 50 ms.
* A bad request (unknown profile, unreachable terminology server) and a crash are both HTTP 500. The app asks
  `/validator/version`: if it answers, the 500's text is logged as `fhir_validation.validator_rejected_request`.
  Either way it is a *system* failure, so `fallback_to_native` decides between the weaker native check and a 503.

## Settings that matter

| Setting | Where | Why |
|---|---|---|
| `mem_limit: 4g` | compose | The JVM takes 79 % of the container's memory; without a limit it takes the host's. |
| `VALIDATION_SERVICE_PRESETS_FILE_PATH` | compose | Points at `presets.json` (`[]`): no preloaded engines. |
| `SESSION_CACHE_SIZE=4` | compose | Engines kept warm. **Do not set `SESSION_CACHE_DURATION=-1`**: in 1.0.86 it rebuilds the engine on every request (about 3 s each). |
| `fhir_validator_cache` volume on `/home/ktor/.fhir` | compose | Downloaded HL7 packages; the first start with no internet fails without them. |
| `tx_server` | `configs/config.yaml` | Where codes are checked. `http://tx.fhir.org/r4` is **not for production**; use your own FHIR terminology server (it must speak `$validate-code` / `$expand` / `$lookup`), or `null` to leave external codes unchecked. |
| `display_warnings` | `configs/config.yaml` | `true`: a wrong display text on a valid code is a warning, not a 422. |

## Not checked yet

Using this project's own `/api/v1/terminology` routes as `tx_server` (the validator expects the FHIR terminology API),
and organization profiles derived from a published guide (US Core, ABDM). See section 14 of the migration report.
