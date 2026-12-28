import pytest

from wapiti_swagger.parser import default_string_values, generate_request_body_from_schema

NO_COMPONENTS = {"schemas": {}}


@pytest.mark.parametrize(
    "schema, expected",
    [
        ({"type": "integer"}, 1),
        ({"type": "integer", "default": 7}, 7),
        ({"type": "number"}, 1.0),
        ({"type": "number", "default": 2.5}, 2.5),
        ({"type": "boolean"}, True),
        ({"type": "boolean", "default": False}, False),
        ({"type": "string"}, "default"),
        ({"type": "string", "default": "foo"}, "foo"),
        ({"type": "string", "format": "email"}, default_string_values["email"]),
        ({"type": "string", "format": "unknown-format"}, "default"),
        ({"type": "string", "enum": ["red", "green"]}, "red"),
        ({"type": "file"}, "<file>"),
        ({"type": ""}, "<unknown>"),
    ],
)
def test_generate_scalar_values(schema, expected):
    assert generate_request_body_from_schema(schema, NO_COMPONENTS) == expected


def test_generate_empty_schema_returns_none():
    assert generate_request_body_from_schema({}, NO_COMPONENTS) is None
    assert generate_request_body_from_schema(None, NO_COMPONENTS) is None


def test_generate_object_defaults_to_object_type():
    schema = {"properties": {"age": {"type": "integer"}}}
    assert generate_request_body_from_schema(schema, NO_COMPONENTS) == {"age": 1}


def test_generate_array():
    schema = {"type": "array", "items": {"type": "string", "format": "ipv4"}}
    assert generate_request_body_from_schema(schema, NO_COMPONENTS) == ["8.8.8.8"]

    # Array without items: the item schema is empty
    assert generate_request_body_from_schema({"type": "array"}, NO_COMPONENTS) == [None]


def test_generate_marks_empty_required_fields():
    schema = {
        "type": "object",
        "required": ["blob", "name"],
        "properties": {
            "blob": {},
            "name": {"type": "string"},
            "optional": {},
        },
    }
    assert generate_request_body_from_schema(schema, NO_COMPONENTS) == {
        "blob": "<required>",
        "name": "default",
        "optional": None,
    }


def test_generate_breaks_circular_references():
    components = {
        "schemas": {
            "Node": {
                "type": "object",
                "required": ["parent"],
                "properties": {
                    "name": {"type": "string"},
                    "parent": {"$ref": "#/components/schemas/Node"},
                    "children": {"type": "array", "items": {"$ref": "#/components/schemas/Node"}},
                },
            }
        }
    }

    body = generate_request_body_from_schema({"$ref": "#/components/schemas/Node"}, components)
    assert body == {"name": "default", "parent": "<required>", "children": [None]}


def test_generate_reuses_same_reference_in_siblings():
    components = {
        "schemas": {
            "Address": {"type": "object", "properties": {"city": {"type": "string"}}},
            "Order": {
                "type": "object",
                "properties": {
                    "billing": {"$ref": "#/components/schemas/Address"},
                    "shipping": {"$ref": "#/components/schemas/Address"},
                },
            },
        }
    }

    body = generate_request_body_from_schema({"$ref": "#/components/schemas/Order"}, components)
    assert body == {"billing": {"city": "default"}, "shipping": {"city": "default"}}


def test_generate_unknown_reference_returns_none():
    assert generate_request_body_from_schema({"$ref": "#/components/schemas/Missing"}, NO_COMPONENTS) is None


def test_generate_without_schemas_section():
    assert generate_request_body_from_schema({"$ref": "#/components/schemas/Missing"}, {}) is None


def test_generate_tolerates_unusual_schemas():
    # Empty enum: fall back on the default string
    assert generate_request_body_from_schema({"type": "string", "enum": []}, NO_COMPONENTS) == "default"
    # Not a type
    assert generate_request_body_from_schema({"type": {"a": "b"}}, NO_COMPONENTS) == "<{'a': 'b'}>"


@pytest.mark.parametrize(
    "schema, expected",
    [
        ({"type": ["string", "null"]}, "default"),
        ({"type": ["null", "string"]}, "default"),
        ({"type": ["string", "null"], "format": "email"}, default_string_values["email"]),
        ({"type": ["string", "null"], "enum": [None, "available"]}, "available"),
        ({"type": ["integer", "null"]}, 1),
        ({"type": ["integer", "null"], "default": 5}, 5),
        ({"type": ["integer", "null"], "default": 0}, 0),
        ({"type": ["boolean", "null"], "default": False}, False),
        ({"type": ["integer", "string"]}, 1),
        ({"type": ["array", "null"], "items": {"type": ["integer", "null"]}}, [1]),
        ({"type": ["object", "null"], "properties": {"id": {"type": ["integer", "null"]}}}, {"id": 1}),
        ({"type": ["null"]}, None),
        # Optional values often default to null: an example is more useful
        ({"type": ["string", "null"], "default": None}, "default"),
        ({"type": ["integer", "null"], "default": None}, 1),
        ({"type": "string", "nullable": True, "default": None}, "default"),
        # Malformed lists: like a schema without type
        ({"type": []}, {}),
        ({"type": [None, ["string"], {}]}, {}),
    ],
)
def test_generate_list_of_types(schema, expected):
    """OpenAPI 3.1 allows a list of types, mostly to describe optional values"""
    assert generate_request_body_from_schema(schema, NO_COMPONENTS) == expected


def test_generate_binary_value_for_optional_file():
    schema = {"type": ["string", "null"], "format": "binary"}
    assert generate_request_body_from_schema(schema, NO_COMPONENTS, binary_value=b"GIF89a") == b"GIF89a"


def test_generate_binary_value():
    binary = ("pix.gif", b"GIF89a", "image/gif")
    components = {
        "schemas": {
            "File": {"type": "string", "format": "binary"},
            "Files": {"type": "array", "items": {"$ref": "#/components/schemas/File"}},
        }
    }
    schema = {
        "type": "object",
        "required": ["avatar"],
        "properties": {
            "avatar": {"type": "string", "format": "binary", "default": "ignored"},
            "document": {"$ref": "#/components/schemas/File"},
            "photos": {"$ref": "#/components/schemas/Files"},
            "nested": {"type": "object", "properties": {"file": {"$ref": "#/components/schemas/File"}}},
            # Text for the server: base64
            "byte": {"type": "string", "format": "byte"},
            "title": {"type": "string"},
            "count": {"type": "integer", "format": "binary"},
        },
    }

    assert generate_request_body_from_schema(schema, components, binary_value=binary) == {
        "avatar": binary,
        "document": binary,
        "photos": [binary],
        "nested": {"file": binary},
        "byte": default_string_values["byte"],
        "title": "default",
        "count": 1,
    }


def test_generate_binary_without_value():
    schema = {"type": "string", "format": "binary"}
    assert generate_request_body_from_schema(schema, NO_COMPONENTS) == default_string_values["binary"]
    # Any value can be given, even an empty one
    assert generate_request_body_from_schema(schema, NO_COMPONENTS, binary_value=b"") == b""


@pytest.mark.parametrize(
    "schema, is_file",
    [
        # OpenAPI 3.0, FastAPI 0.115
        ({"type": "string", "format": "binary"}, True),
        # OpenAPI 3.1, FastAPI 0.130 and 0.140
        ({"type": "string", "contentMediaType": "application/octet-stream"}, True),
        # FastAPI 0.169
        ({"type": "string", "format": "binary", "contentMediaType": "application/octet-stream"}, True),
        ({"type": "string", "contentMediaType": "image/png", "contentEncoding": "base64"}, False),
        ({"type": "string", "contentMediaType": "application/json"}, False),
        ({"type": "string", "format": "byte"}, False),
        ({"type": "string"}, False),
    ],
)
def test_generate_binary_value_for_files_only(schema, is_file):
    value = generate_request_body_from_schema(schema, NO_COMPONENTS, binary_value=b"GIF89a")
    assert (value == b"GIF89a") is is_file
