# Copyright (c) 2026 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Unit tests for the warnings that Infrahub returns for a schema load.

The module runs in its own Python process, as Ansible runs it, with the real `AnsibleModule`
and the real response class of the SDK. Only the request to Infrahub is replaced.
"""

from __future__ import annotations

import json
import os
import subprocess  # noqa: S404
import sys

import pytest
from infrahub_sdk.schema import SchemaWarningType

RUN_MODULE = """
import json
import sys
from unittest.mock import patch

from ansible.module_utils.testing import patch_module_args
from ansible_collections.opsmill.infrahub.plugins.modules import schema
from infrahub_sdk.schema import InfrahubSchemaSync, SchemaLoadResponse

response = SchemaLoadResponse(**json.load(sys.stdin))
params = {"api_endpoint": "http://infrahub.invalid", "token": "test", "action": "load", "schemas": [{"version": "1.0"}]}
with patch_module_args(params), patch.object(InfrahubSchemaSync, "load", return_value=response):
    schema.main()
"""

DEFAULT_FILTER = {
    "type": "deprecation",
    "kinds": [{"kind": "TestingThing", "field": None}],
    "message": "default_filter is deprecated",
}
MAX_LENGTH = {
    "type": "deprecation",
    "kinds": [{"kind": "TestingThing", "field": "name"}, {"kind": "TestingSite", "field": "code"}],
    "message": "Use of 'max_length' on attributes is deprecated, use parameters instead",
}
NO_KIND = {"type": "deprecation", "kinds": [], "message": "'id' is a read-only field, the submitted value is ignored"}


def _load(*warnings, new_hash="new"):
    """Return the result of a load for which Infrahub returns the given warnings."""
    response = {"hash": new_hash, "previous_hash": "old", "warnings": warnings}
    process = subprocess.run(  # noqa: S603
        [sys.executable, "-c", RUN_MODULE],
        input=json.dumps(response),
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert process.returncode == 0, process.stderr
    return json.loads(process.stdout)


def _displayed(result):
    return [warning["event"]["msg"] for warning in result.get("warnings", [])]


def test_warning_is_displayed_and_returned():
    result = _load(DEFAULT_FILTER)

    assert _displayed(result) == ["default_filter is deprecated [TestingThing]"]
    assert result["schema_warnings"] == [DEFAULT_FILTER]


def test_every_warning_is_displayed_and_returned():
    result = _load(DEFAULT_FILTER, MAX_LENGTH, NO_KIND)

    assert _displayed(result) == [
        "default_filter is deprecated [TestingThing]",
        "Use of 'max_length' on attributes is deprecated, use parameters instead [TestingThing.name, TestingSite.code]",
        "'id' is a read-only field, the submitted value is ignored",
    ]
    assert result["schema_warnings"] == [DEFAULT_FILTER, MAX_LENGTH, NO_KIND]


@pytest.mark.parametrize("warning_type", [item.value for item in SchemaWarningType])
def test_every_warning_type_of_the_sdk_is_displayed_and_returned(warning_type):
    warning = {**MAX_LENGTH, "type": warning_type}

    result = _load(warning)

    assert _displayed(result) == [f"{warning['message']} [TestingThing.name, TestingSite.code]"]
    assert result["schema_warnings"] == [warning]


def test_load_without_warning_returns_an_empty_list():
    result = _load()

    assert result["schema_warnings"] == []
    assert "warnings" not in result


@pytest.mark.parametrize("warnings", [[], [DEFAULT_FILTER]], ids=["no_warning", "warning"])
def test_ansible_reports_no_deprecated_use_of_its_own_api(warnings):
    assert "deprecations" not in _load(*warnings)


@pytest.mark.parametrize("warnings", [[], [DEFAULT_FILTER]], ids=["no_warning", "warning"])
@pytest.mark.parametrize(
    ("new_hash", "changed", "msg"),
    [("new", True, "Schema loaded successfully"), ("old", False, "Schema already up to date")],
    ids=["updated", "not_updated"],
)
def test_warning_does_not_alter_the_result_of_the_load(warnings, new_hash, changed, msg):
    result = _load(*warnings, new_hash=new_hash)

    assert result["changed"] is changed
    assert result["schema_updated"] is changed
    assert result["hash"] == new_hash
    assert result["previous_hash"] == "old"
    assert result["msg"] == msg
