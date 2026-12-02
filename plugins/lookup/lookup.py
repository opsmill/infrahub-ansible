# Copyright (c) 2023 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
"""
A lookup function designed to return data from the Infrahub GraphQL API
"""

from __future__ import absolute_import, annotations, division, print_function

__metaclass__ = type

DOCUMENTATION = """
---
name: lookup
author:
    - Benoit Kohler (@bearchitek)
short_description: Queries and returns elements from Infrahub (using GraphQL)
description:
    - Get inventory hosts from Infrahub
options:
    api_endpoint:
        description: Endpoint of the Infrahub API
        required: True
        env:
          - name: INFRAHUB_ADDRESS
    token:
        required: True
        description:
          - Infrahub API token to be able to read against Infrahub.
        env:
          - name: INFRAHUB_API_TOKEN
    timeout:
        required: False
        description: Timeout for Infrahub requests in seconds
        type: int
        default: 10
    query:
        required: True
        description:
          - GraphQL query to send to Infrahub to obtain desired data
        type: str
    graph_variables:
        description:
          - dictionary of keys/values to pass into the GraphQL query
        required: False
        type: dict
        default: {}
    branch:
        required: False
        description:
          - Branch in which the request is made
        type: str
        default: main
    validate_certs:
        description:
          - Whether or not to validate SSL of the Infrahub instance
        required: False
        default: True
"""

EXAMPLES = """
- name: Infrahub lookup
  gather_facts: false
  hosts: localhost

  tasks:
    - name: SET FACT OF STRING
      ansible.builtin.set_fact:
        query_string: |
          query {
            BuiltinLocation {
              edges {
                node {
                  name {
                    value
                  }
                }
              }
            }
          }

    - name: Obtain list of sites from Infrahub
      ansible.builtin.set_fact:
        query_response: "{{ query('opsmill.infrahub.lookup', query=query_string) }}"

    - name: Print result
      ansible.builtin.debug:
        msg: "{{ query_response }}"
"""

RETURN = """
  data:
    description:
      - Data result from the Infrahub GraphQL endpoint
    type: dict
"""
import os
from typing import Any

from ansible.errors import AnsibleError, AnsibleLookupError
from ansible.plugins.lookup import LookupBase
from ansible.utils.display import Display
from ansible_collections.opsmill.infrahub.plugins.module_utils.exception import describe_error
from ansible_collections.opsmill.infrahub.plugins.module_utils.infrahub_utils import (
    HAS_INFRAHUBCLIENT,
    InfrahubclientWrapper,
    InfrahubQueryProcessor,
)


class LookupModule(LookupBase):
    """
    LookupModule(LookupBase) is defined by Ansible

    Parameters:
        LookupBase (LookupBase): Ansible Lookup Plugin
    """

    def run(
        self,
        terms: str,  # noqa: ARG002
        variables: Any | None = None,  # noqa: ARG002
        query: str | None = None,
        graph_variables: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> list[Any]:
        """Runs Ansible Lookup Plugin for using Infrahub GraphQL endpoint

        Raises:
            AnsibleLookupError: Error in data loaded into the plugin
            AnsibleError: Generic Ansible Error

        Returns:
            list: Data returned from Infrahub endpoint
        """
        if not HAS_INFRAHUBCLIENT:
            raise (AnsibleError("infrahub_sdk must be installed to use this plugin"))

        api_endpoint: str | None = kwargs.get("api_endpoint") or os.getenv("INFRAHUB_ADDRESS")
        token: str | None = kwargs.get("token") or os.getenv("INFRAHUB_API_TOKEN")
        if api_endpoint is None:
            raise AnsibleLookupError("Missing Infrahub API Endpoint ")
        if token is None:
            raise AnsibleLookupError("Missing Infrahub TOKEN")

        api_endpoint = api_endpoint.strip("/")

        validate_certs = kwargs.get("validate_certs", True)
        if not isinstance(validate_certs, bool):
            raise AnsibleLookupError("validate_certs must be a boolean")

        timeout = kwargs.get("timeout", 10)
        branch = kwargs.get("branch", "main")

        if query is None:
            raise AnsibleLookupError("Query parameter was not passed")
        if isinstance(query, (dict, str)):
            graphql_query = query
        else:
            raise AnsibleLookupError("Query parameter must be either a string or a dictionary")
        if graph_variables is not None and not isinstance(graph_variables, dict):
            raise AnsibleLookupError("graph_variables parameter must be a list of dict")

        results = []
        try:
            Display().v("Initializing Infrahub Client")
            client = InfrahubclientWrapper(
                api_endpoint=api_endpoint,
                token=token,
                branch=branch,
                timeout=timeout,
                validate_certs=validate_certs,
                display=Display(),
            )
            processor = InfrahubQueryProcessor(client=client, display=Display())
            Display().v("Processing Query")
            response = processor.fetch_and_process(query=graphql_query, variables=graph_variables)
            for kind in response:
                if "edges" in response.get(kind):
                    results.extend(response[kind].get("edges", []))

        except Exception as exc:
            # The query processor raises a bare `Exception` whose text already names the cause. Any other error,
            # for example from the client wrapper, is named with its type.
            # An exact class check, not isinstance: every error is an Exception, but only the processor's bare one is
            # reused.
            error = AnsibleError(str(exc) if exc.__class__ is Exception else describe_error(exc))
            # The message already names the cause; without this, Ansible appends the cause's text a second time.
            error._include_cause_message = False
            raise error from exc

        return results
