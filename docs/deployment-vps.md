# Deploying on a VPS (docker-compose.prod.yml)

One compose file runs the whole stack. Only the GraphQL gateway is reachable from outside; everything else lives on
the internal Docker network `fhir-net`.

```
internet ──► fhir-gql :8085 ──► fhir-server (api:8000) ──► postgres (db:5432)
                  │                      │
                  └──► redis (db 1)      ├──► redis (db 0)
                                         └──► fhir-validator :3500 (+ shared /profiles volume)
```

| Service | Image | Published? |
|---|---|---|
| `fhir-gql` | `ghcr.io/naveenraj-g/hms-gql` | **yes**, host port `GQL_PORT` (default 8085; 8080 is taken) |
| `api` (fhir-server) | `ghcr.io/naveenraj-g/hms-server` | no |
| `db`, `redis` | postgres 15, redis 7 | no |
| `fhir-validator` | `markiantorno/validator-wrapper` (pinned) | no, 2 GB limit |

## 1. Build and push the two images

```
cd fhir-server && just vps-login && just vps-release      # hms-server
cd fhir-gql    && just docker-push                         # fhir-gql (builds first)
```

(`vps-login` needs `GITHUB_TOKEN` set; the same login works for both images.) The fhir-server image now includes `configs/`; before, a container started with no
resource routes enabled and the native validator.

## 2. `.env` on the VPS (next to the compose file)

```
POSTGRES_USER=...            POSTGRES_PASSWORD=...        POSTGRES_DB=fhir-server
FHIR_DATABASE_URL=postgresql+asyncpg://<user>:<password>@db:5432/<db>     # host is the service name "db"
REDIS_URL=redis://redis:6379/0                                           # host is "redis", not localhost
IAM_JWKS_URL=https://<your iam>/api/auth/jwks        # must be reachable from the containers
IAM_ISSUER=https://<your iam>
GQL_PORT=8085
GQL_CORS_ORIGINS=["https://app.example.com"]         # JSON list, required
# optional: GQL_DOCS_ENABLED=false (default)
```

`localhost` in any of these means "inside that container", which is never what you want here.

## 3. Start

```
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d
docker compose -f docker-compose.prod.yml run --rm fhir-seeder   # first deploy only: terminology data
```

Check: `curl http://localhost:8085/health` on the VPS. Put your reverse proxy (HTTPS) in front of port 8085.

## Things to decide or watch

- **Terminology server for the validator.** `fhir_validation.java_validator.tx_server` is `http://tx.fhir.org/r4`: not
  for production (no availability guarantee; it logs submitted codes). Set
  `FHIR_VALIDATION__JAVA_VALIDATOR__TX_SERVER` to your own, or to `null` to stop checking codes (structure and profiles
  are still validated).
- **Validator RAM.** About 115 MB idle, about 1 GB per active engine; limited to 2 GB with two cached sessions. On a
  VPS under about 4 GB total, use `FHIR_VALIDATION__BACKEND=native` and remove the `fhir-validator` service.
- **Reaching fhir-server directly** (a one-off check): `docker compose exec api ...`, or temporarily publish
  `127.0.0.1:8000:8000` (loopback only). Do not publish it on a public interface.
- **Docs UIs** are off on the gateway by default; fhir-server's own `/docs` is reachable only from inside the network.
