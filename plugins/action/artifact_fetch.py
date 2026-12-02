# Copyright (c) 2025 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
"""Infrahub Action Plugin to fetch the content of an artifact."""

from __future__ import absolute_import, annotations, division, print_function

__metaclass__ = type

from typing import Any

from ansible.errors import AnsibleError
from ansible.plugins.action import ActionBase
from ansible.utils.display import Display
from ansible_collections.opsmill.infrahub.plugins.module_utils.connection import (
    ConnectionOptionsError,
    connect_infrahub,
)
from ansible_collections.opsmill.infrahub.plugins.module_utils.exception import is_node_absence
from ansible_collections.opsmill.infrahub.plugins.module_utils.infrahub_utils import (
    HAS_INFRAHUBCLIENT,
    InfrahubclientWrapper,
)
from ansible_collections.opsmill.infrahub.plugins.plugin_utils.errors import ansible_error


class ActionModule(ActionBase):
    """
    Ansible Action Module to fetch the content of an artifact.

    Parameters:
        ActionBase (ActionBase): Ansible Action Plugin
    """

    def run(self, tmp: Any | None = None, task_vars: Any | None = None) -> dict[str, Any]:
        """
        Run of action plugin to fetch the content of an artifact.

        Parameters:
            tmp ([type], optional): [description]. Defaults to None.
            task_vars ([type], optional): [description]. Defaults to None.
        """

        if not HAS_INFRAHUBCLIENT:
            raise (AnsibleError("infrahub_sdk must be installed to use this plugin"))

        self._supports_check_mode = True
        self._supports_async = True

        result: dict[str, Any] = super(ActionModule, self).run(tmp, task_vars)  # noqa: UP008
        del tmp

        if result.get("skipped"):
            return result

        if result.get("invocation", {}).get("module_args"):
            del result["invocation"]["module_args"]

        args = self._task.args

        try:
            Display().v("Initializing Infrahub Client")
            connection = connect_infrahub(args, factory=InfrahubclientWrapper, display=Display())
        except ConnectionOptionsError as exc:
            raise AnsibleError(str(exc)) from exc
        except Exception as exc:
            raise ansible_error(exc) from exc
        client = connection.wrapper

        artifact_name = args.get("artifact_name")
        target_id = args.get("target_id")
        artifact_id = args.get("artifact_id")

        if not artifact_name and not artifact_id:
            raise AnsibleError("Missing artifact_name or artifact_id")
        if artifact_name and not target_id:
            raise AnsibleError("Missing target_id when using artifact_name")
        if target_id and not artifact_name:
            raise AnsibleError("Missing artifact_name when using target_id")

        if artifact_name:
            filters = {
                "name__value": artifact_name,
                "object__ids": [target_id],
            }
            failure_msg = f"Unable to find '{artifact_name}' for '{target_id}'."
        else:
            filters = {
                "ids": [artifact_id],
            }
            failure_msg = f"Unable to find artifact with id '{artifact_id}'"

        try:
            Display().v("Fetch Artifacts")
            artifact_result: dict[str, Any] = client.fetch_single_artifact(filters=filters)
        except Exception as exp:
            if is_node_absence(exp):
                return {"failed": True, "msg": failure_msg}
            raise ansible_error(exp) from exp

        return artifact_result
