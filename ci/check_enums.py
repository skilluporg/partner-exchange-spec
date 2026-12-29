"""Fail when the enums of the OpenAPI and GraphQL contracts differ.

Usage: check_enums.py OPENAPI SDL ALLOWLIST

Enums are matched by name. An enum that exists on one side only fails unless the
allowlist names it with a reason.
"""

import sys
from pathlib import Path

import yaml
from graphql import GraphQLEnumType, build_schema


def openapi_enums(path):
    spec = yaml.safe_load(Path(path).read_text())
    schemas = spec.get("components", {}).get("schemas", {})
    return {
        name: {str(value) for value in schema["enum"] if value is not None}
        for name, schema in schemas.items()
        if "enum" in schema
    }


def graphql_enums(path):
    schema = build_schema(Path(path).read_text())
    return {
        name: set(kind.values)
        for name, kind in schema.type_map.items()
        if isinstance(kind, GraphQLEnumType) and not name.startswith("__")
    }


def problems(openapi, graphql, allowed):
    for name in sorted(openapi.keys() | graphql.keys()):
        if name not in graphql:
            if name not in (allowed.get("openapi_only") or {}):
                yield f"{name}: exists in OpenAPI but not in GraphQL"
        elif name not in openapi:
            if name not in (allowed.get("graphql_only") or {}):
                yield f"{name}: exists in GraphQL but not in OpenAPI"
        else:
            for value in sorted(openapi[name] - graphql[name]):
                yield f"{name}: {value} is missing in GraphQL"
            for value in sorted(graphql[name] - openapi[name]):
                yield f"{name}: {value} is missing in OpenAPI"


def main(openapi_path, sdl_path, allowlist_path):
    allowed = yaml.safe_load(Path(allowlist_path).read_text()) or {}
    found = list(problems(openapi_enums(openapi_path), graphql_enums(sdl_path), allowed))
    for problem in found:
        print(f"::error::{problem}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
