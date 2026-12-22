"""Validate design artifacts only. Does not start HTTP or access a database."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from decimal import Decimal

from jsonschema import Draft202012Validator, FormatChecker
from openapi_spec_validator import validate_spec
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

ROOT = Path(__file__).resolve().parents[2]
SPEC_FILE = ROOT / "docs/openapi.json"
SPEC_URI = "https://qingjuan.invalid/design/openapi.json"


def main():
    spec = json.loads(SPEC_FILE.read_text())
    validate_spec(spec)
    operations = []
    for path, methods in spec["paths"].items():
        for method, operation in methods.items():
            operations.append((operation["operationId"], path, method, operation))
            parameters = []
            for item in operation.get("parameters", []):
                parameters.append(resolve(spec, item))
            actual = {p["name"] for p in parameters if p["in"] == "path" and p.get("required")}
            assert set(re.findall(r"\{([^}]+)\}", path)) == actual, operation["operationId"]
            assert len({(p["name"], p["in"]) for p in parameters}) == len(parameters), operation["operationId"]
            for code in operation.get("x-error-codes", []):
                status = str(spec["x-error-catalog"][code]["httpStatus"])
                assert status in operation["responses"], (operation["operationId"], code, status)
            if method in {"post", "put", "patch", "delete"}:
                assert any(p["name"] == "X-CSRF-Token" for p in parameters), operation["operationId"]
                assert any(p["name"] == "Origin" for p in parameters), operation["operationId"]
            if "requestBody" in operation:
                body = operation["requestBody"]
                assert body.get("required") is True, operation["operationId"]
                assert body["content"], operation["operationId"]
    assert sorted(code for code, *_ in operations) == [f"A{n:02}" for n in range(1, 89)]
    assert [item["operationId"] for item in spec["x-reserved-endpoints"]] == ["R02", "R03", "R04", "R05"]
    inventory = (ROOT / "docs/api-contract.md").read_text()
    expected = set(re.findall(r"^\| (A\d\d) \| (GET|POST|PUT|PATCH|DELETE) \| `([^`]+)`", inventory, re.M))
    assert expected == {(code, method.upper(), path) for code, path, method, _ in operations}
    assert sum(code.startswith("A") for code, *_ in operations) == 88
    archived = {code for code, _, _, operation in operations if operation.get("x-runtime-status") == "archived"}
    assert archived == {f"A{n}" for n in range(62, 67)}
    for code, _, _, operation in operations:
        if code in archived:
            assert operation.get("deprecated") is True
            assert not any(status.startswith("2") for status in operation["responses"])
            assert "RECOGNITION_ARCHIVED" in operation["x-error-codes"]
    assert spec["x-runtime-inventory"]["available"] == len(operations) - len(archived) == 83

    # V3 is the only format for new imports. The old endpoint can only return a V1 receipt.
    v3 = json.loads((ROOT / "docs/question-import-v3.schema.json").read_text())
    Draft202012Validator.check_schema(v3)
    schemas = spec["components"]["schemas"]
    assert "QuestionImportPackage" not in schemas
    assert schemas["QuestionMatchingImportPackage"]["properties"]["version"]["const"] == 3
    legacy = spec["paths"]["/teacher/questions/import"]["post"]
    assert {code for code in legacy["responses"] if code.startswith("2")} == {"200"}
    assert schemas["QuestionImportResult"]["properties"]["replayed"]["const"] is True
    for kind in ["Single", "Multiple", "Judge", "Blank", "Essay"]:
        matching = schemas["Matching" + kind + "QuestionWriteContent"]
        assert "knowledgePointIds" not in matching["properties"]
        assert matching["additionalProperties"] is False
    # JSON decimal values are validated as decimal values, not binary floats.
    decimal_spec = json.loads(SPEC_FILE.read_text(), parse_float=Decimal)
    resource = Resource.from_contents(decimal_spec, default_specification=DRAFT202012)
    registry = Registry().with_resource(SPEC_URI, resource)
    cases = json.loads((ROOT / "docs/api-examples.json").read_text(), parse_float=Decimal)
    successes = 0
    for case in cases:
        validator = Draft202012Validator(
            {"$ref": SPEC_URI + "#/components/schemas/" + case["schema"]},
            registry=registry,
            format_checker=FormatChecker(),
        )
        errors = list(validator.iter_errors(case["value"]))
        valid = not errors
        if valid != case["valid"]:
            detail = errors[0].message if errors else "unexpected acceptance"
            raise AssertionError(case["name"] + ": " + detail)
        successes += 1

    schemas = spec["components"]["schemas"]
    forbidden = {"referenceAnswer", "rubric", "knowledgeTags", "knowledgeGroups", "knowledgePointIds", "gradingDraft", "passwordHash", "gradedBy", "gradedAt", "gradingSource"}
    for name in ["StudentQuestion", "StudentAnswerView", "StudentReceipt", "StudentTaskSubmitted"]:
        assert not forbidden.intersection(schemas[name].get("properties", {})), name
    assert not {"questions", "answers", "score"}.intersection(schemas["StudentTaskSubmitted"]["properties"])
    assert schemas["PublishTaskCreated"]["properties"]["replayed"]["const"] is False
    assert schemas["PublishTaskReplayed"]["properties"]["replayed"]["const"] is True
    assert schemas["UserPublic"]["properties"]["status"]["const"] == "active"
    assert spec["paths"]["/me"]["get"]["security"] == []
    assert spec["paths"]["/auth/login"]["post"]["security"] == [{"cookieAuth": []}]

    paths = [ROOT / "README.md"] + list((ROOT / "docs").glob("*.md"))
    paths += [ROOT / "database/README.md", ROOT / "frontend/README.md", ROOT / "frontend/docs/data-contracts.md"]
    paths += list((ROOT / "backend").glob("*.md"))
    json_blocks = 0
    for path in paths:
        text = path.read_text()
        for link in re.findall(r"\[[^\]]*\]\(([^)]+)\)", text):
            if link.startswith(("http://", "https://", "#")):
                continue
            destination, _, anchor = link.partition("#")
            target = (path.parent / destination).resolve()
            assert target.exists(), (str(path), link)
            if anchor and target.suffix == ".md":
                headings = re.findall(r"^#{1,6}\s+(.+)$", target.read_text(), re.M)
                slugs = {slug(heading) for heading in headings}
                assert anchor in slugs, (str(path), anchor)
        for block in re.findall(r"```json\s*\n(.*?)\n```", text, re.S):
            json.loads(block)
            json_blocks += 1
    print("PASS OpenAPI 3.1 structure and local references")
    print("PASS 88 retained operation IDs match inventory; 83 available, 5 recognition operations archived; 4 reserved")
    print("PASS parameter placement, CSRF declarations, status/error-code mappings")
    print(f"PASS {successes} positive/negative model examples")
    print("PASS student field whitelist, submitted receipt branch, publication replay flags")
    print(f"PASS documentation links/anchors and {json_blocks} JSON blocks")
    print("NOTE: no HTTP server, database mutation, or endpoint permission test was executed")
    print("OpenAPI SHA-256: " + hashlib.sha256(SPEC_FILE.read_bytes()).hexdigest())


def resolve(spec, item):
    if "$ref" not in item:
        return item
    current = spec
    for key in item["$ref"].removeprefix("#/").split("/"):
        current = current[key.replace("~1", "/").replace("~0", "~")]
    return current


def slug(heading):
    return "".join(char for char in heading.lower() if char.isalnum() or char in " -_").replace(" ", "-")


if __name__ == "__main__":
    main()
