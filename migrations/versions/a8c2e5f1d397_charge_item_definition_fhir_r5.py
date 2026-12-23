"""charge_item_definition: serve the resource in FHIR R5 - convert the stored documents

Revision ID: a8c2e5f1d397
Revises: f4e7b1d9c362
Create Date: 2026-12-23 00:00:00.000000

ChargeItemDefinition is the one resource this server serves in FHIR R5 (app/fhir/versions.py).
R5 changes the resource, so this migration

* **converts every stored `content` from R4 to R5** (the conversion below is a frozen copy: it
  never imports application code):
    - `applicability[]` (`description`, `language`, `expression`) -> `applicability[].condition`
      (an `Expression` holding the same three values), and the same inside
      `propertyGroup[].applicability[]`;
    - the R4 top-level `effectivePeriod` (R5 has none; it is `applicability.effectivePeriod`) is
      copied into every `applicability` entry that has none, or becomes an entry of its own when
      there are none. Both readings of "several entries" (alternatives or all required) give the
      same meaning, so no document changes meaning;
    - `propertyGroup[].priceComponent[]` is unchanged (R4's component is R5's `MonetaryComponent`),
      and so is `instance` (R5 only allows more target types);
* **rebuilds the search index**: `effective` now reads `applicability.effectivePeriod`, so the
  `effective_start/_end` columns (and their index) are dropped from `charge_item_definition` and
  `charge_item_definition_applicability` is filled instead; `charge_item_definition_instance`
  (a server-defined `instance` search parameter, R5 has none) is created and filled.

Nothing else in the index moves: `status` is the same publication-status list, and `url`,
`version`, `title`, `description`, `publisher`, `date`, `identifier`, `jurisdiction` and
`useContext` read the same elements in R5.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading (the conversion is not reversible: R5 content is richer than R4's).
"""

import json
import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta, timezone

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a8c2e5f1d397"
down_revision: str | None = "f4e7b1d9c362"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "charge_item_definition"
_APPLICABILITY = f"{_TABLE}_applicability"
_INSTANCE = f"{_TABLE}_instance"
_INSTANCE_TYPES = (
    "Medication",
    "Substance",
    "Device",
    "DeviceDefinition",
    "ActivityDefinition",
    "PlanDefinition",
    "HealthcareService",
)

# ── frozen conversion R4 -> R5 ──────────────────────────────────────────────


def _condition(entry: dict) -> dict:
    """An R4 applicability / R5 applicability: description, language, expression -> condition."""
    out = {
        k: v
        for k, v in entry.items()
        if k not in ("description", "language", "expression")
    }
    condition = {
        key: entry[key]
        for key in ("description", "language", "expression")
        if entry.get(key)
    }
    if condition:
        out["condition"] = condition
    return out


def convert(document: dict) -> dict:
    """The stored R4 ChargeItemDefinition as an R5 one. Idempotent: an R5 document (an
    applicability that already has `condition`, no top-level `effectivePeriod`) is unchanged."""
    out = dict(document)
    applicability = [
        _condition(entry) if isinstance(entry, dict) else entry
        for entry in out.get("applicability") or []
    ]
    period = out.pop("effectivePeriod", None)
    if period:
        if applicability:
            for entry in applicability:
                if isinstance(entry, dict) and "effectivePeriod" not in entry:
                    entry["effectivePeriod"] = period
        else:
            applicability = [{"effectivePeriod": period}]
    if applicability:
        out["applicability"] = applicability
    else:
        out.pop("applicability", None)
    groups = []
    for group in out.get("propertyGroup") or []:
        group = dict(group)
        if group.get("applicability"):
            group["applicability"] = [
                _condition(entry) if isinstance(entry, dict) else entry
                for entry in group["applicability"]
            ]
        groups.append(group)
    if groups:
        out["propertyGroup"] = groups
    return out


# ── frozen index helpers ────────────────────────────────────────────────────

_DATE_RE = re.compile(
    r"^(?P<y>\d{4})(?:-(?P<m>\d{2})(?:-(?P<d>\d{2})"
    r"(?:T(?P<H>\d{2}):(?P<M>\d{2})(?::(?P<S>\d{2})(?P<f>\.\d+)?)?"
    r"(?P<tz>Z|[+-]\d{2}:\d{2})?)?)?)?$"
)
_REF = re.compile(
    r"^(?P<type>[A-Za-z]+)/(?P<id>\d+)(?:/_history/[A-Za-z0-9\-.]{1,64})?$"
)


def _range(value: str) -> tuple[datetime, datetime] | None:
    """The half-open [low, high) range a (possibly partial) dateTime covers, in UTC."""
    match = _DATE_RE.match(value or "")
    if not match:
        return None
    g = match.groupdict()
    tz = UTC
    if g["tz"] and g["tz"] != "Z":
        sign = 1 if g["tz"][0] == "+" else -1
        tz = timezone(
            sign * timedelta(hours=int(g["tz"][1:3]), minutes=int(g["tz"][4:6]))
        )
    try:
        low = datetime(
            int(g["y"]),
            int(g["m"] or 1),
            int(g["d"] or 1),
            int(g["H"] or 0),
            int(g["M"] or 0),
            int(g["S"] or 0),
            int(((g["f"] or ".0")[1:] + "000000")[:6]),
            tzinfo=tz,
        )
    except ValueError:
        return None
    if g["f"]:
        high = low + timedelta(microseconds=1)
    elif g["S"]:
        high = low + timedelta(seconds=1)
    elif g["M"]:
        high = low + timedelta(minutes=1)
    elif g["d"]:
        high = low + timedelta(days=1)
    elif g["m"]:
        month = low.month - 1 + 1
        high = low.replace(year=low.year + month // 12, month=month % 12 + 1)
    else:
        high = low.replace(year=low.year + 1)
    return low.astimezone(UTC), high.astimezone(UTC)


def _period_bounds(period: dict) -> tuple[datetime | None, datetime | None]:
    start = _range(str(period["start"])) if period.get("start") else None
    end = _range(str(period["end"])) if period.get("end") else None
    return (start[0] if start else None, end[1] if end else None)


def _child_table(name: str, *columns: sa.Column) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "definition_pk",
            sa.BigInteger(),
            sa.ForeignKey(f"{_TABLE}.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_definition_pk", name, ["definition_pk"])


def upgrade() -> None:
    bind = op.get_bind()

    _child_table(
        _APPLICABILITY,
        sa.Column("effective_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("effective_end", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        f"ix_{_APPLICABILITY}_effective",
        _APPLICABILITY,
        ["effective_start", "effective_end"],
    )
    _child_table(
        _INSTANCE,
        sa.Column("reference_reference", sa.String(), nullable=True),
        sa.Column("reference_type", sa.String(), nullable=True),
        sa.Column("reference_id", sa.BigInteger(), nullable=True),
        sa.Column("reference_identifier_system", sa.String(), nullable=True),
        sa.Column("reference_identifier_value", sa.String(), nullable=True),
    )
    op.create_index(
        f"ix_{_INSTANCE}_type_id", _INSTANCE, ["reference_type", "reference_id"]
    )

    definition = sa.table(
        _TABLE,
        sa.column("id", sa.BigInteger),
        sa.column("content", postgresql.JSONB),
    )
    applicability = sa.table(
        _APPLICABILITY,
        sa.column("definition_pk", sa.BigInteger),
        sa.column("effective_start", sa.DateTime(timezone=True)),
        sa.column("effective_end", sa.DateTime(timezone=True)),
    )
    instance = sa.table(
        _INSTANCE,
        sa.column("definition_pk", sa.BigInteger),
        sa.column("reference_reference", sa.String),
        sa.column("reference_type", sa.String),
        sa.column("reference_id", sa.BigInteger),
        sa.column("reference_identifier_system", sa.String),
        sa.column("reference_identifier_value", sa.String),
    )

    rows = bind.execute(sa.select(definition.c.id, definition.c.content)).all()
    applicability_rows: list[dict] = []
    instance_rows: list[dict] = []
    for pk, content in rows:
        document = content if isinstance(content, dict) else json.loads(content)
        converted = convert(document)
        if converted != document:
            bind.execute(
                sa.update(definition)
                .where(definition.c.id == pk)
                .values(content=converted)
            )
        for entry in converted.get("applicability") or []:
            period = entry.get("effectivePeriod") if isinstance(entry, dict) else None
            if not period:
                continue
            start, end = _period_bounds(period)
            if start is None and end is None:
                continue
            applicability_rows.append(
                {"definition_pk": pk, "effective_start": start, "effective_end": end}
            )
        for ref in converted.get("instance") or []:
            reference = ref.get("reference")
            identifier = ref.get("identifier") or {}
            if not (reference or identifier.get("value")):
                continue
            match = _REF.match(reference or "")
            parsed = match if match and match["type"] in _INSTANCE_TYPES else None
            instance_rows.append(
                {
                    "definition_pk": pk,
                    "reference_reference": reference,
                    "reference_type": parsed["type"] if parsed else None,
                    "reference_id": int(parsed["id"]) if parsed else None,
                    "reference_identifier_system": identifier.get("system"),
                    "reference_identifier_value": identifier.get("value"),
                }
            )
    if applicability_rows:
        bind.execute(sa.insert(applicability), applicability_rows)
    if instance_rows:
        bind.execute(sa.insert(instance), instance_rows)

    # R5 reads `effective` from `applicability.effectivePeriod` (now a child table).
    op.drop_index(f"ix_{_TABLE}_effective", table_name=_TABLE)
    op.drop_column(_TABLE, "effective_start")
    op.drop_column(_TABLE, "effective_end")


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
