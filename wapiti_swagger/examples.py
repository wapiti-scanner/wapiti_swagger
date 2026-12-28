"""Generation of example values matching the schemas of a Swagger (openAPI) file"""

from typing import Any, Dict, List, Optional, Set, Union
from uuid import uuid4

from wapiti_swagger.components import get_type, ref_name

# What an example can be: a JSON-like value
RequestBody = Union[Dict[str, Any], List[Any], str, int, float, bool]

# Example value of a string, depending on its format
default_string_values = {
    "date": "2024-01-01",
    "date-time": "2023-03-03T20:35:34.32",
    "email": "wapiti2021@mailinator.com",
    "uuid": str(uuid4()),
    "hostname": "google.com",
    "ipv4": "8.8.8.8",
    "ipv6": "2a00:1450:4007:818::200e",
    "uri": "https://example.com/api",
    "url": "https://example.com",
    "byte": "d2FwaXRp",
    "binary": "hello there",
    "password": "Letm3in_",
}

# Limits on the example of one schema. The file may come from the scanned target: a schema referencing
# another one twice, which references the next one twice, and so on, doubles the example at each level
# (2^n values for n schemas of a few bytes each), and a long chain of references nests it deeper than
# Python's recursion limit. Real request bodies stay far below these limits.
MAX_VALUES = 10_000
MAX_DEPTH = 64

# Example value of the other scalar types
default_scalar_values = {
    "integer": 1,
    "number": 1.0,
    "boolean": True,
}


class ExampleGenerator:  # pylint: disable=too-few-public-methods
    """
    Builds an example value for a schema, following its `$ref` references.

    References can form loops (a `Node` schema having a `parent` property which is a `Node` too).
    A loop is cut at the place where it comes back to a reference being generated: there, the value is None.

    The example is also cut, with None values, past MAX_DEPTH levels of nesting or once MAX_VALUES values
    were generated, see MAX_VALUES.
    """

    def __init__(self, schemas: Dict[str, dict], binary_value: Any = None):
        """
        :param schemas: The schemas that references point to, by name.
        :param binary_value: See generate_request_body_from_schema.
        """
        self._schemas = schemas
        self._binary_value = binary_value
        # References on the path from the root schema to the one being generated
        self._refs_in_progress: Set[str] = set()
        self._depth = 0
        self._values_left = MAX_VALUES

    def generate(self, schema: Optional[dict]) -> Optional[RequestBody]:
        """Returns an example value for the schema, or None if there is nothing to generate."""
        if self._depth >= MAX_DEPTH or self._values_left <= 0:
            return None

        # Counted even if there is nothing to generate: a list of alternatives may hold many empty schemas
        self._values_left -= 1
        if not schema or not isinstance(schema, dict):
            return None

        self._depth += 1
        try:
            return self._generate(schema)
        finally:
            self._depth -= 1

    def _generate(self, schema: dict) -> Optional[RequestBody]:
        if "$ref" in schema:
            return self._generate_ref(schema)
        if any(isinstance(schema.get(keyword), list) for keyword in ("allOf", "anyOf", "oneOf")):
            return self._generate_combined(schema)
        return self._generate_typed(schema)

    def _generate_typed(self, schema: dict) -> Optional[RequestBody]:
        if "type" not in schema and get_enum_value(schema) is not None:
            return get_enum_value(schema)

        # A schema without type is considered an object
        schema_type = get_type(schema, "object")
        if schema_type == "null":
            return None
        if schema_type == "object":
            return self._generate_object(schema)
        if schema_type == "array":
            return [self.generate(schema.get("items"))]
        if self._binary_value is not None and is_file(schema):
            return self._binary_value
        return generate_scalar(schema_type, schema)

    def _generate_combined(self, schema: dict) -> Optional[RequestBody]:
        """
        Generates an example for a schema made of other ones: all of them (allOf), or one of them (anyOf, oneOf).

        These keywords can be used together, and along with the usual ones (type, properties...).
        """
        default = schema.get("default")
        if default is not None and not isinstance(default, (dict, list)):
            return default

        example = None
        if any(keyword in schema for keyword in ("type", "properties", "enum", "const")):
            example = self._generate_typed(schema)

        for keyword in ("allOf", "anyOf", "oneOf"):
            members = schema.get(keyword)
            if not isinstance(members, list):
                continue
            for member in members:
                member_example = self.generate(member)
                example = merge_examples(example, member_example)
                if keyword != "allOf" and member_example is not None:
                    # One alternative is enough. The null type, used for optional values, gives None.
                    break
        return example

    def _generate_ref(self, schema: dict) -> Optional[RequestBody]:
        ref = schema["$ref"]
        if ref in self._refs_in_progress:
            return None  # Loop

        self._refs_in_progress.add(ref)
        example = self.generate(self._schemas.get(ref_name(schema)))
        self._refs_in_progress.remove(ref)
        return example

    def _generate_object(self, schema: dict) -> Dict[str, Any]:
        required_properties = schema.get("required", [])
        example = {}
        for name, property_schema in schema.get("properties", {}).items():
            value = self.generate(property_schema)
            if value is None and name in required_properties:
                value = "<required>"
            example[name] = value
        return example


def merge_examples(first: Optional[RequestBody], second: Optional[RequestBody]) -> Optional[RequestBody]:
    """
    Returns an example matching two schemas, from the example of each one.

    Objects get the properties of both. Otherwise the second example is used, unless it is empty: its schema may only
    hold a description or a list of required properties.
    """
    if second is None or second == {}:
        return second if first is None else first
    if isinstance(first, dict) and isinstance(second, dict):
        merged = dict(first)
        for name, value in second.items():
            merged[name] = merge_examples(merged.get(name), value)
        return merged
    return second


def get_enum_value(schema: dict) -> Any:
    """Returns the first value accepted by a schema which lists them (enum) or only accepts one (const), or None."""
    if schema.get("const") is not None:
        return schema["const"]
    values = schema.get("enum")
    if not isinstance(values, list):
        return None
    return next((value for value in values if value is not None), None)


def is_file(schema: dict) -> bool:
    """
    Tells if a schema is the one of a file, sent as raw bytes.

    OpenAPI 3.0 uses the "binary" format. OpenAPI 3.1 uses a media type without encoding instead: with an encoding
    (base64) the content is text, and a string holding JSON is text too.
    """
    if get_type(schema) != "string":
        return False
    if schema.get("format") == "binary":
        return True
    media_type = schema.get("contentMediaType")
    return bool(media_type) and media_type != "application/json" and not schema.get("contentEncoding")


def generate_scalar(schema_type: Any, schema: dict) -> RequestBody:
    """Returns an example value for a schema which is neither an object nor an array."""
    enum_value = get_enum_value(schema)
    # Optional values often default to null: an example is more useful
    default = schema.get("default")
    if schema_type == "string":
        if enum_value is not None:
            return enum_value
        return default_string_values.get(schema.get("format"), "default") if default is None else default

    # The type may be anything in a malformed file, even a value which can't be looked up
    if isinstance(schema_type, str) and schema_type in default_scalar_values:
        if default is not None:
            return default
        return default_scalar_values[schema_type] if enum_value is None else enum_value

    # Unsupported type ("file"...): a placeholder
    return f"<{schema_type or 'unknown'}>"


def generate_request_body_from_schema(
    schema: Optional[dict], resolved_components: dict, binary_value: Any = None
) -> Optional[RequestBody]:
    """
    Generates an example request body from a schema.

    :param schema: The schema to generate a body from, typically the `schema` attribute of a Parameter.
    :param resolved_components: The components of the Swagger file (`ParsedSwagger.components`),
                                references are looked up in their "schemas" section.
    :param binary_value: The value to use for the files (see is_file), given back as it is
                         wherever a file is expected. It allows to tell the files of a multipart/form-data body from
                         its other fields. By default, files get an example string like the other formats.
    :return: A dictionary, list, or scalar representing a valid request body, or None if the schema is empty.
    """
    return ExampleGenerator(resolved_components.get("schemas", {}), binary_value).generate(schema)
