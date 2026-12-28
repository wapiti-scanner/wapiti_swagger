"""Tests for the lists of types allowed by OpenAPI 3.1, in parameters and components"""

import json

import pytest

from wapiti_swagger.parser import parse, resolve_schema


@pytest.mark.parametrize(
    "schema, param_type, nullable",
    [
        ({"type": ["integer", "null"]}, "integer", True),
        ({"type": ["null", "string"]}, "string", True),
        # Unquoted null in a YAML file
        ({"type": ["string", None]}, "string", True),
        ({"type": ["integer", "string"]}, "integer", False),
        ({"type": ["null"]}, "null", True),
        ({"type": []}, "", False),
        ({"type": "string"}, "string", False),
        ({"type": "string", "nullable": True}, "string", True),
        ({}, "", False),
    ],
)
def test_parameter_and_body_type(tmp_path, schema, param_type, nullable):
    path = tmp_path / "openapi.json"
    operation = {
        "parameters": [{"name": "status", "in": "query", "schema": schema}],
        "requestBody": {"content": {"application/json": {"schema": schema}}},
    }
    path.write_text(json.dumps({"openapi": "3.1.0", "paths": {"/items": {"post": operation}}}), encoding="utf-8")

    parameters = parse(str(path)).requests[0].parameters

    assert [(parameter.location, parameter.param_type, parameter.nullable) for parameter in parameters] == [
        ("query", param_type, nullable),
        ("body", param_type, nullable),
    ]


def test_references_of_optional_objects_and_arrays_are_resolved():
    pet = {"type": "object", "properties": {"id": {"type": "integer"}}}
    reference = {"$ref": "#/components/schemas/Pet"}
    components = {"schemas": {"Pet": pet}}

    optional_object = {"type": ["object", "null"], "properties": {"pet": reference}}
    assert resolve_schema(optional_object, components)["properties"] == {"pet": pet}

    optional_array = {"type": ["array", "null"], "items": reference}
    assert resolve_schema(optional_array, components)["items"] == pet
