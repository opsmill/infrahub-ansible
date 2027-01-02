# Copyright (c) 2026 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Unit tests for the schema files of the schema action plugin and the schema module.

The action plugin reads the files on the controller, and the module contains the
same code. Infrahub accepts only complete schema documents, so both must pass on
the content of each file unchanged. We bypass ActionBase.__init__ and stub
`_find_needle` (path resolution) so the action plugin reads the temp files we give it.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
import yaml
from ansible.errors import AnsibleError
from ansible.plugins.action import ActionBase
from ansible_collections.opsmill.infrahub.plugins.action.schema import ActionModule
from ansible_collections.opsmill.infrahub.plugins.module_utils.schema import SchemaModule

COMPLETE = {
    "version": "1.0",
    "nodes": [{"namespace": "Testing", "name": "Thing"}],
    "generics": [{"namespace": "Testing", "name": "GenericThing"}],
    "extensions": {"nodes": [{"kind": "TestingOther", "attributes": [{"name": "color", "kind": "Text"}]}]},
    "another_key": {"any": "value"},
}
EXTENSION = {
    "version": "1.0",
    "extensions": {"nodes": [{"kind": "TestingThing", "attributes": [{"name": "size", "kind": "Number"}]}]},
}
INLINE = {"version": "1.0", "nodes": [{"namespace": "Testing", "name": "Inline"}]}


def _action():
    action = ActionModule.__new__(ActionModule)
    # _find_needle normally resolves a path relative to the role's files/ dir;
    # here we hand back the path unchanged so it reads our temp file directly.
    action._find_needle = lambda _kind, path: path
    return action


def _sent_by_action(monkeypatch, **task_args):
    """Run the action plugin and return the `schemas` that it passes to the module."""
    monkeypatch.setattr(ActionBase, "run", lambda *_args, **_kwargs: {})
    action = _action()
    action._task = MagicMock(args={"action": "load", **task_args})
    action._execute_module = MagicMock(return_value={})

    action.run(task_vars={})

    module_args = action._execute_module.call_args.kwargs["module_args"]
    assert "schema_files" not in module_args
    return module_args["schemas"]


def _sent_by_module(_monkeypatch, **task_args):
    """Run the module without the action plugin and return the `schemas` that it sends to Infrahub."""
    module = MagicMock(check_mode=False)
    module.params = {
        "action": "load",
        "api_endpoint": "http://localhost:8000",
        "token": "token",
        "validate_certs": True,
        **task_args,
    }
    module.fail_json.side_effect = AssertionError
    wrapper = MagicMock()
    wrapper.client.schema.load.return_value = MagicMock(errors={}, warnings=[])

    SchemaModule(module=module, client=wrapper).run()

    return wrapper.client.schema.load.call_args.kwargs["schemas"]


@pytest.fixture(params=[_sent_by_action, _sent_by_module], ids=["action", "module"])
def sent_schemas(request, monkeypatch):
    return lambda **task_args: request.param(monkeypatch, **task_args)


@pytest.fixture
def write_schema(tmp_path):
    def write(name, document):
        path = tmp_path / name
        path.write_text(yaml.safe_dump(document), encoding="utf-8")
        return str(path)

    return write


def test_file_is_sent_as_the_complete_document(sent_schemas, write_schema):
    assert sent_schemas(schema_files=[write_schema("schema.yml", COMPLETE)]) == [COMPLETE]


def test_file_with_only_extensions_is_sent_as_the_complete_document(sent_schemas, write_schema):
    assert sent_schemas(schema_files=[write_schema("extension.yml", EXTENSION)]) == [EXTENSION]


def test_file_without_version_is_sent_unchanged(sent_schemas, write_schema):
    document = {"nodes": [{"namespace": "Testing", "name": "Thing"}]}
    assert sent_schemas(schema_files=[write_schema("schema.yml", document)]) == [document]


def test_each_file_is_one_document_in_the_order_of_the_task(sent_schemas, write_schema):
    # The names sort in the opposite order, so a sorted list of files fails here.
    files = [write_schema("b.yml", COMPLETE), write_schema("a.yml", EXTENSION)]
    assert sent_schemas(schema_files=files) == [COMPLETE, EXTENSION]


def test_files_come_after_the_inline_schemas(sent_schemas, write_schema):
    files = [write_schema("schema.yml", COMPLETE), write_schema("extension.yml", EXTENSION)]
    assert sent_schemas(schemas=[INLINE], schema_files=files) == [INLINE, COMPLETE, EXTENSION]


def test_missing_file_raises_ansible_error(tmp_path):
    with pytest.raises(AnsibleError, match="Schema file not found"):
        _action()._load_schema_files([str(tmp_path / "does-not-exist.yml")])


def test_invalid_yaml_raises_ansible_error(tmp_path):
    bad = tmp_path / "bad.yml"
    bad.write_text("nodes: [unterminated\n")
    with pytest.raises(AnsibleError, match="Failed to parse YAML file"):
        _action()._load_schema_files([str(bad)])


def test_non_mapping_raises_ansible_error(tmp_path):
    not_a_map = tmp_path / "list.yml"
    not_a_map.write_text("- just\n- a\n- list\n")
    with pytest.raises(AnsibleError, match="must contain a YAML mapping"):
        _action()._load_schema_files([str(not_a_map)])
