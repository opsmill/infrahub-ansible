# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
"""Infrahub Action Plugin to Query GraphQL."""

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
from ansible_collections.opsmill.infrahub.plugins.module_utils.exception import QueryExecutionError
from ansible_collections.opsmill.infrahub.plugins.module_utils.infrahub_utils import (
    HAS_INFRAHUBCLIENT,
    InfrahubclientWrapper,
    InfrahubQueryProcessor,
)
from ansible_collections.opsmill.infrahub.plugins.plugin_utils.errors import ansible_error


def _task_error(exp: Exception) -> AnsibleError:
    """Return the error the task fails with when querying Infrahub raised `exp`.

    The query processor raises `QueryExecutionError` whose text already names the cause. Any other error, for example
    from the client wrapper, is named with its type.
    """
    return ansible_error(exp, str(exp)) if isinstance(exp, QueryExecutionError) else ansible_error(exp)


class ActionModule(ActionBase):
    """
    Ansible Action Module to interact with Infrahub GraphQL Endpoint.

    Parameters:
        ActionBase (ActionBase): Ansible Action Plugin
    """

    def run(self, tmp: Any | None = None, task_vars: Any | None = None) -> dict[str, Any]:
        """
        Run of action plugin for interacting with Infrahub GraphQL API.

        Parameters:
            tmp ([type], optional): [description]. Defaults to None.
            task_vars ([type], optional): [description]. Defaults to None.
        """

        if not HAS_INFRAHUBCLIENT:
            raise (AnsibleError("infrahub_sdk must be installed to use this plugin"))

        self._supports_check_mode = True
        self._supports_async = False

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

        query = args.get("query")
        graph_variables = args.get("graph_variables")
        update_hostvars = args.get("update_hostvars", False)
        if query is None:
            raise AnsibleError("Query parameter was not passed")
        if isinstance(query, (dict, str)):
            graphql_query = query
        else:
            raise AnsibleError("Query parameter must be either a string or a dictionary")
        if graph_variables is not None and not isinstance(graph_variables, dict):
            raise AnsibleError("graph_variables parameter must be a list of dict")
        if not isinstance(update_hostvars, bool):
            raise AnsibleError("update_hostvars must be a boolean")

        results = {}
        try:
            processor = InfrahubQueryProcessor(client=client, display=Display())
            Display().v("Processing Query")
            response = processor.fetch_and_process(query=graphql_query, variables=graph_variables)
            results["response"] = response

            if update_hostvars:
                results["ansible_facts"] = response

        except Exception as exp:
            raise _task_error(exp) from exp

        return results
