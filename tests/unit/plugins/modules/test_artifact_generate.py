# Copyright (c) 2026 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Unit tests for the request that an `artifact_generate` task sends to Infrahub."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, NonCallableMagicMock, patch

import pytest
from ansible_collections.opsmill.infrahub.plugins.action.artifact_generate import ActionModule

ADDRESS = "http://infrahub.example.com"
ARTIFACT_ID = "artifact-uuid"
DEFINITION_ID = "definition-uuid"
TARGET_ID = "target-uuid"


@pytest.fixture
def sdk_client():
    """The SDK client that the task uses, for an Infrahub with one artifact."""
    # The wrapper decorates each of its callable attributes, and the real client is not callable.
    client = NonCallableMagicMock()
    client.address = ADDRESS
    client.get.return_value = SimpleNamespace(
        id=ARTIFACT_ID,
        name=SimpleNamespace(value="Startup Config"),
        definition=SimpleNamespace(id=DEFINITION_ID),
    )
    with patch(
        "ansible_collections.opsmill.infrahub.plugins.module_utils.infrahub_utils.InfrahubClientSync",
        return_value=client,
    ):
        yield client


def run_task(**args):
    task = MagicMock(async_val=0, check_mode=False)
    task.args = {"api_endpoint": ADDRESS, "token": "test-token", "target_id": TARGET_ID, **args}
    action = ActionModule(
        task=task,
        connection=MagicMock(),
        play_context=MagicMock(),
        loader=MagicMock(),
        templar=MagicMock(),
        shared_loader_obj=MagicMock(),
    )
    return action.run(task_vars={})


@pytest.mark.parametrize(
    ("args", "lookup"),
    [
        pytest.param({"artifact_name": "Startup Config"}, {"name__value": "Startup Config"}, id="artifact_name"),
        pytest.param({"artifact_id": ARTIFACT_ID}, {"ids": [ARTIFACT_ID]}, id="artifact_id"),
    ],
)
def test_request_selects_the_artifact_by_its_own_id(sdk_client, args, lookup):
    result = run_task(branch="feature", **args)

    looked_up = sdk_client.get.call_args.kwargs
    assert looked_up["object__ids"] == [TARGET_ID]
    assert {key: looked_up[key] for key in lookup} == lookup
    sdk_client._post.assert_called_once_with(
        url=f"{ADDRESS}/api/artifact/generate/{DEFINITION_ID}?branch=feature",
        payload={"nodes": [ARTIFACT_ID]},
    )
    assert result["changed"] is True
    assert result["artifact_id"] == ARTIFACT_ID
    assert result["target_id"] == TARGET_ID
