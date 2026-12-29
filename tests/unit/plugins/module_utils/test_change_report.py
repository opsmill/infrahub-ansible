# Copyright (c) 2026 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Unit tests for the change report of a mutation and how the node module uses it.

The locked SDK may not have ``report_changes`` yet, so the methods of a node are replaced
by functions with the signature of either SDK.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from ansible_collections.opsmill.infrahub.plugins.module_utils.infrahub_utils import InfrahubclientWrapper
from ansible_collections.opsmill.infrahub.plugins.module_utils.node import NodeModule
from infrahub_sdk import Config, InfrahubClientSync
from infrahub_sdk.exceptions import GraphQLError
from infrahub_sdk.node import InfrahubNodeSync
from infrahub_sdk.schema import NodeSchemaAPI

KIND = "TestingDevice"
AFFECTED = [{"id": "d1", "kind": KIND, "action": "UPDATED", "display_label": "d1", "hfid": ["d1"]}]


def _report(outcome="UPDATED", affected=None):
    nodes = AFFECTED if affected is None else affected
    return SimpleNamespace(
        outcome=SimpleNamespace(value=outcome), model_dump=lambda mode: {"outcome": outcome, "affected_nodes": nodes}
    )


# --- asking for the report --------------------------------------------------


def test_report_is_returned_when_sdk_and_server_have_it():
    calls = []

    def update(*, report_changes=False):
        calls.append(report_changes)
        return "report"

    assert InfrahubclientWrapper._mutate(update) == "report"
    assert calls == [True]


def test_older_sdk_is_called_without_the_argument():
    calls = []

    def save(allow_upsert=False):
        calls.append(allow_upsert)

    assert InfrahubclientWrapper._mutate(save, allow_upsert=True) is None
    assert calls == [True]


def test_older_server_gets_the_mutation_again_without_the_report():
    calls = []

    def delete(*, report_changes=False):
        calls.append(report_changes)
        if report_changes:
            raise GraphQLError(
                errors=[{"message": "Cannot query field 'affected_nodes' on type 'TestingDeviceDelete'."}]
            )

    assert InfrahubclientWrapper._mutate(delete) is None
    assert calls == [True, False]


def test_other_graphql_errors_are_raised_and_not_retried():
    calls = []

    def update(*, report_changes=False):
        calls.append(report_changes)
        raise GraphQLError(errors=[{"message": "name is mandatory"}])

    with pytest.raises(GraphQLError):
        InfrahubclientWrapper._mutate(update)
    assert calls == [True]


# --- using the report in the node module ------------------------------------


def _device(tag_names=("red", "blue")):
    """A real SDK node with its tags, as the module fetches it."""
    schema = NodeSchemaAPI(
        name="Device",
        namespace="Testing",
        human_friendly_id=["name__value"],
        attributes=[{"name": "name", "kind": "Text"}, {"name": "mgmt_ip", "kind": "IPHost", "optional": True}],
        relationships=[{"name": "tags", "peer": "BuiltinTag", "cardinality": "many", "optional": True}],
    )
    client = InfrahubClientSync(config=Config(address="http://localhost:8000"))
    tags = [{"node": {"id": tag, "__typename": "BuiltinTag", "display_label": tag}} for tag in tag_names]
    data = {
        "id": "d1",
        "__typename": KIND,
        "name": {"value": "d1"},
        "mgmt_ip": {"value": "10.0.0.1/32"},
        "tags": {"count": len(tags), "edges": tags},
    }
    return InfrahubNodeSync(client=client, schema=schema, data=data)


@pytest.fixture
def device():
    return _device()


def _module(mocker, *, node=None, report=None, check_mode=False):
    mod = NodeModule.__new__(NodeModule)
    mod.module = mocker.Mock()
    mod.module.fail_json = mocker.Mock(side_effect=AssertionError("unexpected fail_json"))
    mod.check_mode = check_mode
    mod.wrapper = mocker.Mock()
    mod.wrapper.update_node.return_value = report
    mod.wrapper.save_node.return_value = report
    mod.wrapper.delete_node.return_value = report
    mod.result = {"changed": False}
    mod.infrahub_node = node
    return mod


def _ensure_exists(mod, **data):
    mod._ensure_object_exists(kind=KIND, data={"data": {"name": "d1", **data}})


@pytest.mark.parametrize(("outcome", "changed"), [("UNCHANGED", False), ("UPDATED", True)])
def test_server_outcome_decides_changed_on_update(mocker, device, outcome, changed):
    affected = AFFECTED if changed else []
    mod = _module(mocker, node=device, report=_report(outcome, affected))

    _ensure_exists(mod, mgmt_ip="10.0.0.1")

    assert mod.result["changed"] is changed
    assert ("diff" in mod.result) is changed
    assert mod.result["affected_nodes"] == affected


def test_comparison_decides_changed_without_a_report(mocker, device):
    mod = _module(mocker, node=device, report=None)

    _ensure_exists(mod, mgmt_ip="10.0.0.1")

    assert mod.result["changed"] is True
    assert "affected_nodes" not in mod.result


def test_check_mode_sends_nothing(mocker, device):
    mod = _module(mocker, node=device, check_mode=True)
    remove = mocker.patch.object(InfrahubNodeSync, "remove_relationships")

    _ensure_exists(mod, tags=[])

    assert mod.result["changed"] is True
    mod.wrapper.update_node.assert_not_called()
    remove.assert_not_called()


@pytest.mark.parametrize(
    ("outcome", "changed", "message"),
    [("CREATED", True, "created"), ("UPDATED", True, "updated"), ("UNCHANGED", False, "already exists")],
)
def test_server_outcome_decides_changed_when_the_lookup_found_nothing(mocker, device, outcome, changed, message):
    mod = _module(mocker, report=_report(outcome))
    mod.wrapper.fetch_single_schema.return_value = device._schema
    mod.wrapper.create_node.return_value = device

    _ensure_exists(mod)

    assert mod.result["changed"] is changed
    assert message in mod.result["msg"]


def test_delete_returns_the_affected_nodes(mocker, device):
    mod = _module(mocker, node=device, report=_report())

    mod._ensure_object_absent(kind=KIND, data={"data": {"name": "d1"}})

    assert mod.result["changed"] is True
    assert mod.result["affected_nodes"] == AFFECTED


# --- many relationships are really sent -------------------------------------


def test_changed_peers_are_part_of_the_mutation(mocker, device):
    """The module replaced the relationship manager, and the SDK then left the peers out."""
    mod = _module(mocker, node=device)

    _ensure_exists(mod, tags=["red"])

    sent = device._generate_input_data(exclude_unmodified=True)["data"]["data"]
    assert "red" in str(sent["tags"])
    assert "blue" not in str(sent["tags"])


def test_empty_list_removes_the_peers_even_if_the_update_changed_nothing(mocker, device):
    mod = _module(mocker, node=device, report=_report("UNCHANGED", []))
    remove = mocker.patch.object(InfrahubNodeSync, "remove_relationships")

    _ensure_exists(mod, tags=[])

    remove.assert_called_once_with(relation_to_update="tags", related_nodes=["red", "blue"])
    assert mod.result["changed"] is True
    assert "affected_nodes" not in mod.result, "the report does not cover the removed peers"


@pytest.mark.parametrize(("removal_fails", "changed"), [(True, False), (False, True)])
def test_failure_reports_whether_something_was_written(mocker, device, removal_fails, changed):
    mod = _module(mocker, node=device)
    mod.module.fail_json = mocker.Mock(side_effect=SystemExit(1))
    error = Exception("rejected")
    mocker.patch.object(InfrahubNodeSync, "remove_relationships", side_effect=error if removal_fails else None)
    mod.wrapper.update_node.side_effect = error

    with pytest.raises(SystemExit):
        _ensure_exists(mod, tags=[], mgmt_ip="10.0.0.2")

    mod.module.fail_json.assert_called_once_with(msg="rejected", changed=changed)
    assert mod.wrapper.update_node.called is not removal_fails


def test_empty_list_without_peers_removes_nothing(mocker):
    mod = _module(mocker, node=_device(tag_names=()), report=_report("UNCHANGED", []))
    remove = mocker.patch.object(InfrahubNodeSync, "remove_relationships")

    _ensure_exists(mod, tags=[])

    remove.assert_not_called()
    assert mod.result["changed"] is False
