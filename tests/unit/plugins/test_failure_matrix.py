"""Failure matrix: the message an operator reads when a call to Infrahub fails.

The rows to check are in specs/004-wrapper-error-mode/contracts/failure-messages.md. This module holds the
harness the matrix tests use:

- `failure`: a fixture, parametrized over the five failure types, that makes every HTTP request to the mock
  Infrahub fail that way and tells the test which SDK error the failure produces;
- `captured_display`: a fixture that records every line Ansible's `Display` prints;
- `assert_reported_once`: checks that the cause appears exactly once and that the token appears nowhere.

The matrix tests check the lookup plugin, the action plugins, the inventory plugin and the `node` and `branch`
modules against those rows, including the absence rows and the answers of the artifact storage endpoint. The
self-tests pin the SDK error type of each failure and the helper's counting rule.
"""

from __future__ import annotations

import json
import os
import re
import sys
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock, patch

import httpx
import pytest
from ansible.errors import AnsibleError, AnsibleLookupError
from ansible.inventory.data import InventoryData
from ansible.parsing.dataloader import DataLoader
from ansible.plugins.loader import inventory_loader
from ansible_collections.opsmill.infrahub.plugins.action import artifact_fetch as artifact_fetch_action
from ansible_collections.opsmill.infrahub.plugins.action import artifact_generate as artifact_generate_action
from ansible_collections.opsmill.infrahub.plugins.action import object_file_fetch as object_file_fetch_action
from ansible_collections.opsmill.infrahub.plugins.action import query_graphql as query_graphql_action
from ansible_collections.opsmill.infrahub.plugins.lookup.lookup import LookupModule
from ansible_collections.opsmill.infrahub.plugins.module_utils import infrahub_utils as iu
from ansible_collections.opsmill.infrahub.plugins.module_utils.branch import BranchModule
from ansible_collections.opsmill.infrahub.plugins.module_utils.exception import QueryExecutionError, describe_error
from ansible_collections.opsmill.infrahub.plugins.module_utils.node import NodeModule
from ansible_collections.opsmill.infrahub.plugins.module_utils.schema import SchemaModule
from infrahub_sdk import Config, InfrahubClientSync
from infrahub_sdk.exceptions import (
    AuthenticationError,
    BranchNotFoundError,
    GraphQLError,
    NodeNotFoundError,
    SchemaNotFoundError,
    ServerNotReachableError,
    ServerNotResponsiveError,
)
from infrahub_sdk.schema import NodeSchema
from infrahub_sdk.schema.main import BranchSchema

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from types import ModuleType

ADDRESS = "http://infrahub.failure-matrix.test"
# A fake token. The matrix tests check that it appears nowhere in a message or the output.
FAKE_TOKEN = "fm-token-5c0ffee5-do-not-print"
DISPLAY_METHODS = ("display", "warning", "error", "deprecated", "verbose", "v", "vv", "vvv", "vvvv", "vvvvv", "debug")


@dataclass(frozen=True)
class FailureCase:
    """One way a call to Infrahub fails, and the SDK error type the call raises because of it."""

    name: str
    install: Callable[[object], None]
    error_type: type[BaseException]


def _install_unreachable(httpx_mock) -> None:
    httpx_mock.add_exception(httpx.ConnectError("connection refused"), is_reusable=True, is_optional=True)


def _install_timeout(httpx_mock) -> None:
    httpx_mock.add_exception(httpx.ReadTimeout("read timed out"), is_reusable=True, is_optional=True)


def _install_status(status_code: int) -> Callable[[object], None]:
    def install(httpx_mock) -> None:
        httpx_mock.add_response(
            status_code=status_code,
            json={"errors": [{"message": f"request refused with status {status_code}"}]},
            is_reusable=True,
            is_optional=True,
        )

    return install


def _install_graphql_errors(httpx_mock) -> None:
    httpx_mock.add_response(
        json={"data": None, "errors": [{"message": "Cannot query field 'nope' on type 'Query'."}]},
        is_reusable=True,
        is_optional=True,
    )


FAILURE_CASES = [
    FailureCase("unreachable", _install_unreachable, ServerNotReachableError),
    FailureCase("timeout", _install_timeout, ServerNotResponsiveError),
    FailureCase("http_401", _install_status(401), AuthenticationError),
    FailureCase("http_403", _install_status(403), AuthenticationError),
    FailureCase("graphql_errors", _install_graphql_errors, GraphQLError),
]


@pytest.fixture(params=FAILURE_CASES, ids=lambda case: case.name)
def failure(request, httpx_mock) -> FailureCase:
    """Make every request to the mock Infrahub fail in one of the five ways."""
    case: FailureCase = request.param
    case.install(httpx_mock)
    return case


@dataclass
class CapturedDisplay:
    """Every line printed through Ansible's `Display`, in order, with the method that printed it."""

    lines: list[tuple[str, str]] = field(default_factory=list)

    @property
    def output(self) -> str:
        return "\n".join(line[1] for line in self.lines)


@pytest.fixture
def captured_display() -> Iterator[CapturedDisplay]:
    """Record what Ansible's `Display` prints, at every level, instead of printing it."""
    captured = CapturedDisplay()

    def recorder(method: str) -> Callable[..., None]:
        def record(_self, msg: object = "", *args: object, **kwargs: object) -> None:
            captured.lines.append((method, str(msg)))

        return record

    patches = [patch(f"ansible.utils.display.Display.{name}", recorder(name)) for name in DISPLAY_METHODS]
    for active in patches:
        active.start()
    try:
        yield captured
    finally:
        for active in reversed(patches):
            active.stop()


def make_client(timeout: int = 1) -> InfrahubClientSync:
    """A synchronous SDK client pointed at the mock Infrahub, using the fake token."""
    return InfrahubClientSync(config=Config(address=ADDRESS, api_token=FAKE_TOKEN, timeout=timeout))


def assert_reported_once(message: str, captured_output: str | list[str], cause: str) -> None:
    """Check that the operator reads the cause exactly once and never reads the token.

    Counting rule: `cause` (usually `describe_error(exc)`) must occur exactly once in the text formed by
    `message` (the failure message of the task or inventory run) and `captured_output` (everything
    `Display` printed). `FAKE_TOKEN` must occur in neither.
    """
    output = captured_output if isinstance(captured_output, str) else "\n".join(captured_output)
    combined = f"{message}\n{output}"
    occurrences = combined.count(cause)
    assert occurrences == 1, f"expected the cause once, found it {occurrences} times: {cause!r}\n---\n{combined}"
    assert FAKE_TOKEN not in combined, "the API token appears in the message or the output"


# Self-tests of the harness.


def test_failure_raises_expected_sdk_error(failure):
    """Each failure fixture produces the SDK error type it declares."""
    with pytest.raises(failure.error_type) as excinfo:
        make_client().execute_graphql(query="query { nope }")
    assert describe_error(excinfo.value).startswith(f"{failure.error_type.__name__}: ")
    assert FAKE_TOKEN not in str(excinfo.value)


def test_captured_display_records_every_level(captured_display):
    from ansible.utils.display import Display

    display = Display()
    display.warning("warned")
    display.vvv("verbose detail")
    display.error("failed")
    assert [line[0] for line in captured_display.lines] == ["warning", "vvv", "error"]
    assert "verbose detail" in captured_display.output


def test_assert_reported_once_accepts_one_occurrence():
    assert_reported_once("Task failed: GraphQLError: boom", ["unrelated line"], "GraphQLError: boom")


@pytest.mark.parametrize(
    ("message", "output"),
    [
        ("Task failed", []),
        ("Task failed: GraphQLError: boom", ["GraphQLError: boom"]),
        ("Task failed: GraphQLError: boom", [f"token={FAKE_TOKEN}"]),
    ],
    ids=["cause_missing", "cause_twice", "token_leaked"],
)
def test_assert_reported_once_rejects(message, output):
    with pytest.raises(AssertionError):
        assert_reported_once(message, output, "GraphQLError: boom")


# Matrix: the lookup plugin and the action plugins.
#
# Each plugin runs against the mock Infrahub with the real client wrapper. The actions get their address and token
# from the task arguments, so only `ActionBase.run` is patched. The node kinds the actions read are put in the SDK's
# schema cache first, so that the first request is the GraphQL query: the failure then reaches the plugin as the SDK
# error the `failure` fixture declares, and not as an error of the schema download.

TARGET_ID = "target-1"
ARTIFACT_NAME = "startup-config"
ARTIFACT_ID = "artifact-1"
DEFINITION_ID = "definition-1"
STORAGE_ID = "storage-1"
STORAGE_URL = f"{ADDRESS}/api/storage/object/{STORAGE_ID}"
FILE_KIND = "NetworkCircuitContract"
FILE_NODE_ID = "file-node-1"
GRAPHQL_URL = re.compile(rf"^{re.escape(ADDRESS)}/graphql.*")

CACHED_SCHEMAS = [
    {
        "name": "Artifact",
        "namespace": "Core",
        "attributes": [
            {"name": "name", "kind": "Text"},
            {"name": "storage_id", "kind": "Text", "optional": True},
            {"name": "content_type", "kind": "Text"},
        ],
        "relationships": [
            {"name": "object", "peer": "CoreArtifactTarget", "cardinality": "one", "optional": False},
            {"name": "definition", "peer": "CoreArtifactDefinition", "cardinality": "one", "optional": False},
        ],
    },
    {"name": "ArtifactTarget", "namespace": "Core", "attributes": [{"name": "name", "kind": "Text"}]},
    {"name": "ArtifactDefinition", "namespace": "Core", "attributes": [{"name": "name", "kind": "Text"}]},
    {
        "name": "CircuitContract",
        "namespace": "Network",
        "inherit_from": ["CoreFileObject"],
        "attributes": [
            {"name": "file_name", "kind": "Text"},
            {"name": "file_type", "kind": "Text"},
        ],
    },
]


def _seeded_wrapper(**kwargs: object) -> iu.InfrahubclientWrapper:
    """The real client wrapper, with the node kinds the actions read already in the SDK's schema cache."""
    wrapper = iu.InfrahubclientWrapper(**kwargs)
    nodes = {}
    for schema in CACHED_SCHEMAS:
        api_schema = NodeSchema(**schema).convert_api()
        nodes[api_schema.kind] = api_schema
    wrapper.client.schema.cache["main"] = BranchSchema(hash="failure-matrix", nodes=nodes)
    return wrapper


def _run_action(module: ModuleType, args: dict[str, Any]) -> dict[str, Any]:
    """Run an action plugin's `ActionModule.run` against the mock Infrahub, as a task with these arguments."""
    task = MagicMock()
    task.args = {"api_endpoint": ADDRESS, "token": FAKE_TOKEN, "timeout": 1, "branch": "main", **args}
    action = module.ActionModule.__new__(module.ActionModule)
    action._task = task
    action._connection = MagicMock()
    action._play_context = MagicMock()
    action._loader = MagicMock()
    action._templar = MagicMock()
    action._shared_loader_obj = MagicMock()
    with (
        patch("ansible.plugins.action.ActionBase.run", return_value={}),
        patch.object(module, "InfrahubclientWrapper", _seeded_wrapper),
    ):
        return action.run()


def _sdk_cause(error: BaseException) -> BaseException:
    """The first error in the `__cause__` chain that the SDK or httpx raised."""
    cause: BaseException | None = error
    while cause is not None and type(cause) in {AnsibleError, QueryExecutionError}:
        cause = cause.__cause__
    assert cause is not None, f"no SDK error is chained to {error!r}"
    return cause


def _artifact_response(edges: list[dict[str, Any]]) -> dict[str, Any]:
    return {"data": {"CoreArtifact": {"count": len(edges), "edges": edges}}}


def _artifact_edge(content_type: str) -> dict[str, Any]:
    return {
        "node": {
            "id": ARTIFACT_ID,
            "__typename": "CoreArtifact",
            "display_label": ARTIFACT_NAME,
            "hfid": None,
            "name": {"value": ARTIFACT_NAME},
            "storage_id": {"value": STORAGE_ID},
            "content_type": {"value": content_type},
            "object": {"node": {"id": TARGET_ID, "__typename": "CoreArtifactTarget", "display_label": "target"}},
            "definition": {
                "node": {"id": DEFINITION_ID, "__typename": "CoreArtifactDefinition", "display_label": "definition"}
            },
        }
    }


ARTIFACT_BY_NAME = {"artifact_name": ARTIFACT_NAME, "target_id": TARGET_ID}
ARTIFACT_NOT_FOUND = f"Unable to find '{ARTIFACT_NAME}' for '{TARGET_ID}'."


def test_lookup_failure_names_the_cause(failure, captured_display):
    with pytest.raises(AnsibleError) as excinfo:
        LookupModule().run(terms=[], query="query { nope }", api_endpoint=ADDRESS, token=FAKE_TOKEN, timeout=1)

    cause = describe_error(_sdk_cause(excinfo.value))
    assert isinstance(_sdk_cause(excinfo.value), failure.error_type)
    assert str(excinfo.value) == f"Failed to execute the GraphQL query: {cause}"
    assert "-vvv" not in str(excinfo.value)
    assert_reported_once(str(excinfo.value), captured_display.output, cause)


def test_lookup_wrapper_error_is_named(captured_display):
    """An error outside the query processor, here from the wrapper constructor, is named with its type."""
    with (
        patch.object(iu.InfrahubclientWrapper, "__init__", side_effect=ValueError("bad wrapper argument")),
        pytest.raises(AnsibleError) as excinfo,
    ):
        LookupModule().run(terms=[], query="query { nope }", api_endpoint=ADDRESS, token=FAKE_TOKEN, timeout=1)

    assert str(excinfo.value) == "ValueError: bad wrapper argument"
    assert_reported_once(str(excinfo.value), captured_display.output, "ValueError: bad wrapper argument")


def test_invalid_connection_option_is_named_once_in_action():
    with pytest.raises(AnsibleError) as error:
        _run_action(artifact_fetch_action, {"validate_certs": "maybe", "artifact_id": "unused"})

    assert str(error.value) == "ConnectionOptionsError: validate_certs must be a boolean"


def test_invalid_connection_option_is_named_once_in_lookup():
    with pytest.raises(AnsibleLookupError) as error:
        LookupModule().run(
            terms=[], query="query { nope }", api_endpoint=ADDRESS, token=FAKE_TOKEN, validate_certs="maybe"
        )

    assert str(error.value) == "ConnectionOptionsError: validate_certs must be a boolean"


def test_query_graphql_failure_names_the_cause(failure, captured_display):
    with pytest.raises(AnsibleError) as excinfo:
        _run_action(query_graphql_action, {"query": "query { nope }"})

    cause = describe_error(_sdk_cause(excinfo.value))
    assert isinstance(_sdk_cause(excinfo.value), failure.error_type)
    assert str(excinfo.value) == f"Failed to execute the GraphQL query: {cause}"
    assert "-vvv" not in str(excinfo.value)
    assert_reported_once(str(excinfo.value), captured_display.output, cause)


def test_query_graphql_wrapper_error_is_named(captured_display):
    """An error outside the query processor, here from the wrapper constructor, is named with its type."""
    with (
        patch.object(iu.InfrahubclientWrapper, "__init__", side_effect=ValueError("bad wrapper argument")),
        pytest.raises(AnsibleError) as excinfo,
    ):
        _run_action(query_graphql_action, {"query": "query { nope }"})

    assert str(excinfo.value) == "ValueError: bad wrapper argument"
    assert_reported_once(str(excinfo.value), captured_display.output, "ValueError: bad wrapper argument")


@pytest.mark.parametrize("module", [query_graphql_action, object_file_fetch_action], ids=["query", "object_file"])
def test_plain_exception_from_wrapper_keeps_its_type(module, captured_display):
    args = (
        {"query": "query { nope }"} if module is query_graphql_action else {"kind": FILE_KIND, "node_id": FILE_NODE_ID}
    )
    with (
        patch.object(iu.InfrahubclientWrapper, "__init__", side_effect=Exception("wrapper failed")),
        pytest.raises(AnsibleError) as excinfo,
    ):
        _run_action(module, args)
    assert str(excinfo.value) == "Exception: wrapper failed"
    assert_reported_once(str(excinfo.value), captured_display.output, "Exception: wrapper failed")


def test_artifact_fetch_failure_names_the_cause(failure, captured_display):
    with pytest.raises(AnsibleError) as excinfo:
        _run_action(artifact_fetch_action, ARTIFACT_BY_NAME)

    cause = describe_error(_sdk_cause(excinfo.value))
    assert isinstance(_sdk_cause(excinfo.value), failure.error_type)
    assert str(excinfo.value) == cause
    assert "Unable to find" not in str(excinfo.value)
    assert_reported_once(str(excinfo.value), captured_display.output, cause)


def test_artifact_fetch_absence_keeps_the_not_found_message(httpx_mock, captured_display):
    httpx_mock.add_response(url=GRAPHQL_URL, json=_artifact_response([]))

    result = _run_action(artifact_fetch_action, ARTIFACT_BY_NAME)

    assert result == {"failed": True, "msg": ARTIFACT_NOT_FOUND}
    assert_reported_once(result["msg"], captured_display.output, ARTIFACT_NOT_FOUND)


@pytest.mark.parametrize(
    "error",
    [BranchNotFoundError(identifier="missing"), SchemaNotFoundError(identifier="UnknownKind")],
    ids=["missing_branch", "unknown_kind"],
)
@pytest.mark.parametrize(
    "module,args",
    [
        (artifact_fetch_action, ARTIFACT_BY_NAME),
        (object_file_fetch_action, {"kind": FILE_KIND, "node_id": FILE_NODE_ID}),
    ],
    ids=["artifact", "object_file"],
)
def test_fetch_configuration_absence_names_error_type(module, args, error, captured_display):
    with (
        patch.object(iu.InfrahubclientWrapper, "fetch_single_node", side_effect=error),
        pytest.raises(AnsibleError) as excinfo,
    ):
        _run_action(module, args)
    assert str(excinfo.value) == describe_error(error)
    assert_reported_once(str(excinfo.value), captured_display.output, describe_error(error))


def test_artifact_generate_failure_names_the_cause(failure, captured_display):
    with pytest.raises(AnsibleError) as excinfo:
        _run_action(artifact_generate_action, ARTIFACT_BY_NAME)

    cause = describe_error(_sdk_cause(excinfo.value))
    assert isinstance(_sdk_cause(excinfo.value), failure.error_type)
    assert str(excinfo.value) == cause
    assert "No artifact found" not in str(excinfo.value)
    assert_reported_once(str(excinfo.value), captured_display.output, cause)


def test_artifact_generate_absence_keeps_the_not_found_message(httpx_mock, captured_display):
    httpx_mock.add_response(url=GRAPHQL_URL, json=_artifact_response([]))

    result = _run_action(artifact_generate_action, ARTIFACT_BY_NAME)

    assert result["failed"] is True
    assert result["msg"].startswith(f"No artifact found for target '{TARGET_ID}' with filters: ")
    assert_reported_once(result["msg"], captured_display.output, result["msg"])


def test_artifact_generate_request_failure_names_the_cause(httpx_mock, captured_display):
    httpx_mock.add_response(url=GRAPHQL_URL, json=_artifact_response([_artifact_edge("text/plain")]))
    httpx_mock.add_response(url=f"{ADDRESS}/api/artifact/generate/{DEFINITION_ID}?branch=main", status_code=500)

    result = _run_action(artifact_generate_action, ARTIFACT_BY_NAME)

    prefix = f"Failed to trigger artifact regeneration for definition '{DEFINITION_ID}': "
    assert result["failed"] is True
    assert result["msg"].startswith(f"{prefix}HTTPStatusError: ")
    assert "500 Internal Server Error" in result["msg"]
    assert_reported_once(result["msg"], captured_display.output, result["msg"].removeprefix(prefix))


def test_object_file_fetch_failure_names_the_cause(failure, captured_display):
    with pytest.raises(AnsibleError) as excinfo:
        _run_action(object_file_fetch_action, {"kind": FILE_KIND, "node_id": FILE_NODE_ID})

    cause = describe_error(_sdk_cause(excinfo.value))
    assert isinstance(_sdk_cause(excinfo.value), failure.error_type)
    assert str(excinfo.value) == cause
    assert "-vvv" not in str(excinfo.value)
    assert_reported_once(str(excinfo.value), captured_display.output, cause)


def test_object_file_fetch_absence_says_not_found(httpx_mock, captured_display):
    httpx_mock.add_response(url=GRAPHQL_URL, json={"data": {FILE_KIND: {"count": 0, "edges": []}}})

    with pytest.raises(AnsibleError) as excinfo:
        _run_action(object_file_fetch_action, {"kind": FILE_KIND, "node_id": FILE_NODE_ID})

    not_found = f"{FILE_KIND} node (id={FILE_NODE_ID}) not found"
    assert str(excinfo.value) == not_found
    assert_reported_once(str(excinfo.value), captured_display.output, not_found)


def test_object_file_fetch_download_404_does_not_call_node_missing(captured_display):
    node = MagicMock()
    missing_file = NodeNotFoundError(identifier={"id": [FILE_NODE_ID]}, node_type="CoreFileObject")
    node.download_file.side_effect = missing_file
    with (
        patch.object(iu.InfrahubclientWrapper, "fetch_single_node", return_value=node),
        pytest.raises(AnsibleError) as excinfo,
    ):
        _run_action(object_file_fetch_action, {"kind": FILE_KIND, "node_id": FILE_NODE_ID})
    assert str(excinfo.value) == describe_error(missing_file)
    assert "node (id=" not in str(excinfo.value)
    assert_reported_once(str(excinfo.value), captured_display.output, describe_error(missing_file))


# Matrix: what `artifact_fetch` returns for each answer of the storage endpoint (FR-007).


def test_artifact_fetch_parses_json_content(httpx_mock, captured_display):
    httpx_mock.add_response(url=GRAPHQL_URL, json=_artifact_response([_artifact_edge("application/json")]))
    httpx_mock.add_response(url=STORAGE_URL, json={"hostname": "edge-01"})

    result = _run_action(artifact_fetch_action, ARTIFACT_BY_NAME)

    assert result == {"json": {"hostname": "edge-01"}, "text": None}
    assert FAKE_TOKEN not in captured_display.output


def test_artifact_fetch_returns_text_content(httpx_mock, captured_display):
    httpx_mock.add_response(url=GRAPHQL_URL, json=_artifact_response([_artifact_edge("text/plain")]))
    httpx_mock.add_response(url=STORAGE_URL, text="hostname edge-01\n")

    result = _run_action(artifact_fetch_action, ARTIFACT_BY_NAME)

    assert result == {"json": None, "text": "hostname edge-01\n"}
    assert FAKE_TOKEN not in captured_display.output


@pytest.mark.parametrize(
    ("status_code", "error_type"),
    [(401, "AuthenticationError"), (403, "AuthenticationError"), (404, "HTTPStatusError")],
    ids=["http_401", "http_403", "http_404"],
)
@pytest.mark.parametrize("content_type", ["application/json", "text/plain"], ids=["json", "text"])
def test_artifact_fetch_storage_error_is_not_returned_as_content(
    httpx_mock, captured_display, status_code, error_type, content_type
):
    error_body = {"errors": [{"message": f"storage refused with status {status_code}"}]}
    httpx_mock.add_response(url=GRAPHQL_URL, json=_artifact_response([_artifact_edge(content_type)]))
    httpx_mock.add_response(url=STORAGE_URL, status_code=status_code, json=error_body)

    with pytest.raises(AnsibleError) as excinfo:
        _run_action(artifact_fetch_action, ARTIFACT_BY_NAME)

    cause = describe_error(_sdk_cause(excinfo.value))
    assert type(_sdk_cause(excinfo.value)).__name__ == error_type
    assert str(excinfo.value).startswith(f"{error_type}: ")
    assert str(excinfo.value) == cause
    assert_reported_once(str(excinfo.value), captured_display.output, cause)
    # The task fails: the error body never comes back as the artifact's `json` or `text`.
    assert json.dumps(error_body) not in str(excinfo.value)


# Matrix: the inventory plugin.
#
# `InventoryModule.parse()` runs against the mock Infrahub with the real client wrapper and the real processor. The
# wrapper is patched only to put the requested node kinds in the SDK's schema cache, so that the first request for a
# kind is its GraphQL query; `test_inventory_schema_lookup_failure_names_the_cause` leaves the cache empty to check the
# schema download instead.

DEVICE_KIND = "TestingDevice"
CIRCUIT_KIND = "TestingCircuit"
MISSING_KIND = "TestingMissing"
INVENTORY_SCHEMAS = [
    {"name": "Device", "namespace": "Testing", "attributes": [{"name": "name", "kind": "Text"}]},
    {"name": "Circuit", "namespace": "Testing", "attributes": [{"name": "name", "kind": "Text"}]},
]
SCHEMA_URL = re.compile(rf"^{re.escape(ADDRESS)}/api/schema.*")


def _inventory_schema_nodes() -> dict[str, Any]:
    nodes = {}
    for schema in INVENTORY_SCHEMAS:
        api_schema = NodeSchema(**schema).convert_api()
        nodes[api_schema.kind] = api_schema
    return nodes


def _inventory_seeded_wrapper(**kwargs: object) -> iu.InfrahubclientWrapper:
    """The real client wrapper, with the inventory's node kinds already in the SDK's schema cache."""
    wrapper = iu.InfrahubclientWrapper(**kwargs)
    wrapper.client.schema.cache["main"] = BranchSchema(hash="failure-matrix", nodes=_inventory_schema_nodes())
    return wrapper


def _inventory_config(tmp_path, kinds: list[str]) -> str:
    lines = ["plugin: opsmill.infrahub.inventory", "timeout: 1", "nodes:"]
    for kind in kinds:
        lines += [f"  {kind}:", "    include:", "      - name"]
    path = tmp_path / "infrahub.yml"
    path.write_text("\n".join(lines) + "\n")
    return str(path)


def _run_inventory(tmp_path, kinds: list[str], seed_schemas: bool = True) -> InventoryData:
    """Run `InventoryModule.parse()` for these kinds against the mock Infrahub."""
    # `tests/unit/plugins/conftest.py` makes the plugin loadable.
    plugin = inventory_loader.get("opsmill.infrahub.inventory")
    plugin_module = sys.modules[type(plugin).__module__]
    env = {"INFRAHUB_ADDRESS": ADDRESS, "INFRAHUB_API_TOKEN": FAKE_TOKEN}
    wrapper = _inventory_seeded_wrapper if seed_schemas else iu.InfrahubclientWrapper
    with patch.dict(os.environ, env), patch.object(plugin_module, "InfrahubclientWrapper", wrapper):
        plugin.parse(InventoryData(), DataLoader(), _inventory_config(tmp_path, kinds), cache=False)
    return plugin.inventory


def _node_edge(kind: str, node_id: str, name: str) -> dict[str, Any]:
    return {
        "node": {
            "id": node_id,
            "__typename": kind,
            "display_label": name,
            "hfid": None,
            "name": {"value": name},
        }
    }


def _answer_queries(refused_kind: str) -> Callable[[httpx.Request], httpx.Response]:
    """Answer each kind's GraphQL query with one node, and refuse the query of `refused_kind` with a 403."""

    def answer(request: httpx.Request) -> httpx.Response:
        query = json.loads(request.content)["query"]
        if refused_kind in query:
            return httpx.Response(status_code=403, json={"errors": [{"message": "request refused with status 403"}]})
        kind = next(schema["namespace"] + schema["name"] for schema in INVENTORY_SCHEMAS if schema["name"] in query)
        node_id = f"{kind.lower()}-1"
        return httpx.Response(
            status_code=200, json={"data": {kind: {"count": 1, "edges": [_node_edge(kind, node_id, node_id)]}}}
        )

    return answer


def _warnings(captured: CapturedDisplay) -> list[str]:
    return [text for method, text in captured.lines if method == "warning"]


def test_inventory_one_failed_kind_keeps_the_other_hosts(tmp_path, httpx_mock, captured_display):
    httpx_mock.add_callback(_answer_queries(refused_kind=CIRCUIT_KIND), url=GRAPHQL_URL, is_reusable=True)

    inventory = _run_inventory(tmp_path, [DEVICE_KIND, CIRCUIT_KIND])

    assert list(inventory.hosts) == ["testingdevice-1"]
    warnings = _warnings(captured_display)
    assert len(warnings) == 1, warnings
    prefix = f"Failed to fetch_nodes for kind '{CIRCUIT_KIND}': AuthenticationError: "
    assert warnings[0].startswith(prefix), warnings[0]
    cause = warnings[0].removeprefix(f"Failed to fetch_nodes for kind '{CIRCUIT_KIND}': ")
    assert "-vvv" not in warnings[0]
    # Every line, including those printed at -vvv and through `display.debug`, names the cause once.
    assert_reported_once("", captured_display.output, cause)


def test_inventory_every_failed_kind_fails_the_run(tmp_path, httpx_mock, captured_display):
    _install_status(403)(httpx_mock)

    with pytest.raises(AnsibleError) as excinfo:
        _run_inventory(tmp_path, [DEVICE_KIND, CIRCUIT_KIND])

    message = str(excinfo.value)
    match = re.fullmatch(
        rf"No nodes could be fetched\. Failures -- {CIRCUIT_KIND}: (?P<circuit>.+); {DEVICE_KIND}: (?P<device>.+)",
        message,
    )
    assert match, message
    assert match["circuit"] == match["device"]
    assert match["device"].startswith("AuthenticationError: ")
    # The run's message is the only place the cause appears: once per kind, and in no warning.
    assert f"{message}\n{captured_display.output}".count(match["device"]) == 2
    assert _warnings(captured_display) == []
    assert FAKE_TOKEN not in f"{message}\n{captured_display.output}"


def test_inventory_kind_without_schema_says_no_schema_found(tmp_path, httpx_mock, captured_display):
    # The kind is not in the cache, so the SDK downloads the schema once more; the server does not know it either.
    schema_root = {
        "main": "failure-matrix",
        "nodes": [node.model_dump(mode="json") for node in _inventory_schema_nodes().values()],
        "generics": [],
    }
    httpx_mock.add_response(url=SCHEMA_URL, json=schema_root, is_reusable=True)

    with pytest.raises(AnsibleError) as excinfo:
        _run_inventory(tmp_path, [MISSING_KIND])

    assert str(excinfo.value) == f"No nodes could be fetched. Failures -- {MISSING_KIND}: no schema found"
    assert _warnings(captured_display) == []


def test_inventory_missing_schema_warns_once_when_other_kind_succeeds(tmp_path, httpx_mock, captured_display):
    schema_root = {
        "main": "failure-matrix",
        "nodes": [node.model_dump(mode="json") for node in _inventory_schema_nodes().values()],
        "generics": [],
    }
    httpx_mock.add_response(url=SCHEMA_URL, json=schema_root, is_reusable=True)
    httpx_mock.add_response(
        url=GRAPHQL_URL,
        json={"data": {DEVICE_KIND: {"count": 1, "edges": [_node_edge(DEVICE_KIND, "device-1", "device-1")]}}},
        is_reusable=True,
    )

    inventory = _run_inventory(tmp_path, [MISSING_KIND, DEVICE_KIND])

    assert "device-1" in inventory.hosts
    assert _warnings(captured_display) == [f"No schema available for kind '{MISSING_KIND}', skipping it"]


def test_inventory_single_kind_failure_names_the_cause(tmp_path, failure, captured_display):
    with pytest.raises(AnsibleError) as excinfo:
        _run_inventory(tmp_path, [DEVICE_KIND])

    message = str(excinfo.value)
    prefix = f"No nodes could be fetched. Failures -- {DEVICE_KIND}: "
    assert message.startswith(f"{prefix}{failure.error_type.__name__}: "), message
    assert "-vvv" not in message
    assert_reported_once(message, captured_display.output, message.removeprefix(prefix))


# The schema download is the first request for a kind when the cache is empty. It fails differently from a GraphQL
# query: the SDK raises `httpx.HTTPStatusError` for 401 and 403, and reads a GraphQL error body as a schema without
# the kind, so the kind is reported as having no schema.
SCHEMA_LOOKUP_OUTCOMES = {
    "unreachable": "ServerNotReachableError: ",
    "timeout": "ServerNotResponsiveError: ",
    "http_401": "HTTPStatusError: Client error '401 Unauthorized'",
    "http_403": "HTTPStatusError: Client error '403 Forbidden'",
    "graphql_errors": "no schema found",
}


def test_inventory_schema_lookup_failure_names_the_cause(tmp_path, failure, captured_display):
    with pytest.raises(AnsibleError) as excinfo:
        _run_inventory(tmp_path, [DEVICE_KIND], seed_schemas=False)

    message = str(excinfo.value)
    prefix = f"No nodes could be fetched. Failures -- {DEVICE_KIND}: "
    assert message.startswith(f"{prefix}{SCHEMA_LOOKUP_OUTCOMES[failure.name]}"), message
    assert_reported_once(message, captured_display.output, message.removeprefix(prefix))


# Matrix: the `node`, `branch`, and `schema` modules (FR-005).
#
# The modules run with the real client wrapper against the mock Infrahub. `fail_json` and `exit_json` raise instead
# of ending the process, so the test reads what the module reports. `_record_errors` keeps the error a wrapper method
# lets through, so the expected message is built from the module's own template and that error's text: the text that
# the wrapper's old `Exception(exc)` carried too. The `node` messages add no type name; the `branch` lookup message
# is the exception, see `test_branch_lookup_failure_names_the_sdk_class`.

BRANCH_NAME = "feature-x"
NODE_KIND = "CoreArtifactTarget"
NODE_ID = "node-1"


class ModuleFailedError(Exception):
    """Raised by the patched `fail_json`, with the result the module passed to it."""

    def __init__(self, result: dict[str, Any]) -> None:
        super().__init__(result.get("msg"))
        self.result = result


class ModuleExitedError(Exception):
    """Raised by the patched `exit_json`, with the result the module passed to it."""

    def __init__(self, result: dict[str, Any]) -> None:
        super().__init__(result.get("msg"))
        self.result = result


def _ansible_module(state: str, **params: object) -> MagicMock:
    """A stand-in `AnsibleModule` for a task with these parameters, pointed at the mock Infrahub."""
    module = MagicMock()
    module.params = {
        "api_endpoint": ADDRESS,
        "token": FAKE_TOKEN,
        "timeout": 1,
        "validate_certs": True,
        "branch": "main",
        "state": state,
        **params,
    }
    module.check_mode = False

    def fail_json(**result: object) -> None:
        raise ModuleFailedError(result)

    def exit_json(**result: object) -> None:
        raise ModuleExitedError(result)

    module.fail_json.side_effect = fail_json
    module.exit_json.side_effect = exit_json
    return module


def _module_wrapper(seed_schemas: bool = True) -> iu.InfrahubclientWrapper:
    """The real client wrapper as a module builds it, with or without the node kinds in the SDK's schema cache."""
    kwargs: dict[str, Any] = {"api_endpoint": ADDRESS, "token": FAKE_TOKEN, "branch": "main", "timeout": 1}
    return _seeded_wrapper(**kwargs) if seed_schemas else iu.InfrahubclientWrapper(**kwargs)


@contextmanager
def _record_errors(method_name: str) -> Iterator[list[BaseException]]:
    """Keep every error that the wrapper method `method_name` raises, and let it through unchanged."""
    errors: list[BaseException] = []
    original = getattr(iu.InfrahubclientWrapper, method_name)

    def recording(self: iu.InfrahubclientWrapper, *args: object, **kwargs: object) -> object:
        try:
            return original(self, *args, **kwargs)
        except Exception as exc:
            errors.append(exc)
            raise

    with patch.object(iu.InfrahubclientWrapper, method_name, recording):
        yield errors


def _sdk_error(failure: FailureCase) -> BaseException:
    """The error the SDK raises for this failure, for a module call that is not driven over HTTP."""
    with pytest.raises(failure.error_type) as excinfo:
        make_client().execute_graphql(query="query { nope }")
    return excinfo.value


def _assert_module_message(message: str, expected: str, error: BaseException) -> None:
    """The message is the module's template with the error's text, and does not name the error type."""
    assert message == expected
    assert describe_error(error) not in message, "the module message names the error type"
    assert FAKE_TOKEN not in message


@pytest.mark.parametrize("action", ["load", "check", "export"])
def test_schema_module_failure_keeps_the_message(failure, action):
    """The schema module keeps its action-specific text and unchanged failure result."""
    error = _sdk_error(failure)
    module = _ansible_module("present", action=action, schemas=[{"name": "Device", "namespace": "Testing"}])
    wrapper = _module_wrapper()

    with patch.object(wrapper.client.schema, action, side_effect=error), pytest.raises(ModuleFailedError) as excinfo:
        SchemaModule(module=module, client=wrapper).run()

    _assert_module_message(excinfo.value.result["msg"], f"Failed to {action} schema: {error}", error)
    assert excinfo.value.result["changed"] is False


def test_node_lookup_failure_keeps_the_message(failure):
    data = {"id": NODE_ID}
    module = _ansible_module("present", kind=NODE_KIND, data=data, file_path=None, fetch_file=False)

    with _record_errors("fetch_single_node") as errors, pytest.raises(ModuleFailedError) as excinfo:
        NodeModule(module=module, client=_module_wrapper()).run()

    (error,) = errors
    assert isinstance(error, failure.error_type)
    expected = f"An error occurred while retrieving {NODE_KIND} {data} due to {error}"
    _assert_module_message(excinfo.value.result["msg"], expected, error)
    assert excinfo.value.result["changed"] is False


def test_node_file_name_lookup_failure_keeps_the_message(failure, tmp_path):
    file_path = tmp_path / "contract.pdf"
    file_path.write_bytes(b"%PDF-1.4")
    module = _ansible_module("present", kind=FILE_KIND, data={}, file_path=str(file_path), fetch_file=False)

    with _record_errors("fetch_single_node") as errors, pytest.raises(ModuleFailedError) as excinfo:
        NodeModule(module=module, client=_module_wrapper()).run()

    (error,) = errors
    assert isinstance(error, failure.error_type)
    expected = f"An error occurred while retrieving {FILE_KIND} by file_name 'contract.pdf' due to {error}"
    _assert_module_message(excinfo.value.result["msg"], expected, error)


# The schema lookup at the start of a `node` task is outside any error handler. The SDK error reaches Ansible with
# its own type and text. A GraphQL error body is read as a schema without the kind, which the module reports as
# a kind that does not exist.
NODE_SCHEMA_LOOKUP_ERRORS = {
    "unreachable": ServerNotReachableError,
    "timeout": ServerNotResponsiveError,
    "http_401": httpx.HTTPStatusError,
    "http_403": httpx.HTTPStatusError,
}


@pytest.mark.parametrize(
    "failure",
    [case for case in FAILURE_CASES if case.name in NODE_SCHEMA_LOOKUP_ERRORS],
    ids=lambda case: case.name,
    indirect=True,
)
def test_node_schema_lookup_failure_is_not_caught(failure):
    module = _ansible_module("present", kind=NODE_KIND, data={"id": NODE_ID}, file_path=None, fetch_file=False)

    expected_type = NODE_SCHEMA_LOOKUP_ERRORS[failure.name]
    with pytest.raises(expected_type) as excinfo:
        NodeModule(module=module, client=_module_wrapper(seed_schemas=False)).run()

    assert excinfo.value.__class__ is expected_type
    assert str(excinfo.value)
    assert FAKE_TOKEN not in str(excinfo.value)
    module.fail_json.assert_not_called()


@pytest.mark.parametrize(
    "failure",
    [case for case in FAILURE_CASES if case.name == "graphql_errors"],
    ids=lambda case: case.name,
    indirect=True,
)
def test_node_schema_lookup_graphql_errors_say_non_existing_kind(failure):
    module = _ansible_module("present", kind=NODE_KIND, data={"id": NODE_ID}, file_path=None, fetch_file=False)

    with pytest.raises(ModuleFailedError) as excinfo:
        NodeModule(module=module, client=_module_wrapper(seed_schemas=False)).run()

    assert excinfo.value.result["msg"] == f"Non-existing kind '{NODE_KIND}'"


# The file download (`fetch_file: true`) and the read after a create are outside any error handler too. Reaching them
# over HTTP needs a node lookup, a create or a download to succeed first, so the wrapper method raises the error the
# SDK raised for the failure instead. The module lets it through unchanged.


def test_node_file_download_failure_is_not_caught(failure):
    error = _sdk_error(failure)
    module = _ansible_module("present", kind=FILE_KIND, data={"id": FILE_NODE_ID}, file_path=None, fetch_file=True)
    wrapper = _module_wrapper()

    with (
        patch.object(wrapper, "fetch_single_node", return_value=MagicMock(id=FILE_NODE_ID)),
        patch.object(wrapper, "fetch_file_content", side_effect=error),
        patch.object(NodeModule, "_ensure_object_exists"),
        pytest.raises(failure.error_type) as excinfo,
    ):
        NodeModule(module=module, client=wrapper).run()

    assert excinfo.value is error
    module.fail_json.assert_not_called()


def test_node_read_after_create_failure_is_not_caught(failure):
    error = _sdk_error(failure)
    module = _ansible_module("present", kind=NODE_KIND, data={"id": NODE_ID}, file_path=None, fetch_file=False)
    wrapper = _module_wrapper()
    created = MagicMock(id=NODE_ID)
    created.get_raw_graphql_data.return_value = None

    def create(self: NodeModule, kind: str, data: dict[str, Any], file_path: str | None = None) -> None:
        self.infrahub_node = created

    with (
        patch.object(wrapper, "fetch_single_node", side_effect=[None, error]),
        patch.object(NodeModule, "_ensure_object_exists", create),
        pytest.raises(failure.error_type) as excinfo,
    ):
        NodeModule(module=module, client=wrapper).run()

    assert excinfo.value is error
    module.fail_json.assert_not_called()


def test_branch_lookup_failure_names_the_sdk_class(failure):
    module = _ansible_module("present", name=BRANCH_NAME, description="", sync_with_git=False)

    with _record_errors("fetch_branch") as errors, pytest.raises(ModuleFailedError) as excinfo:
        BranchModule(module=module, client=_module_wrapper()).run()

    (error,) = errors
    assert isinstance(error, failure.error_type)
    # Not unchanged: the `_get_branch` template prints `{exc.__class__}`. Before the change the wrapper handed it
    # `Exception`, so the message read "... due to <class 'Exception'> <text>"; it now prints the SDK class, for
    # example "<class 'infrahub_sdk.exceptions.base.ServerNotReachableError'>". The error's text is unchanged.
    expected = f"An error occurred while retrieving InfrahubBranch {BRANCH_NAME} due to {error.__class__} {error}"
    message = excinfo.value.result["msg"]
    assert message == expected
    assert str(error) in message
    assert FAKE_TOKEN not in message


MISSING_BRANCH_ANSWERS = {
    "empty_result": {"data": {"Branch": []}},
    "server_code": {
        "data": None,
        "errors": [
            {
                "message": f"Branch: {BRANCH_NAME} not found.",
                "extensions": {"code": "BRANCH_NOT_FOUND", "data": {"branch_name": BRANCH_NAME}},
            }
        ],
    },
}


@pytest.mark.parametrize("answer", list(MISSING_BRANCH_ANSWERS))
def test_branch_absent_on_missing_branch_is_unchanged(httpx_mock, answer):
    # One answer only: a delete request after the lookup would find no response and fail the test.
    httpx_mock.add_response(url=GRAPHQL_URL, json=MISSING_BRANCH_ANSWERS[answer])
    module = _ansible_module("absent", name=BRANCH_NAME, description="", sync_with_git=False)

    with _record_errors("fetch_branch") as errors, pytest.raises(ModuleExitedError) as excinfo:
        BranchModule(module=module, client=_module_wrapper()).run()

    assert [type(error) for error in errors] == [BranchNotFoundError]
    assert excinfo.value.result["changed"] is False
    assert excinfo.value.result["msg"] == f"InfrahubBranch {BRANCH_NAME} already absent"
    module.fail_json.assert_not_called()
