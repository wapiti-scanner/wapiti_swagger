"""Resolution of the `$ref` references found in the components of a Swagger (openAPI) file"""

import logging
from typing import Any, Dict, Optional, Set, Tuple


def ref_name(schema: dict) -> Optional[str]:
    """
    Returns the name of the component a schema points to, or None if the schema is not a reference.

    Example: {"$ref": "#/components/schemas/Pet"} gives "Pet".
    """
    ref = schema.get("$ref")
    if not isinstance(ref, str):
        return None
    return ref.split("/")[-1]


def get_type(schema: dict, default: Any = None) -> Any:
    """
    Returns the type of a schema, or the default value if it doesn't have any.

    OpenAPI 3.1 allows a list of types, mostly used for optional values: ["string", "null"]. The first one is returned,
    null only being used if there is nothing else.
    """
    schema_type = schema.get("type", default)
    if not isinstance(schema_type, list):
        return schema_type

    types = [name for name in schema_type if isinstance(name, str)]
    return next((name for name in types if name != "null"), types[0] if types else default)


def is_nullable(schema: dict) -> bool:
    """Tells if a schema accepts null: "nullable" in OpenAPI 3.0, a "null" entry in the list of types in OpenAPI 3.1."""
    schema_type = schema.get("type")
    if isinstance(schema_type, list) and ("null" in schema_type or None in schema_type):
        # None is an unquoted null in a YAML file
        return True
    return schema.get("nullable", False)


def find_referenced_object(data: dict, ref: str) -> Optional[dict]:
    """
    Returns the object of the Swagger file a reference points to, or None if it can't be found.

    A reference is a JSON pointer: "#/components/parameters/limitParam" is the "limitParam" entry
    of the "parameters" section of the "components" section of the file.
    References to another file ("Pet.json", "https://example.com/api.yaml#/...") are not supported.

    :param data: The Swagger/OpenAPI specification as a dictionary.
    :param ref: The value of a `$ref` entry.
    """
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return None

    target = data
    for key in ref[2:].split("/"):
        # JSON pointer (RFC 6901) escape sequences, used for keys containing "/" or "~" such as paths
        key = key.replace("~1", "/").replace("~0", "~")
        if not isinstance(target, dict) or key not in target:
            return None
        target = target[key]

    return target if isinstance(target, dict) else None


class SchemaResolver:  # pylint: disable=too-few-public-methods
    """
    Replaces the `$ref` references of a schema with the schema they point to.

    References can form loops (a `Node` schema having a `parent` property which is a `Node` too).
    A loop is cut at the place where it comes back to a reference whose resolution is not finished yet:
    there, the reference is considered unresolvable.
    """

    def __init__(self, schemas: Dict[str, dict]):
        """
        :param schemas: The raw (unresolved) schemas, by name.
        """
        self._schemas = schemas
        # Result of every reference met so far.
        # None means "unresolvable": unknown or empty schema, or resolution still in progress (loop).
        self._resolved_refs: Dict[str, Optional[dict]] = {}
        # Result of schema objects already met, by identity. A YAML alias puts the very same object at
        # several places: a 2 KB file whose anchors each use the previous one twice holds 2^n paths to
        # its last schema, and resolving it again at each of them never ended.
        # A result depends on the references being resolved when it was computed, as one of them met again
        # beneath is cut: such a result is only valid until one of these references is resolved, so it goes
        # in _cut_schemas, emptied each time a reference is resolved. The others never change.
        self._resolved_schemas: Dict[int, Tuple[dict, dict]] = {}
        self._cut_schemas: Dict[int, Tuple[dict, dict]] = {}
        # References being resolved, and number of loops cut so far
        self._refs_in_progress: Set[str] = set()
        self._cuts = 0

    def resolve(self, schema: dict) -> Optional[dict]:
        """
        Returns a copy of the schema where references are replaced with the schema they point to.

        :return: The resolved schema, or None if the schema is a reference that can't be resolved.
        """
        if not schema or not isinstance(schema, dict):
            return schema

        if "$ref" in schema:
            return self._resolve_ref(schema)

        if id(schema) in self._resolved_schemas:
            return dict(self._resolved_schemas[id(schema)][1])
        if id(schema) in self._cut_schemas:
            # Its loop cut is part of this result too
            self._cuts += 1
            return dict(self._cut_schemas[id(schema)][1])
        cuts = self._cuts

        resolved = dict(schema)
        if get_type(schema) == "object" and "properties" in schema:
            resolved["properties"] = self._resolve_properties(schema["properties"])
        elif get_type(schema) == "array" and "items" in schema:
            resolved_items = self.resolve(schema["items"])
            # Unresolvable items are left untouched
            if resolved_items is not None:
                resolved["items"] = resolved_items
        # The schema is kept with its result so that its id is not given to another object meanwhile
        memo = self._resolved_schemas if cuts == self._cuts else self._cut_schemas
        memo[id(schema)] = (schema, resolved)
        return resolved

    def _resolve_properties(self, properties: Dict[str, dict]) -> Dict[str, dict]:
        """Resolves each property of an object, dropping the ones that can't be resolved."""
        resolved_properties = {}
        for name, property_schema in properties.items():
            resolved_property = self.resolve(property_schema)
            if resolved_property is not None:
                resolved_properties[name] = resolved_property
        return resolved_properties

    def _resolve_ref(self, schema: dict) -> Optional[dict]:
        """Returns the resolved version of the schema a reference points to, or None if it can't be resolved."""
        ref = schema["$ref"]

        if ref not in self._resolved_refs:
            # Until the resolution is over, the reference is unresolvable: this is what cuts the loops
            self._resolved_refs[ref] = None
            self._refs_in_progress.add(ref)
            self._resolved_refs[ref] = self.resolve(self._schemas.get(ref_name(schema))) or None
            self._refs_in_progress.remove(ref)
            self._cut_schemas.clear()
        elif self._resolved_refs[ref] is None:
            if ref in self._refs_in_progress:
                self._cuts += 1
            logging.debug("Skipping unresolvable or circular reference: %s", ref)

        resolved = self._resolved_refs[ref]
        # Each use of a reference gets its own copy so that it can be modified independently
        return dict(resolved) if resolved else None


def resolve_schema(schema: dict, components: dict) -> Optional[dict]:
    """
    Resolves the `$ref` entries of a single schema.

    :param schema: The schema to resolve.
    :param components: The raw components, references are looked up in their "schemas" section.
    :return: The resolved schema, or None if the schema is a reference that can't be resolved.
    """
    return SchemaResolver(components.get("schemas", {})).resolve(schema)


def parse_components(components: dict) -> Dict[str, Dict[str, dict]]:
    """
    Resolves the `$ref` entries of every section ("schemas", "parameters"...) of the components.

    For Swagger 2.0 files, pass the `definitions` section as "schemas".

    :param components: The raw components section of the Swagger file.
    :return: The same sections, with resolved entries. Entries that can't be resolved are dropped.
    """
    # One resolver for all the sections, so that a reference used several times is resolved only once
    resolver = SchemaResolver(components.get("schemas", {}))
    resolved_components = {"schemas": {}, "parameters": {}}

    for section_name, section in components.items():
        if not isinstance(section, dict):
            continue

        resolved_components[section_name] = {}
        for name, schema in section.items():
            resolved = resolver.resolve(schema)
            if resolved is not None:
                resolved_components[section_name][name] = resolved

    return resolved_components
