# Agent guide

**The guide for this repository is [`CLAUDE.md`](CLAUDE.md). Read it before changing anything.** It is the single source for the architecture and the rules, so that there is only one document to keep current.

Task checklists (plain Markdown, usable by any agent):

| Task | File |
|---|---|
| Add a new FHIR resource | [`.claude/commands/new-fhir-resource.md`](.claude/commands/new-fhir-resource.md) |
| Change an existing resource | [`.claude/commands/edit-fhir-resource.md`](.claude/commands/edit-fhir-resource.md) |
| Decide how a resource is stored and indexed | [`.claude/commands/fhir-db-model.md`](.claude/commands/fhir-db-model.md) |
| Write a resource's tests | [`.claude/commands/add-resource-tests.md`](.claude/commands/add-resource-tests.md) |

What is built, resource by resource, and the open gaps: [`docs/resource-status.md`](docs/resource-status.md).

Files under `docs/legacy/` describe an earlier design. Do not follow them.
