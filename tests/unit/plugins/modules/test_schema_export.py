# Copyright (c) 2026 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Unit tests for the schema module with ``action: export``.

The tests run the module with the real ``AnsibleModule``, because ``exit_json`` refuses a result
that holds anything else than plain values, and a mocked ``exit_json`` accepts everything.
"""

from __future__ import annotations

import json
from typing import Any

import infrahub_sdk.schema as sdk_schema
import pytest
from ansible.module_utils.testing import patch_module_args
from ansible_collections.opsmill.infrahub.plugins.module_utils import schema as schema_utils
from ansible_collections.opsmill.infrahub.plugins.modules import schema as schema_module
from infrahub_sdk.exceptions import Error
from infrahub_sdk.schema import export as sdk_export
from pydantic import BaseModel, Field

DEVICE = {
    "name": "Device",
    "namespace": "Infra",
    "attributes": [{"name": "name", "kind": "Text", "unique": True}],
}
ENDPOINT = {
    "name": "Endpoint",
    "namespace": "Infra",
    "attributes": [{"name": "name", "kind": "Text"}],
}
SITE = {
    "name": "Site",
    "namespace": "Location",
    "attributes": [{"name": "name", "kind": "Text"}],
}


class _NamespaceExport(BaseModel):
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    generics: list[dict[str, Any]] = Field(default_factory=list)


class _SchemaExport(BaseModel):
    """The export as infrahub-sdk 1.22.0 to 1.25.0 return it: organized by namespace."""

    namespaces: dict[str, _NamespaceExport] = Field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {name: data.model_dump(exclude_defaults=True) for name, data in self.namespaces.items()}


class _SchemaExportDocument(BaseModel):
    """The export as later releases return it: one schema document for all namespaces."""

    version: str
    infrahub_version: str
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    generics: list[dict[str, Any]] = Field(default_factory=list)


def _split_by_namespace(document: _SchemaExportDocument) -> dict[str, dict[str, Any]]:
    content = document.model_dump(mode="json", exclude_unset=True)
    sections = {name: content.pop(name) for name in ("nodes", "generics") if name in content}
    documents: dict[str, dict[str, Any]] = {}
    for section, elements in sections.items():
        for element in elements:
            documents.setdefault(element["namespace"], dict(content)).setdefault(section, []).append(element)
    return documents


@pytest.fixture(params=["organized_by_namespace", "one_document"])
def sdk(request, monkeypatch):
    """Build an export of the type under test, and give the fields that the SDK adds to each namespace.

    Each type is the one of the installed SDK when that release has it, and a stand-in otherwise,
    so both types are tested with every release.
    """
    if request.param == "organized_by_namespace":
        export_type = getattr(sdk_export, "SchemaExport", _SchemaExport)
        namespace_type = getattr(sdk_export, "NamespaceExport", _NamespaceExport)
        monkeypatch.delattr(sdk_schema, "split_by_namespace", raising=False)

        def build(*, nodes=(), generics=()):
            namespaces: dict[str, Any] = {}
            for section, elements in (("nodes", nodes), ("generics", generics)):
                for element in elements:
                    namespace = namespaces.setdefault(element["namespace"], namespace_type())
                    getattr(namespace, section).append(element)
            return export_type(namespaces=namespaces)

        return build, {}

    fields = {"version": "1.0", "infrahub_version": "1.13.0"}
    export_type = getattr(sdk_export, "SchemaExportDocument", _SchemaExportDocument)
    if not hasattr(sdk_schema, "split_by_namespace"):
        monkeypatch.setattr(sdk_schema, "split_by_namespace", _split_by_namespace, raising=False)

    def build_document(**sections):
        return export_type.model_validate({**fields, **sections})

    return build_document, fields


@pytest.fixture
def run_export(mocker, capsys):
    """Run the module as Ansible does, and return the result that it prints."""

    def run(exported: object) -> dict[str, Any]:
        wrapper = mocker.patch.object(schema_utils, "InfrahubclientWrapper").return_value
        wrapper.client.schema.export.side_effect = [exported]
        arguments = {"api_endpoint": "http://mock", "token": "test-token", "action": "export"}
        with patch_module_args(arguments), pytest.raises(SystemExit):
            schema_module.main()
        return json.loads(capsys.readouterr().out)

    return run


def test_export_returns_plain_values_by_namespace(sdk, run_export):
    build, fields = sdk

    result = run_export(build(nodes=[DEVICE, SITE], generics=[ENDPOINT]))

    assert "failed" not in result, result["msg"]
    assert result["changed"] is False
    assert result["schemas"] == {
        "Infra": {**fields, "nodes": [DEVICE], "generics": [ENDPOINT]},
        "Location": {**fields, "nodes": [SITE]},
    }


def test_export_without_nodes_and_generics_is_an_empty_dictionary(sdk, run_export):
    build, _fields = sdk

    result = run_export(build())

    assert "failed" not in result, result["msg"]
    assert result["schemas"] == {}


def test_refusal_of_the_sdk_is_the_message_of_the_task(run_export):
    result = run_export(Error("The schema export requires Infrahub 1.13.0 or later."))

    assert result["failed"] is True
    assert result["msg"] == "Failed to export schema: The schema export requires Infrahub 1.13.0 or later."
