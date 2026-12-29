"""Each case changes a copy of a small fixture contract and runs the real check."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CI = ROOT / "ci"
FIXTURES = CI / "tests/fixtures"
SPEC = "openapi/events.openapi.yaml"
SDL = "graphql/schema.graphql"


def run(*cmd, cwd=ROOT):
    return subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True)


@pytest.fixture
def contract(tmp_path):
    """Return a factory for editable copies of the fixture contract."""

    def make(name="head"):
        target = tmp_path / name
        shutil.copytree(FIXTURES / "openapi", target / "openapi")
        shutil.copytree(FIXTURES / "graphql", target / "graphql")
        return target

    return make


def edit_spec(folder, change):
    path = folder / SPEC
    spec = yaml.safe_load(path.read_text())
    change(spec)
    path.write_text(yaml.safe_dump(spec, sort_keys=False))


def schema(spec, name):
    return spec["components"]["schemas"][name]


def add_enum_openapi(folder, value="PAUSED"):
    edit_spec(folder, lambda s: schema(s, "ExampleStatus")["enum"].append(value))


def add_enum_graphql(folder, value="PAUSED"):
    path = folder / SDL
    path.write_text(path.read_text().replace("  CLOSED\n", f"  CLOSED\n  {value}\n"))


def breaking(base, head):
    return run("bash", CI / "breaking.sh", base, head)


def enums(folder, config=CI / "enum-check.yaml"):
    return run(sys.executable, CI / "check_enums.py", folder / SPEC, folder / SDL, config)


def validate(folder):
    return run(sys.executable, CI / "validate.py", folder / SPEC, folder / SDL)


def lint(folder):
    spectral = CI / "node_modules/.bin/spectral"
    return run(spectral, "lint", folder / SPEC, "--ruleset", ROOT / ".spectral.yaml")


def test_unchanged_contract_passes(contract):
    base, head = contract("base"), contract()
    for result in (validate(head), lint(head), enums(head), breaking(base, head)):
        assert result.returncode == 0, result.stdout + result.stderr


def remove_property(model, name, required=False):
    def change(spec):
        del schema(spec, model)["properties"][name]
        if required:
            schema(spec, model)["required"].remove(name)

    return change


@pytest.mark.parametrize(
    "change, rule",
    [
        (remove_property("ExampleStatusChanged", "note"), "request-property-removed"),
        (remove_property("ExampleStatusChanged", "status", True), "request-property-removed"),
        (remove_property("Receipt", "reference"), "response-optional-property-removed"),
        (
            lambda s: schema(s, "ExampleStatusChanged")["required"].append("note"),
            "request-property-became-required",
        ),
    ],
    ids=["optional-request", "required-request", "optional-response", "became-required"],
)
def test_breaking_change_fails(contract, change, rule):
    base, head = contract("base"), contract()
    edit_spec(head, change)
    result = breaking(base, head)
    assert result.returncode == 1, result.stdout + result.stderr
    assert rule in result.stdout


def test_new_optional_property_passes(contract):
    base, head = contract("base"), contract()
    edit_spec(
        head,
        lambda s: schema(s, "ExampleStatusChanged")["properties"].update(extra={"type": "string"}),
    )
    result = breaking(base, head)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("add", [add_enum_openapi, add_enum_graphql])
def test_enum_value_on_one_side_fails(contract, add):
    head = contract()
    add(head)
    result = enums(head)
    assert result.returncode == 1, result.stderr
    assert "ExampleStatus" in result.stdout and "PAUSED" in result.stdout


def test_enum_value_on_both_sides_passes(contract):
    base, head = contract("base"), contract()
    add_enum_openapi(head)
    add_enum_graphql(head)
    for result in (enums(head), breaking(base, head)):
        assert result.returncode == 0, result.stdout + result.stderr


def test_renamed_enum_fails_unless_listed(contract, tmp_path):
    head = contract()
    path = head / SDL
    path.write_text(path.read_text().replace("ExampleStatus", "OtherStatus"))
    result = enums(head)
    assert result.returncode == 1, result.stderr
    assert "ExampleStatus" in result.stdout and "OtherStatus" in result.stdout

    config = tmp_path / "allow.yaml"
    config.write_text("openapi_only:\n  ExampleStatus: test\ngraphql_only:\n  OtherStatus: test\n")
    assert enums(head, config).returncode == 0


def test_invalid_openapi_fails(contract):
    head = contract()
    edit_spec(head, lambda s: s["info"].pop("title"))
    assert validate(head).returncode == 1


def test_invalid_graphql_fails(contract):
    head = contract()
    (head / SDL).write_text("type Query { broken: Missing }\n")
    assert validate(head).returncode == 1


def test_inline_enum_fails_lint(contract):
    head = contract()
    edit_spec(
        head,
        lambda s: schema(s, "Receipt")["properties"].update(
            kind={"type": "string", "enum": ["A", "B"]}
        ),
    )
    result = lint(head)
    assert result.returncode == 1 and "named-enum" in result.stdout, result.stdout


def test_missing_operation_id_fails_lint(contract):
    head = contract()
    edit_spec(head, lambda s: s["paths"]["/v1/examples/{exampleId}/status"]["post"].pop("operationId"))
    result = lint(head)
    assert result.returncode == 1 and "operationId" in result.stdout, result.stdout


def test_replacing_the_placeholder_skips_breaking(contract):
    base, head = contract("base"), contract()

    def real(spec):
        spec["info"]["version"] = "1.0.0"
        del schema(spec, "ExampleStatusChanged")["properties"]["note"]

    edit_spec(head, real)
    result = breaking(base, head)
    assert result.returncode == 0 and "skipped" in result.stdout, result.stdout + result.stderr


def test_base_without_spec_is_skipped(contract, tmp_path):
    (tmp_path / "empty").mkdir()
    result = breaking(tmp_path / "empty", contract())
    assert result.returncode == 0 and "skipped" in result.stdout, result.stdout + result.stderr


def test_head_without_spec_fails(contract, tmp_path):
    (tmp_path / "empty").mkdir()
    assert breaking(contract("base"), tmp_path / "empty").returncode == 1


def git(repo, *args):
    result = run("git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args, cwd=repo)
    assert result.returncode == 0, result.stderr


def test_git_base_is_the_latest_release_tag_else_main(contract):
    repo = contract("repo")
    shutil.copytree(CI, repo / "ci", ignore=shutil.ignore_patterns("node_modules", ".venv", "tests"))
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    edit_spec(repo, remove_property("ExampleStatusChanged", "note"))

    against_main = run("bash", repo / "ci/breaking.sh", cwd=repo)
    assert against_main.returncode == 1, against_main.stdout + against_main.stderr
    assert "origin/main" in against_main.stdout

    git(repo, "commit", "-qam", "released without note")
    git(repo, "tag", "v0.2.0")
    against_tag = run("bash", repo / "ci/breaking.sh", cwd=repo)
    assert against_tag.returncode == 0, against_tag.stdout + against_tag.stderr
    assert "v0.2.0" in against_tag.stdout


def test_pull_request_is_compared_with_its_target_branch(contract, monkeypatch):
    """main may have no spec yet while pull requests go to a release branch."""
    repo = contract("repo")
    shutil.copytree(CI, repo / "ci", ignore=shutil.ignore_patterns("node_modules", ".venv", "tests"))
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "ci")
    git(repo, "commit", "-qm", "no spec yet")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "spec")
    git(repo, "update-ref", "refs/remotes/origin/release/1.0.0", "HEAD")
    edit_spec(repo, remove_property("ExampleStatusChanged", "note"))

    monkeypatch.setenv("BASE_BRANCH", "release/1.0.0")
    result = run("bash", repo / "ci/breaking.sh", cwd=repo)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "origin/release/1.0.0" in result.stdout
