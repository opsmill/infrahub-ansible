# Copyright (c) 2026 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Unit tests for a node task that has a generic as ``kind`` and the ``id`` of a node.

The response for a generic has only the fields of the generic, while the SDK builds
the node with the schema of its concrete kind. An update built from that response can
remove the peer of a relationship that only the concrete kind has, so the module reads
the node again through its concrete kind before it writes. The first response still
decides ``changed``, the diff and the task result.

Only the HTTP transport is replaced: the queries and mutations are the ones the SDK sends.
"""

from __future__ import annotations

import hashlib
import json

import httpx
import pytest
from ansible_collections.opsmill.infrahub.plugins.module_utils.node import NodeModule
from graphql import OperationType, parse, value_from_ast_untyped
from infrahub_sdk.schema import GenericSchema, NodeSchema
from infrahub_sdk.schema.main import BranchSchema

BRANCH = "test-branch"
ENDPOINT = "TestingEndpoint"
PORT = "TestingPort"
SITE = "TestingSite"
CONTRACT = "TestingContract"
NODE_ID = "18f65e91-0000-4000-8000-000000000001"
SITE_ID = "18f65e91-0000-4000-8000-000000000002"

NAME = {"name": "name", "kind": "Text", "unique": True}
DESCRIPTION = {"name": "description", "kind": "Text", "optional": True}
FILE_ATTRIBUTES = [{"name": name, "kind": "Text", "read_only": True} for name in ("file_name", "checksum")]

SCHEMA = [
    GenericSchema(name="Endpoint", namespace="Testing", attributes=[NAME, DESCRIPTION]),
    NodeSchema(
        name="Port",
        namespace="Testing",
        inherit_from=[ENDPOINT],
        attributes=[NAME, DESCRIPTION],
        relationships=[{"name": "site", "peer": SITE, "cardinality": "one", "optional": True}],
    ),
    NodeSchema(name="Site", namespace="Testing", attributes=[NAME]),
    NodeSchema(
        name="Contract",
        namespace="Testing",
        inherit_from=["CoreFileObject"],
        attributes=[NAME, DESCRIPTION, *FILE_ATTRIBUTES],
    ),
]


def _node(typename: str, **fields) -> dict:
    return {
        "id": NODE_ID,
        "hfid": None,
        "display_label": "node-1",
        "__typename": typename,
        "name": {"value": "node-1"},
        "description": {"value": "first"},
        **fields,
    }


SITE_NODE = {"id": SITE_ID, "hfid": None, "display_label": "s1", "__typename": SITE, "name": {"value": "s1"}}


class FakeInfrahub:
    """Answers GraphQL requests from ``nodes`` and records what was read and written."""

    def __init__(self):
        self.nodes = {ENDPOINT: _node(PORT), PORT: _node(PORT, site={"node": SITE_NODE})}
        self.reads = []
        self.mutations = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"/graphql/{BRANCH}"
        [operation] = parse(json.loads(request.content)["query"]).definitions
        [field] = operation.selection_set.selections
        name = field.name.value
        if operation.operation is OperationType.MUTATION:
            self.mutations[name] = value_from_ast_untyped(field.arguments[0].value)
            return httpx.Response(200, json={"data": {name: {"ok": True, "object": {"id": NODE_ID}}}})
        self.reads.append(name)
        edges = [{"node": self.nodes[name]}] if name in self.nodes else []
        return httpx.Response(200, json={"data": {name: {"count": len(edges), "edges": edges}}})


@pytest.fixture
def server(httpx_mock) -> FakeInfrahub:
    fake = FakeInfrahub()
    httpx_mock.add_callback(fake, method="POST", is_reusable=True, is_optional=True)
    return fake


@pytest.fixture
def run_task(mocker):
    """Run a node task, and return the arguments of ``exit_json`` or ``fail_json``."""

    def run(kind: str, *, state: str = "present", check_mode: bool = False, data: dict | None = None, **params) -> dict:
        module = mocker.Mock(check_mode=check_mode)
        module.fail_json.side_effect = SystemExit
        module.params = {
            "api_endpoint": "http://mock",
            "token": "test-token",
            "validate_certs": True,
            "timeout": 10,
            "branch": BRANCH,
            "state": state,
            "kind": kind,
            "data": data or {"id": NODE_ID, "description": "second"},
            **params,
        }
        node_module = NodeModule(module=module)
        nodes = {schema.kind: schema for schema in (item.convert_api() for item in SCHEMA)}
        node_module.wrapper.client.schema.cache[BRANCH] = BranchSchema(hash="test", nodes=nodes)
        try:
            node_module.run()
        except SystemExit:
            return module.fail_json.call_args.kwargs
        return module.exit_json.call_args.kwargs

    return run


def test_update_through_generic_does_not_remove_peer(server, run_task):
    """The mutation has the changed description, and does not have the site of the port."""
    result = run_task(ENDPOINT)

    assert result["changed"] is True
    [sent] = server.mutations.values()
    assert sent["description"] == {"value": "second"}
    assert "site" not in sent


def test_update_through_generic_reads_node_through_concrete_kind(server, run_task):
    run_task(ENDPOINT)

    assert server.reads == [ENDPOINT, PORT]
    assert list(server.mutations) == ["TestingPortUpdate"]


def test_update_through_concrete_kind_sends_no_additional_request(server, run_task):
    run_task(PORT)

    assert server.reads == [PORT]
    assert list(server.mutations) == ["TestingPortUpdate"]


@pytest.mark.parametrize("check_mode", [False, True])
def test_task_result_has_the_fields_of_the_generic(server, run_task, check_mode):
    result = run_task(ENDPOINT, check_mode=check_mode)

    assert result == {
        "changed": True,
        "msg": f"{ENDPOINT} {NODE_ID} updated",
        "diff": {"before": {"description": {"value": "first"}}, "after": {"description": {"value": "second"}}},
        ENDPOINT: server.nodes[ENDPOINT],
    }


def test_check_mode_through_generic_reads_node_once(server, run_task):
    run_task(ENDPOINT, check_mode=True)

    assert server.reads == [ENDPOINT]
    assert server.mutations == {}


def test_unchanged_node_through_generic_is_read_once(server, run_task):
    result = run_task(ENDPOINT, data={"id": NODE_ID, "description": "first"})

    assert result["changed"] is False
    assert server.reads == [ENDPOINT]
    assert server.mutations == {}


def test_absent_through_generic_reads_node_once(server, run_task):
    result = run_task(ENDPOINT, state="absent")

    assert result["changed"] is True
    assert server.reads == [ENDPOINT]
    assert server.mutations == {"TestingPortDelete": {"id": NODE_ID}}


def test_node_deleted_between_the_two_reads_fails_the_task(server, run_task):
    del server.nodes[PORT]

    result = run_task(ENDPOINT)

    assert result == {"changed": False, "msg": f"{PORT} {NODE_ID} no longer exists"}
    assert server.mutations == {}


def test_file_path_with_generic_is_refused_before_any_request(server, run_task, tmp_path):
    result = run_task(ENDPOINT, file_path=str(tmp_path))

    assert "is not a CoreFileObject" in result["msg"]
    assert server.reads == []


def test_file_path_with_concrete_kind_sends_no_additional_request(server, run_task, tmp_path):
    file = tmp_path / "contract.pdf"
    file.write_bytes(b"content")
    checksum = hashlib.sha1(b"content", usedforsecurity=False).hexdigest()
    server.nodes[CONTRACT] = _node(CONTRACT, file_name={"value": file.name}, checksum={"value": checksum})

    result = run_task(CONTRACT, file_path=str(file))

    assert result["changed"] is True
    assert server.reads == [CONTRACT]
    assert list(server.mutations) == ["TestingContractUpdate"]
