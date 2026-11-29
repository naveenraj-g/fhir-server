# FHIR validator migration report

Moving from `inferno-framework/fhir-validator-wrapper` to `hapifhir/org.hl7.fhir.validator-wrapper`.
Written 2026-11-29. No application code or configuration was changed for this report.

## 1. Summary

**Recommendation: migrate, but treat it as a redesign of the validator client and of profile loading, not a URL change.**

| Question | Answer |
|---|---|
| Does the new wrapper fix our terminology errors? | **Yes in this trial.** Old: 62 of 104 request examples failed with `tx.fhir.org` "cache was never issued" errors. New: 0. |
| Does it do everything the old one does? | **No.** There is no `POST /profiles`. Profiles, ValueSets and CodeSystems are loaded as "IGs" when a validation session is created. |
| Can our base → India → organization chain work? | **Yes**, loading the files from a folder inside the container. |
| Must ValueSets be loaded? | **Yes**, your own ones. If one is missing, the resource **passes** with only a warning. |
| US Core and ABDM? | Both load by package id and validate. |
| Commercial production use? | The software is Apache 2.0, which allows it. SNOMED CT, LOINC, the "FHIR" trademark and the public terminology server have **separate** terms (section 12). |
| Biggest costs | Memory (1 to 2.9 GiB), session management, and a client rewrite. |

### How reliable each statement is

| Label | Meaning |
|---|---|
| **Tested** | Run on this machine against both containers |
| **Docs** | Read from the project's or publisher's pages |
| **Search** | From a search result summary; the page itself was not opened |
| **Code** | From reading this repository's code; not reproduced end to end |
| **Unverified** | Not checked. Do not rely on it |

### Trial setup

| | Old | New |
|---|---|---|
| Image | local build of tag `v2.3.6` | `markiantorno/validator-wrapper:1.0.86` |
| Validator core | 6.5.18 | 7.0.3 |
| Memory limit | 2 GiB | 3 GiB |
| Machine | Docker with 6 CPUs and 7.8 GiB | same |

Temporary containers on ports 4568 and 3500 were used and removed afterwards. The `fhir-validator-dev` container was not touched. The downloaded image (about 1 GB) is still on the machine.

---

## 2. Old and new compared (Tested unless marked)

| Topic | Old (Inferno) | New (HL7) |
|---|---|---|
| Project status (Docs) | Being retired in favour of the HL7 wrapper | Active |
| Port | 4567 | 3500 (the production port is fixed in the config file) |
| Validate | `POST /validate?profile=<url>`; body is the resource | `POST /validate`; JSON envelope with settings, files and session id |
| Result | `OperationOutcome` | `outcomes[].issues[]`, `sessionId`, `validationTimes` |
| Add a profile | `POST /profiles` | No endpoint. Load with `igs` when a session is created |
| Add a ValueSet or CodeSystem | `POST /profiles` also accepts them (200, and then enforced) | Same `igs` mechanism |
| List profiles | `GET /profiles` | None (404) |
| FHIRPath evaluate | `POST /evaluate` (Docs; our app does not call it) | Not in the API |
| Version | `GET /version` | `GET /validator/version` |
| Published guides | Not used by us | `igs: ["package#version"]` downloads them |
| State | One engine for everything | One engine per session, cached (4 sessions, 60 minutes) |
| Runtime | Java 11 | Java 17 |
| Idle memory | about 750 to 810 MiB (our dev container) | about 150 MiB, 1 GiB after the first engine |
| Startup | Contacts `tx.fhir.org`; in one trial run it timed out and the container **exited** | Listening after about 4 s |

---

## 3. API reference

The `openapi.yml` you supplied matches the main paths but is **out of date or incomplete** in places:

| The spec says | Observed |
|---|---|
| Request field is `cliContext` | `validationContext` works; `cliContext` is still accepted |
| `sessionId` is required | Optional. The server creates one |
| No presets endpoint | `GET /validator/presets` exists |
| Nothing about `baseEngine` | Supported (section 7) |

### 3.1 All endpoints

| Endpoint | Purpose | Tried | Use for us |
|---|---|---|---|
| `POST /validate` | Validate one or more files | Yes | Every create and patch |
| `GET /validator/version` | Wrapper and core versions | Yes | Health check |
| `GET /validator/presets` | Preconfigured engines | 200 | Confirm our preset loaded |
| `GET /ig` | Published implementation guides (about 80 KB) | 200 | Admin: pick a guide |
| `GET /igVersions/{name}` | Versions of one guide | 200 (`ndhm.in`) | Admin: pick a version |
| `GET /versions` | Supported FHIR versions (1.0.2 to 6.0.0) | Yes | Informational |
| `POST /terminology` | Check a terminology server URL | Yes: `{"validTxServer": true}` | Check a configured server |
| `GET /txStatus` | Terminology server reachable (boolean) | Yes | Monitoring |
| `GET /packStatus` | Package server reachable (boolean) | Yes | Monitoring |

All of them can be implemented in our client. Only `/validate` and `/validator/version` are needed for the migration; the rest suit an admin or monitoring route.

### 3.2 Validate request

```json
{
  "validationContext": {
    "sv": "4.0.1",
    "igs": ["/profiles/country", "/profiles/org", "hl7.fhir.us.core#6.1.0"],
    "profiles": ["https://fhir-server.dev/fhir/StructureDefinition/in-organization"],
    "txServer": "http://tx.fhir.org/r4",
    "displayWarnings": true
  },
  "filesToValidate": [
    { "fileName": "organization.json", "fileContent": "{ \"resourceType\": \"Organization\" }", "fileType": "json" }
  ],
  "sessionId": "<value from the previous response, if any>"
}
```

| Setting | Meaning | Status |
|---|---|---|
| `sv` | FHIR version | Tested |
| `igs` | What to load: package id, folder, `.tgz`, JSON files, HTTPS URL | Tested (except a working HTTPS URL) |
| `profiles` | Profile URLs to validate against; may change on every request | Tested |
| `txServer` | Terminology server; `null` turns it off | Tested |
| `displayWarnings` | `true` turns a wrong code display name from error into warning | Tested |
| `baseEngine` | Start from a preloaded preset engine | Tested |
| `snomedCT` | SNOMED edition (`intl`, `us`, `uk`, ...). India is not in the spec's list | Unverified |
| `locale`, `allowExampleUrls`, `noExtensibleBindingMessages`, `hintAboutNonMustSupport`, `assumeValidRestReferences`, `extensions`, `doNative`, `showTimes` | See the spec's descriptions | Unverified |

The core library marks the single `validationContext` class as deprecated in favour of separate parameter objects (Docs). It works in 1.0.86; check it again when upgrading.

### 3.3 Validate response

```json
{
  "outcomes": [
    {
      "fileInfo": { "fileName": "r.json", "fileContent": "...", "fileType": "json" },
      "issues": [
        {
          "source": "InstanceValidator", "line": 1, "col": 75,
          "location": "Patient", "message": "Unrecognized property 'foo'",
          "type": "STRUCTURE", "level": "ERROR",
          "html": "...", "slicingHint": false, "signpost": false,
          "criticalSignpost": false, "matched": false, "ignorableError": false, "count": 0
        }
      ]
    }
  ],
  "sessionId": "da0acba9-...",
  "validationTimes": {}
}
```

Mapping to our error shape:

| Ours | Old source | New source |
|---|---|---|
| `field` | `expression[]` joined | `location` (a string; can be absent, e.g. broken JSON) |
| `message` | `details.text` / `diagnostics` | `message` |
| `issue_type` | `code` (`code-invalid`) | `type` (`CODEINVALID`): needs an explicit mapping table |
| `details` | `details` CodeableConcept | **No equivalent** |
| failure | severity `error`, `fatal` | level `ERROR`, `FATAL` |

### 3.4 Error behaviour (Tested)

| Situation | New server answers |
|---|---|
| Profile URL cannot be resolved | **500, empty body** (the log says `Unable to resolve profile`) |
| Unknown `baseEngine` | 500, empty body |
| Package or version does not exist | 500, text `Unable to find package ...` |
| `igs` is an `http://` URL | 500, `Refusing to fetch from non-https URL` |
| Terminology server unreachable | 500 with the reason; **nothing is validated** |
| `txServer: "n/a"` | 500 (despite the error text suggesting `n/a`; use `null`) |
| No files | 400 |
| Broken JSON | 200 with one `FATAL` issue |
| Unknown or expired `sessionId` | 200; a new session is silently created from the request |
| No `profiles` | 200; validated against base R4 |
| Old-style request | 500 |

**Consequence:** our client treats every 5xx as "validator down" and falls back to the much weaker native check. With the new server, configuration mistakes are also 500. The client must tell them apart, for example by calling `/validator/version` after a 500: if that answers, report a configuration error and do **not** fall back.

---

## 4. Terminology: ValueSets and CodeSystems

### 4.1 What the validator needs

| Content | Where it comes from |
|---|---|
| Base R4 definitions and HL7 code lists | Packages the validator downloads on first use |
| ValueSets and CodeSystems of a published guide | Its package and dependencies (US Core pulled `us.nlm.vsac` by itself) |
| **Your own** ValueSets and CodeSystems | **You must load them** (`igs`) |
| Large external code systems (SNOMED CT, LOINC, ...) | The terminology server (`txServer`) |

A binding in a profile is only a **link** (a canonical URL). The validator needs the ValueSet behind that URL, and either the CodeSystem or a terminology server that knows it.

### 4.2 What happens when something is missing (Tested)

Custom profile with a `required` binding; the document uses a code that is **not** in the ValueSet.

| Loaded | Result |
|---|---|
| Profile + ValueSet + CodeSystem | **Rejected** (correct), with and without a terminology server |
| Profile + ValueSet, no CodeSystem | **Accepted**, warning `CodeSystem ... could not be found, so the code cannot be validated` |
| Profile only | **Accepted**, warning `ValueSet ... not found` |
| Child profile without its parent profile | Rejected: `has no snapshot` |

The old validator behaves the same way for a missing ValueSet (warning only), and our app only logs warnings. **A forgotten ValueSet silently switches a rule off, today and after the migration.**

Rule to add: when a profile is activated, check that every ValueSet and CodeSystem it binds to is available, and refuse activation if not.

### 4.3 How to add a ValueSet to a profile

1. Write the CodeSystem (only if the codes are your own).

```json
{ "resourceType": "CodeSystem", "url": "https://fhir-server.dev/fhir/CodeSystem/org-kind",
  "version": "1", "status": "active", "content": "complete",
  "concept": [ { "code": "clinic" }, { "code": "lab" } ] }
```

2. Write the ValueSet.

```json
{ "resourceType": "ValueSet", "url": "https://fhir-server.dev/fhir/ValueSet/org-kind",
  "version": "1", "status": "active",
  "compose": { "include": [ { "system": "https://fhir-server.dev/fhir/CodeSystem/org-kind" } ] } }
```

3. Bind it in the profile.

```json
{ "id": "Organization.type", "path": "Organization.type", "min": 1,
  "binding": { "strength": "required", "valueSet": "https://fhir-server.dev/fhir/ValueSet/org-kind" } }
```

4. Put all three files, and the parent profiles, where `igs` points.

| Binding strength | A code outside the set |
|---|---|
| `required` | Error (Tested) |
| `extensible`, `preferred`, `example` | Not an error by FHIR's rules (Unverified here) |

Our `fhir_profile` table holds only StructureDefinitions. ValueSets and CodeSystems need storage too, with URLs unique per organization.

### 4.4 Terminology server choices

| Choice | Behaviour | Production |
|---|---|---|
| Default public `tx.fhir.org` | Invalid SNOMED, LOINC and ICD-10 codes were rejected (Tested) | **Not suitable**, see 12.4 |
| `txServer: null` | See below | Only if you accept unchecked external codes |
| Your own or a commercial terminology server | Must be a FHIR terminology server over HTTPS | Recommended |
| This project's `/api/v1/terminology` routes | They offer `$validate-code`, `$expand`, `$lookup`, `$translate` (Code) | **Unverified** as a `txServer`; the validator also asks for server capability statements, and `http://` was refused |

With `txServer: null` on a fresh container (Tested):

| Check | Result |
|---|---|
| Your loaded ValueSets and CodeSystems | Enforced |
| Invalid SNOMED code | **Accepted, no warning at all** |
| Invalid LOINC code | **Accepted, no terminology warning** |
| Language and MIME type codes | Warning "cannot be validated" |
| HL7's own required code lists | Unverified |

Cached terminology answers can make `null` look stricter than it is on a container that has already used a server.

### 4.5 Offline behaviour (Tested)

| Situation | Result |
|---|---|
| First start with no internet | **Validation fails (500).** The image contains no packages |
| Packages cached, new engine, `txServer: null`, offline | Works (took 68 s) |
| Packages cached, new engine, default terminology server, offline | 500 |
| Engine already warm, offline, simple resource | Works |

Mount a volume at `/home/ktor/.fhir` so packages survive container replacement (1.7 GB after US Core 6.1.0, 9.0.0 and ABDM).

---

## 5. Profiles (base → country → organization)

### 5.1 Ways to load (Tested)

| `igs` entry | Works |
|---|---|
| Folder inside the container | Yes |
| `.tgz` package file inside the container | Yes |
| Individual JSON files inside the container | Yes |
| Published package, `name#version` | Yes |
| `http://` URL (file, folder or package) | **No**, HTTPS only |
| `https://` URL on our server | Unverified |
| Profile sent as an extra file in `filesToValidate` | **No** |

### 5.2 Sessions: the rule that shapes the design

| Behaviour | Status |
|---|---|
| `igs` is read **only when a session is created**; on an existing session it is ignored | Tested: an edited profile had no effect until a new session |
| `profiles` can differ on every request in the same session | Tested |
| One session holding the country profile and 8 organization profiles validates each correctly | Tested (4.4 s first, then 0.02 to 0.07 s) |
| With `baseEngine`, per-request organization `igs` did **not** load | Tested: all 8 returned 500 |
| An unknown session id creates a new session from the request | Tested |
| Memory is shared poorly between full engines (about 1 to 2.3 GiB for six) | Tested |

### 5.3 Options for organization profiles

| Option | How | Verdict |
|---|---|---|
| A. One session per organization | `igs` = country + that organization | Memory grows with organizations; only 4 sessions cached by default |
| **B. One shared engine with all profiles** | `igs` = folders holding every profile; each request names its own `profiles` URL; a change creates a new session | **Recommended** |
| C. Preset base engine | Preload everything at startup | Fast (0.1 to 0.3 s per new session) but a change needs a container restart |

Design for option B:

1. The app writes active profiles, ValueSets and CodeSystems from the database to a volume shared with the validator.
2. Every request sends the **full** `validationContext` plus the current session id, so a restarted validator recovers by itself.
3. On activation: write the files, create a new session in the background, then switch the shared session id (in Redis, so all API workers agree).
4. Set `SESSION_CACHE_DURATION=-1` so the active session does not expire, and keep a small `SESSION_CACHE_SIZE`.
5. Replace the default presets with an empty or minimal presets file.

Still to test: how long a rebuild takes with hundreds of profiles, and memory during the switch (two engines at once).

---

## 6. US Core

| Item | Value |
|---|---|
| Package | `hl7.fhir.us.core` |
| Latest published (Docs) | 9.0.0 (STU 9), R4 4.0.1, CC0 badge |
| US certification baseline (Search) | 6.1.0; newer versions are allowed through ONC's version advancement process. Confirm on ONC's site |

```json
{ "validationContext": { "sv": "4.0.1",
    "igs": ["hl7.fhir.us.core#6.1.0"],
    "profiles": ["http://hl7.org/fhir/us/core/StructureDefinition/us-core-patient"] } }
```

Tested: 6.1.0 and 9.0.0 load (74 s and 33 s the first time, then under 1 s). A minimal patient was rejected for the expected missing elements; a fuller one passed. VSAC ValueSets were downloaded as a dependency.

Pin the version. US Core is one profile **per resource type**, so each resource needs its own profile URL. US Core is for US deployments; it would be a different value of our `fhir_validation.country` setting.

---

## 7. ABDM (India, NRCeS)

| Item | Value (Docs) |
|---|---|
| Package | `ndhm.in`, latest 6.5.0, R4 |
| Guide | https://nrces.in/ndhm/fhir/r4/index.html |
| Profile URL pattern | `https://nrces.in/ndhm/fhir/r4/StructureDefinition/Patient` |
| Caution | The page shows both "active" and "Draft as of 2025-05-08", and says value set bindings and examples will come in later updates |

Tested: loads in about 15 s on a warm container. The Patient profile required `identifier`, `name.text` and the identifier type's `coding.display`.

**Our `in-organization` profile is not an ABDM profile** (its own description says so). To adopt ABDM:

1. Load `ndhm.in#6.5.0`.
2. Compare ABDM's Organization and Location profiles with ours.
3. Decide whether our India profile becomes a child (`baseDefinition` = the ABDM profile) keeping GSTIN and PAN rules, or is replaced.
4. Update request examples and test data to satisfy the stricter rules.

Deriving our own profile from an ABDM one was **not** tested. Two guides loaded in one session without error, but validating against both profiles at once was not tested.

---

## 8. Other published guides

Any published package works the same way (`name#version`). `GET /ig` lists them and `GET /igVersions/{name}` lists versions. Each added guide costs memory and first-load time.

---

## 9. Performance and resources (Tested)

| Measurement | Old | New |
|---|---|---|
| All 104 request examples | 231 s | 112 s (includes engine load; old time includes failing terminology calls) |
| 100 warm validations, one at a time | 4.8 s | 6.3 s |
| 100 warm validations, 10 at a time | 0.5 s | 0.7 s |
| First request on a cold engine | - | 12 to 28 s |
| Preset engine ready after start | - | about 20 s |

| New container memory | Value |
|---|---|
| Idle, presets disabled | 150 MiB |
| One base R4 engine | 1.05 GiB |
| Preloaded India engine | 1.15 to 1.3 GiB |
| Six engines | 2.3 GiB |
| US Core 6.1.0, 9.0.0 and ABDM | 2.4 to 2.7 GiB |
| **Default image settings** (several presets preload) | **2.7 to 2.9 GiB of 3** |

Plan for a **3 to 4 GiB** limit. The JVM is started with 79% of the container's memory, so always set a limit.

| Environment variable (Docs) | Default | Effect |
|---|---|---|
| `VALIDATION_SERVICE_PRESETS_FILE_PATH` | built-in list | Your file **replaces** the preset list (`[]` disables preloading) |
| `SESSION_CACHE_SIZE` | 4 | Sessions kept |
| `SESSION_CACHE_DURATION` | 60 minutes | Negative: never expire |
| `VALIDATION_SERVICE_ENGINE_RELOAD_THRESHOLD` | 250000000 bytes free | Below it, the validation service is rebuilt and sessions are lost |
| `PRELOAD_CACHE` | false | Pre-download packages |
| `TERMINOLOGY_CLIENT_USE_CACHE_ID` | TRUE | Relates to the terminology cache id |

These were read from the `master` branch, not the 1.0.86 tag. The first one was confirmed by testing.

---

## 10. Our request examples on both validators

104 documents (create and patched example for 52 resources), India profiles where we have them.

| Result | Documents |
|---|---|
| Pass on both | 42 |
| Fail on old only | 39 |
| Fail on new only | 0 |
| Fail on both | 23 |

All 62 old failures included the terminology cache error. With that gone, the new validator exposes **real problems in our examples**, in DocumentReference, FamilyMemberHistory, Goal, Group, Immunization, ImmunizationEvaluation, ImmunizationRecommendation, Measure, MedicationDispense, MedicationStatement, Observation and RiskAssessment:

| New error | Count of messages | Fix |
|---|---|---|
| Wrong display name for a code | 20 | Correct the display, or set `displayWarnings: true` |
| Unknown code `outsidesched` | 2 | Use a real code |
| Measure without a CQL library | 2 | Correct the example |
| `medicationdispense-category` code system URL not found | 2 | Correct the system URL |
| MedicationStatement patched document | 2 | Probably an artifact of how the trial merged the patch; recheck |

Decide the display-name policy before migrating: strict mode rejects client requests that carry a wrong display.

---

## 11. Problems in the current integration

Found while comparing. They exist today and the migration should fix them.

| # | Problem | Evidence |
|---|---|---|
| 1 | A newly activated profile version can fail to reach the sidecar until the app restarts, because `_registered` remembers only `resource_type:layer`. It happens when this process sent the old version after the draft was saved (for example after an app restart); otherwise problem 2 hides it, as the sidecar already holds the draft | Code: `app/fhir/validation/java_validator.py:54` |
| 2 | Creating or editing a **draft** profile posts it to the sidecar, replacing the **active** one with the same URL | Tested that a repost replaces; Code: `app/services/fhir_profile/core.py:262` |
| 3 | If the sidecar restarts while the app runs, the app does not re-register; the sidecar answers 500 and the app silently falls back to the native check | Tested that an unknown profile is 500; Code: `java_validator.py:223` |
| 4 | A missing ValueSet only produces a warning, which is logged and ignored | Tested; Code: `java_validator.py:123` |
| 5 | The old container can fail to start when `tx.fhir.org` is slow | Tested once (exit code 1) |

---

## 12. Licence and production use

This is a reading of published terms, **not legal advice**. Have a lawyer confirm before selling the product.

### 12.1 The software

| Question | Answer |
|---|---|
| Licence of the wrapper and the core validator (Docs) | Apache License 2.0 |
| Commercial use in a revenue-earning product | **Allowed**: royalty-free copyright and patent grant |
| Must we publish our source code? | No; Apache 2.0 has no such condition |
| If we **distribute** copies (on-premise installs, shipping the image to customers) | Include the licence, keep notices, mark modified files. No `NOTICE` file was found on `master` |
| Warranty and liability | None given ("as is") |
| Trademarks | The licence grants no right to the project's names or logos |
| Patent grant | Ends if you start patent litigation over the software |

Not checked: licences of the Java runtime, base image and bundled libraries. Run a licence scan on the image before shipping it to customers.

The image is published under a personal Docker Hub namespace (`markiantorno`). Confirm it is the project's official one, pin the digest, or build from source:

```
markiantorno/validator-wrapper@sha256:1d675602579cf2b0224cc17cfc2714b90d3bf27087c141abba198ef814eabc62
```

### 12.2 The "FHIR" name (Docs: https://hl7.org/fhir/R4/license.html)

The specification is CC0. HL7 protects the **trademark**: using HL7 marks "in URL domains or to brand your product or service" without written consent "is strictly prohibited". Saying your product supports FHIR is described as permitted.

**Check this:** the configured canonical URL is `https://fhir-server.dev`. Ask for advice before using "FHIR" in a product name or domain, and make sure you own any domain used in canonical URLs.

### 12.3 Content licences (separate from the software)

| Content | Position |
|---|---|
| SNOMED CT (Docs) | India and the US are SNOMED International members: no SNOMED International charge there; register with the national release centre. Non-member countries need a licence and fees. The licensing page also says web applications may need "special permission and fees"; **ask your national release centre whether this applies** |
| LOINC (Search; the licence page refused access) | Free, including commercial use, with a copyright notice and use restrictions |
| CPT (general knowledge, Unverified) | Paid licence from the AMA if you use CPT codes |
| UMLS / VSAC (Docs) | UMLS licences are free but issued to individuals; VSAC terms were not read |
| US Core (Docs) | CC0 badge on the guide |
| ABDM guide | **No licence found** on the pages read; ask NRCeS. Taking part in ABDM has its own onboarding rules (Unverified) |

### 12.4 The public terminology server (Search)

HL7's pages, as summarised by search, say `tx.fhir.org` is **not for production**: no availability guarantee, it can be taken down for maintenance, and it **logs submitted concepts and IP addresses** for a few hours. Sources: [tx.fhir.org documentation](https://confluence.hl7.org/pages/viewpage.action?pageId=79503512), [Using the FHIR Validator](https://confluence.hl7.org/display/FHIR/Using+the+FHIR+Validator). These pages could not be opened directly; read them yourself.

We use it **today**. For production, run your own terminology server (see [Running your own copy](https://confluence.hl7.org/spaces/FHIR/pages/79503408/Running+your+own+copy+of+tx.fhir.org)) or buy a hosted one. Content licences remain your responsibility.

---

## 13. Migration plan

| Phase | Work | Files |
|---|---|---|
| 0. Decisions | Terminology server; profile design (section 5.3); display-name policy; ABDM yes or no | - |
| 1. Client | New envelope, session id handling, issue mapping, 500 handling, all endpoints | `app/fhir/validation/java_validator.py`, `app/core/config.py`, `configs/config.yaml` |
| 2. Profiles | Export from the database to a shared volume; session rebuild on activation; ValueSet and CodeSystem storage; activation check | `app/fhir/validation/dispatch.py`, `app/services/fhir_profile/core.py`, model and migration |
| 3. Docker | Pinned image, port 3500, empty presets, cache volume, memory limit, health check on `/validator/version` | `docker/fhir-validator/`, three compose files, `justfile` |
| 4. Examples and tests | Fix the examples in section 10; update tests; run affected tests | `scripts/generate_fhir_resources.py` sources, `tests/unit/test_validator_fallback.py`, `tests/conftest.py` if it needs profile files |
| 5. Guides | US Core and/or ABDM, one at a time, with their own examples | config and profile data |
| 6. Production | Own terminology server, licence registrations, load test, monitoring on `/txStatus` and `/packStatus` | - |

Keep `validate_via_java()`'s return shape (`field`, `message`, `issue_type`) so no resource service changes. Keep the old container configuration until phase 4 passes, so you can switch back.

Replacing `check_profile_registers()`: build a throwaway session with the candidate files and validate a minimal resource. How well this catches broken profiles is **Unverified** (the current check is already best effort).

---

## 14. Not yet verified

- `igs` over HTTPS.
- A self-hosted or commercial terminology server, including our own routes.
- Authentication to a protected terminology server.
- HL7 required code lists with `txServer: null`.
- `extensible` binding behaviour.
- Organization profiles derived from ABDM or US Core profiles.
- Rebuild time and memory with many organizations.
- Long-running stability and session loss under memory pressure.
- SNOMED edition selection for India.
- Docker image dependency licences.

---

## 15. Sources

- [HL7 validator wrapper](https://github.com/hapifhir/org.hl7.fhir.validator-wrapper) and its [LICENSE](https://raw.githubusercontent.com/hapifhir/org.hl7.fhir.validator-wrapper/master/LICENSE)
- [HL7 core validator LICENSE](https://raw.githubusercontent.com/hapifhir/org.hl7.fhir.core/master/LICENSE.txt)
- [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0)
- [Inferno wrapper](https://github.com/inferno-framework/fhir-validator-wrapper)
- [FHIR R4 licence](https://hl7.org/fhir/R4/license.html)
- [US Core](https://hl7.org/fhir/us/core/), [ONC HTI-1](https://healthit.gov/regulations/hti-rules/hti-1-final-rule/)
- [ABDM implementation guide](https://nrces.in/ndhm/fhir/r4/index.html), [package versions](https://packages.fhir.org/ndhm.in)
- [SNOMED licensing](https://www.snomed.org/licensing), [SNOMED members](https://www.snomed.org/members)
- [LOINC licence](https://loinc.org/license)
- [UMLS](https://www.nlm.nih.gov/research/umls/index.html)
