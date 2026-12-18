"""Swagger files crafted to exhaust the parser: the file may come from the scanned target"""
import json
import time

import pytest

from wapiti_swagger.examples import MAX_DEPTH, MAX_VALUES
from wapiti_swagger.parser import generate_request_body_from_schema, parse


def openapi_file(schema, schemas=None) -> dict:
    return {
        "openapi": "3.0.0",
        "info": {"title": "t", "version": "1"},
        "paths": {
            "/ping": {
                "post": {
                    "requestBody": {"content": {"application/json": {"schema": schema}}},
                    "responses": {"200": {"description": "ok"}},
                }
            }
        },
        "components": {"schemas": schemas or {}},
    }


def ref(name: str) -> dict:
    return {"$ref": f"#/components/schemas/{name}"}


def count_values(value) -> int:
    if isinstance(value, dict):
        return 1 + sum(count_values(item) for item in value.values())
    if isinstance(value, list):
        return 1 + sum(count_values(item) for item in value)
    return 1


def depth(value) -> int:
    if isinstance(value, dict):
        return 1 + max((depth(item) for item in value.values()), default=0)
    if isinstance(value, list):
        return 1 + max((depth(item) for item in value), default=0)
    return 0


def body_schema(parsed):
    return parsed.requests[0].parameters[0].schema


def test_schemas_doubling_at_each_level(tmp_path):
    # Each schema references the next one twice: the full example would hold 2^40 values
    levels = 40
    schemas = {
        f"A{i}": {"type": "object", "properties": {"left": ref(f"A{i + 1}"), "right": ref(f"A{i + 1}")}}
        for i in range(1, levels)
    }
    schemas[f"A{levels}"] = {"type": "object", "properties": {"self": ref(f"A{levels}"), "v": {"type": "string"}}}
    path = tmp_path / "doubling.json"
    path.write_text(json.dumps(openapi_file(ref("A1"), schemas)))

    start = time.monotonic()
    parsed = parse(str(path))
    body = generate_request_body_from_schema(body_schema(parsed), parsed.components)
    assert time.monotonic() - start < 5

    assert count_values(body) <= 2 * MAX_VALUES
    assert len(json.dumps(body)) < 1_000_000


def test_yaml_aliases_doubling_at_each_level(tmp_path):
    # Each anchor uses the previous one twice: the same object is reachable through 2^40 paths
    levels = 40
    lines = [
        "openapi: 3.0.0",
        "info: {title: t, version: '1'}",
        "x-defs:",
        "  l0: &l0 {type: string}",
    ]
    lines += [
        f"  l{i}: &l{i} {{type: object, properties: {{a: *l{i - 1}, b: *l{i - 1}}}}}"
        for i in range(1, levels + 1)
    ]
    lines += [
        "paths:",
        "  /ping:",
        "    post:",
        "      requestBody:",
        "        content:",
        "          application/json:",
        f"            schema: *l{levels}",
        "      responses: {'200': {description: ok}}",
        "components:",
        "  schemas:",
        f"    Big: *l{levels}",
    ]
    path = tmp_path / "aliases.yaml"
    path.write_text("\n".join(lines) + "\n")

    start = time.monotonic()
    parsed = parse(str(path))
    body = generate_request_body_from_schema(body_schema(parsed), parsed.components)
    body_from_component = generate_request_body_from_schema(ref("Big"), parsed.components)
    assert time.monotonic() - start < 5

    assert count_values(body) <= 2 * MAX_VALUES
    assert count_values(body_from_component) <= 2 * MAX_VALUES


def test_long_chain_of_references_is_cut():
    schemas = {f"A{i}": {"type": "object", "properties": {"next": ref(f"A{i + 1}")}} for i in range(500)}
    schemas["A500"] = {"type": "string"}

    body = generate_request_body_from_schema(ref("A0"), {"schemas": schemas})
    assert depth(body) <= MAX_DEPTH


def test_regular_nesting_is_kept():
    schemas = {f"A{i}": {"type": "object", "properties": {"next": ref(f"A{i + 1}")}} for i in range(10)}
    schemas["A10"] = {"type": "string", "format": "email"}

    body = generate_request_body_from_schema(ref("A0"), {"schemas": schemas})
    for _ in range(10):
        body = body["next"]
    assert body == "wapiti2021@mailinator.com"


def test_too_deep_json_does_not_crash(tmp_path):
    # Depending on the Python version and on the stack available, the JSON decoder raises RecursionError, which
    # parse() reports as an invalid file, or decodes it: the file is then just a useless API description.
    path = tmp_path / "nested.json"
    path.write_text('{"openapi": "3.0.0", "paths": ' + '{"a": ' * 100_000 + "1" + "}" * 100_001)
    try:
        parse(str(path))
    except ValueError as exception:
        assert "nested too deeply" in str(exception)


def test_yaml_alias_used_inside_itself_is_invalid(tmp_path):
    path = tmp_path / "self_alias.yaml"
    path.write_text(
        "openapi: 3.0.0\n"
        "paths:\n"
        "  /ping:\n"
        "    post:\n"
        "      requestBody:\n"
        "        content:\n"
        "          application/json:\n"
        "            schema: &node {type: object, properties: {child: *node}}\n"
        "      responses: {'200': {description: ok}}\n"
        "components:\n"
        "  schemas:\n"
        "    Node: *node\n"
    )
    with pytest.raises(ValueError, match="nested too deeply"):
        parse(str(path))


def test_long_chain_of_components_is_invalid(tmp_path):
    schemas = {f"A{i}": {"type": "object", "properties": {"next": ref(f"A{i + 1}")}} for i in range(5000)}
    schemas["A5000"] = {"type": "string"}
    path = tmp_path / "chain.json"
    path.write_text(json.dumps(openapi_file(ref("A0"), schemas)))

    with pytest.raises(ValueError, match="nested too deeply"):
        parse(str(path))


def test_recursive_component_referenced_before_its_definition(tmp_path):
    # Category is reached first through Product, while its own resolution cuts the parent and children loops:
    # that result must not be reused for the entry of Category itself
    schemas = {
        "Product": {"type": "object", "properties": {"id": {"type": "integer"}, "category": ref("Category")}},
        "Category": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "parent": ref("Category"),
                "children": {"type": "array", "items": ref("Category")},
            },
        },
    }
    path = tmp_path / "recursive.json"
    path.write_text(json.dumps(openapi_file(ref("Category"), schemas)))

    parsed = parse(str(path))
    assert generate_request_body_from_schema(body_schema(parsed), parsed.components) == {
        "name": "default",
        "parent": {"name": "default", "children": [None]},
        "children": [{"name": "default", "children": [None]}],
    }
