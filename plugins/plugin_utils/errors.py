# Copyright (c) 2026 Opsmill
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
"""Helpers for presenting Infrahub failures through Ansible plugins."""

from __future__ import absolute_import, annotations, division, print_function

__metaclass__ = type

from ansible.errors import AnsibleError
from ansible_collections.opsmill.infrahub.plugins.module_utils.exception import describe_error


def ansible_error(
    exc: BaseException, message: str | None = None, *, error_type: type[AnsibleError] = AnsibleError
) -> AnsibleError:
    """Return an Ansible error whose complete message does not repeat the chained cause."""
    error = error_type(message if message is not None else describe_error(exc))
    error._include_cause_message = False
    return error
