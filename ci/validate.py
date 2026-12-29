"""Validate the OpenAPI 3.1 and GraphQL contracts.

Usage: validate.py OPENAPI SDL
"""

import sys
from pathlib import Path

import yaml
from graphql import build_schema, validate_schema
from openapi_spec_validator import validate


def openapi_errors(path):
    try:
        spec = yaml.safe_load(Path(path).read_text())
        if not str(spec.get("openapi", "")).startswith("3.1."):
            return ["the version must be OpenAPI 3.1"]
        validate(spec)
    except Exception as error:  # the validator raises several unrelated types
        return [str(error).splitlines()[0]]
    return []


def graphql_errors(path):
    try:
        return [error.message for error in validate_schema(build_schema(Path(path).read_text()))]
    except Exception as error:  # syntax and unknown type errors
        return [str(error).splitlines()[0]]


def main(openapi_path, sdl_path):
    failed = False
    for path, errors in ((openapi_path, openapi_errors(openapi_path)), (sdl_path, graphql_errors(sdl_path))):
        for error in errors:
            print(f"::error file={path}::{error}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
