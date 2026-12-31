# Copyright (c) 2026 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Unit tests for the branch module's create/exists/delete decision logic.

BranchModule.run() is driven end-to-end with a mocked client wrapper (no SDK,
no network), asserting changed/msg and which branch operations were invoked.

The missing-branch lookup tests use the real client wrapper on a mocked SDK
client instead, because the wrapper decides which error the lookup receives.
"""

from __future__ import annotations

from ansible_collections.opsmill.infrahub.plugins.module_utils import infrahub_utils
from ansible_collections.opsmill.infrahub.plugins.module_utils.branch import BranchModule

BRANCH = "feature-x"


def _module(mocker, *, state, existing_branch):
    mod = BranchModule.__new__(BranchModule)
    mod.module = mocker.Mock()
    mod.module.check_mode = False
    mod.module.fail_json = mocker.Mock(side_effect=AssertionError("unexpected fail_json"))
    mod.module.exit_json = mocker.Mock()
    mod.check_mode = False
    mod.state = state
    mod.data = {"name": BRANCH, "description": "d", "sync_with_git": False}
    mod.wrapper = mocker.Mock()
    # _get_branch -> wrapper.fetch_branch(name=...)
    mod.wrapper.fetch_branch.return_value = existing_branch
    return mod


def test_create_branch_marks_changed(mocker):
    mod = _module(mocker, state="present", existing_branch=None)
    mod.wrapper.create_branch.return_value = mocker.Mock()

    mod.run()

    mod.wrapper.create_branch.assert_called_once()
    assert mod.result["changed"] is True
    assert "created" in mod.result["msg"]


def test_existing_branch_is_idempotent(mocker):
    mod = _module(mocker, state="present", existing_branch=mocker.Mock())

    mod.run()

    mod.wrapper.create_branch.assert_not_called()
    assert mod.result["changed"] is False
    assert "already exists" in mod.result["msg"]


def test_delete_existing_branch_marks_changed(mocker):
    mod = _module(mocker, state="absent", existing_branch=mocker.Mock())

    mod.run()

    mod.wrapper.delete_branch.assert_called_once_with(name=BRANCH)
    assert mod.result["changed"] is True
    assert "deleted" in mod.result["msg"]


def test_delete_missing_branch_is_idempotent(mocker):
    mod = _module(mocker, state="absent", existing_branch=None)

    mod.run()

    mod.wrapper.delete_branch.assert_not_called()
    assert mod.result["changed"] is False
    assert "already absent" in mod.result["msg"]


def _module_with_missing_branch(mocker, *, state, error):
    """A BranchModule built by its own constructor, whose SDK client raises ``error`` for the branch lookup."""
    # Not callable, like the real client: the wrapper decorates each of its callable attributes.
    client = mocker.NonCallableMock()
    client.branch.get.side_effect = error(identifier=BRANCH)
    mocker.patch.object(infrahub_utils, "InfrahubClientSync", return_value=client)

    ansible_module = mocker.Mock()
    ansible_module.check_mode = False
    ansible_module.fail_json.side_effect = AssertionError("unexpected fail_json")
    ansible_module.params = {
        "api_endpoint": "http://localhost:8000",
        "token": "test-token",
        "validate_certs": True,
        "timeout": 10,
        "state": state,
        "name": BRANCH,
        "description": "d",
        "sync_with_git": False,
    }
    return BranchModule(module=ansible_module), client


def test_present_creates_a_branch_that_the_lookup_does_not_find(mocker, not_found_errors):
    mod, client = _module_with_missing_branch(mocker, state="present", error=not_found_errors.branch)

    mod.run()

    client.branch.get.assert_called_once_with(branch_name=BRANCH)
    client.branch.create.assert_called_once_with(branch_name=BRANCH, description="d", sync_with_git=False)
    mod.module.fail_json.assert_not_called()
    assert mod.result["changed"] is True


def test_absent_reports_no_change_when_the_lookup_does_not_find_the_branch(mocker, not_found_errors):
    mod, client = _module_with_missing_branch(mocker, state="absent", error=not_found_errors.branch)

    mod.run()

    client.branch.get.assert_called_once_with(branch_name=BRANCH)
    client.branch.delete.assert_not_called()
    mod.module.fail_json.assert_not_called()
    assert mod.result["changed"] is False
    assert "already absent" in mod.result["msg"]
