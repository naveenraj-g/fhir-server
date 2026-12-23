"""Build app/fhir/spec/r5/ - the FHIR R5 definitions of the resources served in R5.

    uv run python scripts/build_r5_spec.py            # use the cached downloads
    uv run python scripts/build_r5_spec.py --refresh  # download again from hl7.org

The server is FHIR R4 everywhere except the resources in app/fhir/versions.py. For those, the
native validator, the schema generator and the HL7 alignment tests need R5's own definitions, but
the full R5 package is far too big to commit. This script downloads it (cached in .cache/hl7-r5/,
git-ignored) and writes the part those resources need:

  app/fhir/spec/r5/fhir.schema.json          HL7's R5 JSON schema, cut down to the definitions the
                                             R5 resources reach, with two corrections (below)
  app/fhir/spec/r5/structure-definitions.json  the resources' StructureDefinitions plus every R5
                                             datatype that differs from (or is missing in) R4
  app/fhir/spec/r5/search-parameters.json    the SearchParameters whose base is an R5 resource
  app/fhir/spec/r5/codes.json                the codes of every required-binding value set the
                                             resources and those datatypes use

Corrections to HL7's published schema (it is stale for some R5 resources: ChargeItemDefinition still
lists R4-era elements such as `effectivePeriod`, `topic` and `author`, which the R5 StructureDefinition
and the HL7 validator reject):
  * a resource's properties are cut to the elements its R5 StructureDefinition has;
  * every element with minimum cardinality 1 is `required`, and every `code` with a required binding
    is an `enum` (the published schema lists neither for primitives), so the native validator
    catches what only the HL7 validator would otherwise;
  * `ResourceList` (what `contained` may hold, every resource) is cut to "an object with a
    resourceType", so the file does not carry the whole of R5.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.fhir.versions import R5, resources_in

CACHE = ROOT / ".cache" / "hl7-r5"
OUT = ROOT / "app" / "fhir" / "spec" / "r5"
BASE = "https://hl7.org/fhir/R5/"

# R5 datatypes that differ from R4's (or do not exist there): the generator writes models for
# them next to the resource, and the alignment tests read their definitions.
R5_DATATYPES = ("MonetaryComponent", "RelatedArtifact")

# value set (url without version) -> the code system whose concepts it lists
VALUE_SET_SYSTEMS = {
    "http://hl7.org/fhir/ValueSet/publication-status": "publication-status",
    "http://hl7.org/fhir/ValueSet/price-component-type": "price-component-type",
    "http://hl7.org/fhir/ValueSet/related-artifact-type": "related-artifact-type",
}

DOMAIN_RESOURCE = {
    "resourceType",
    "id",
    "meta",
    "implicitRules",
    "language",
    "text",
    "contained",
    "extension",
    "modifierExtension",
}


def download(name: str, refresh: bool) -> bytes:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / name
    if refresh or not path.exists():
        print(f"downloading {BASE}{name} ...", flush=True)
        with urllib.request.urlopen(BASE + name, timeout=300) as response:
            path.write_bytes(response.read())
    return path.read_bytes()


def load(name: str, refresh: bool) -> dict:
    return json.loads(download(name, refresh))


def cap(name: str) -> str:
    return name[0].upper() + name[1:]


def element_names(snapshot: list[dict], prefix: str) -> dict[str, dict]:
    """name -> element, for the elements directly under `prefix` (a path such as
    `ChargeItemDefinition` or `ChargeItemDefinition.applicability`)."""
    depth = prefix.count(".") + 1
    out = {}
    for el in snapshot:
        path = el["path"]
        if path.startswith(prefix + ".") and path.count(".") == depth:
            out[path.rsplit(".", 1)[1]] = el
    return out


def property_names(name: str, element: dict) -> list[str]:
    """The JSON property names an SD element becomes (`value[x]` -> valueString, ...)."""
    if not name.endswith("[x]"):
        return [name]
    stem = name[:-3]
    return [stem + cap(t["code"]) for t in element.get("type", [])]


def backbone_def(root: str, path: str) -> str:
    """HL7 names a backbone type after the root and the path's last segment:
    ChargeItemDefinition.propertyGroup -> ChargeItemDefinition_PropertyGroup."""
    return root + "_" + cap(path.rsplit(".", 1)[1])


def prune(schema_defs: dict, sd: dict) -> None:
    """Cut a resource's definition (and its backbone definitions) to the SD's elements, make
    min-1 elements required and required-binding codes enums."""
    root = sd["type"]
    snapshot = sd["snapshot"]["element"]

    def visit(path: str, def_name: str, top: bool) -> None:
        definition = schema_defs[def_name]
        props = definition["properties"]
        elements = element_names(snapshot, path)
        allowed: set[str] = (
            set(DOMAIN_RESOURCE) if top else {"id", "extension", "modifierExtension"}
        )
        required: list[str] = ["resourceType"] if top else []
        for name, element in elements.items():
            if name in ("id", "extension", "modifierExtension") or (
                top and name in DOMAIN_RESOURCE
            ):
                continue
            names = property_names(name, element)
            allowed.update(names)
            if element.get("min", 0) >= 1 and not name.endswith("[x]"):
                required.append(name)
            for prop_name in names:
                prop = props.get(prop_name)
                if prop is None:
                    continue
                binding = element.get("binding") or {}
                value_set = (binding.get("valueSet") or "").split("|")[0]
                if (
                    binding.get("strength") == "required"
                    and [t["code"] for t in element.get("type", [])] == ["code"]
                    and value_set in VALUE_SET_SYSTEMS
                ):
                    prop["enum"] = codes_of(VALUE_SET_SYSTEMS[value_set])
                    prop.pop("$ref", None)
                    prop["type"] = "string"
                # a backbone element: recurse into its own definition
                child = f"{path}.{name}"
                if element.get("type") and element["type"][0]["code"] in (
                    "BackboneElement",
                ):
                    target = prop.get("items", prop).get("$ref", "").rsplit("/", 1)[-1]
                    if target in schema_defs:
                        visit(child, target, False)
        for prop_name in list(props):
            base = prop_name.removeprefix("_")
            if base not in allowed:
                del props[prop_name]
        if required:
            definition["required"] = sorted(set(required))

    visit(root, root, True)


_CODES: dict[str, list[str]] = {}


def codes_of(system_name: str) -> list[str]:
    return _CODES[system_name]


def closure(defs: dict, roots: list[str]) -> dict:
    seen: dict[str, dict] = {}
    todo = list(roots)
    while todo:
        name = todo.pop()
        if name in seen or name not in defs:
            continue
        seen[name] = defs[name]
        todo.extend(
            re.findall(r'"#/definitions/([A-Za-z0-9_]+)"', json.dumps(defs[name]))
        )
    return seen


def main() -> None:
    refresh = "--refresh" in sys.argv
    resources = resources_in(R5)
    schema = load("fhir.schema.json", refresh)
    types = load("profiles-types.json", refresh)
    parameters = load("search-parameters.json", refresh)

    for code_system in sorted(set(VALUE_SET_SYSTEMS.values())):
        document = load(f"codesystem-{code_system}.json", refresh)
        _CODES[code_system] = [c["code"] for c in document["concept"]]

    defs = schema["definitions"]
    # the full R5 `ResourceList` names every resource; `contained` only needs "a resource"
    defs["ResourceList"] = {
        "type": "object",
        "description": "A contained resource (any FHIR resource; its content is not checked here).",
        "properties": {"resourceType": {"type": "string"}},
        "required": ["resourceType"],
    }

    structure_definitions: list[dict] = []
    for resource in resources:
        sd = load(f"{resource.lower()}.profile.json", refresh)
        structure_definitions.append(sd)
        prune(defs, sd)

    type_sds = {
        e["resource"]["id"]: e["resource"]
        for e in types["entry"]
        if e["resource"]["resourceType"] == "StructureDefinition"
    }
    for name in R5_DATATYPES:
        structure_definitions.append(type_sds[name])
        # a datatype: required elements and required-binding codes, same as a resource
        element_defs = defs[name]["properties"]
        required = []
        for el in type_sds[name]["snapshot"]["element"]:
            path = el["path"]
            if path.count(".") != 1:
                continue
            field = path.rsplit(".", 1)[1]
            if el.get("min", 0) >= 1 and field in element_defs:
                required.append(field)
            binding = el.get("binding") or {}
            value_set = (binding.get("valueSet") or "").split("|")[0]
            if (
                binding.get("strength") == "required"
                and value_set in VALUE_SET_SYSTEMS
                and field in element_defs
            ):
                element_defs[field].pop("$ref", None)
                element_defs[field]["type"] = "string"
                element_defs[field]["enum"] = codes_of(VALUE_SET_SYSTEMS[value_set])
        if required:
            defs[name]["required"] = sorted(required)

    kept = closure(defs, resources)
    OUT.mkdir(parents=True, exist_ok=True)
    document = {
        "$schema": schema["$schema"],
        "id": schema["id"] + "#subset",
        "oneOf": [{"$ref": f"#/definitions/{r}"} for r in resources],
        "definitions": dict(sorted(kept.items())),
    }
    (OUT / "fhir.schema.json").write_text(
        json.dumps(document, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    (OUT / "structure-definitions.json").write_text(
        json.dumps(
            {
                "resourceType": "Bundle",
                "type": "collection",
                "entry": [{"resource": s} for s in structure_definitions],
            },
            indent=1,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    wanted = [
        e
        for e in parameters["entry"]
        if set(e["resource"].get("base", [])) & set(resources)
    ]
    (OUT / "search-parameters.json").write_text(
        json.dumps(
            {"resourceType": "Bundle", "type": "collection", "entry": wanted}, indent=1
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (OUT / "codes.json").write_text(
        json.dumps(_CODES, indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    size = sum(f.stat().st_size for f in OUT.glob("*.json"))
    print(
        f"wrote {OUT} ({len(kept)} schema definitions, {len(structure_definitions)} "
        f"StructureDefinitions, {len(wanted)} search parameters, {size // 1024} KiB)"
    )


if __name__ == "__main__":
    main()
